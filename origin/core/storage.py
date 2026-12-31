"""Transactional SQLite persistence for ORIGIN typed records.

The store uses only sqlite3 from the Python standard library. Records are
stored as canonical JSON plus indexed relational columns. Writes are atomic;
append-only records reject duplicate IDs.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Iterator, TypeVar

from .models import (
    EventRecord,
    OperationRecord,
    ProvenanceRecord,
    TaskEnvelope,
    TaskGraph,
    VerificationRecord,
)


SCHEMA_VERSION = 1
T = TypeVar("T")


class StorageError(RuntimeError):
    """Base error for ORIGIN persistence failures."""


class StorageClosedError(StorageError):
    """Raised when the store is used after close()."""


class UnsupportedSchemaVersionError(StorageError):
    """Raised when the database was created by a newer ORIGIN schema."""


class StorageIntegrityError(StorageError):
    """Raised when a relational constraint rejects a record."""


class StorageReferenceError(StorageIntegrityError):
    """Raised when a record references a missing or unrelated object."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _required_filter(value: str | None, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{field_name} must be a non-empty string or None.")
    return value


def _validate_limit(limit: int | None) -> int | None:
    if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 0):
        raise ValueError("limit must be a non-negative integer or None.")
    return limit


_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (1, (
        """CREATE TABLE tasks (
            task_id TEXT PRIMARY KEY,
            parent_task_id TEXT,
            correlation_id TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN (
                'queued', 'running', 'succeeded', 'failed', 'blocked',
                'cancelled', 'needs_clarification', 'unsupported'
            )),
            created_at TEXT NOT NULL,
            input_sha256 TEXT NOT NULL,
            record_json TEXT NOT NULL,
            FOREIGN KEY(parent_task_id) REFERENCES tasks(task_id) ON DELETE SET NULL
        )""",
        """CREATE TABLE task_graphs (
            graph_id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            record_json TEXT NOT NULL,
            FOREIGN KEY(task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
        )""",
        """CREATE TABLE task_nodes (
            node_id TEXT PRIMARY KEY,
            graph_id TEXT NOT NULL,
            ordinal INTEGER NOT NULL CHECK(ordinal >= 0),
            status TEXT NOT NULL CHECK(status IN (
                'queued', 'running', 'succeeded', 'failed', 'blocked',
                'pruned', 'cancelled', 'needs_review'
            )),
            record_json TEXT NOT NULL,
            UNIQUE(graph_id, node_id),
            UNIQUE(graph_id, ordinal),
            FOREIGN KEY(graph_id) REFERENCES task_graphs(graph_id) ON DELETE CASCADE
        )""",
        """CREATE TABLE task_node_dependencies (
            graph_id TEXT NOT NULL,
            node_id TEXT NOT NULL,
            dependency_id TEXT NOT NULL,
            ordinal INTEGER NOT NULL CHECK(ordinal >= 0),
            PRIMARY KEY(graph_id, node_id, dependency_id),
            CHECK(node_id <> dependency_id),
            FOREIGN KEY(graph_id, node_id)
                REFERENCES task_nodes(graph_id, node_id) ON DELETE CASCADE,
            FOREIGN KEY(graph_id, dependency_id)
                REFERENCES task_nodes(graph_id, node_id) ON DELETE RESTRICT
        )""",
        """CREATE TABLE task_node_parents (
            graph_id TEXT NOT NULL,
            node_id TEXT NOT NULL,
            parent_node_id TEXT NOT NULL,
            PRIMARY KEY(graph_id, node_id),
            CHECK(node_id <> parent_node_id),
            FOREIGN KEY(graph_id, node_id)
                REFERENCES task_nodes(graph_id, node_id) ON DELETE CASCADE,
            FOREIGN KEY(graph_id, parent_node_id)
                REFERENCES task_nodes(graph_id, node_id) ON DELETE RESTRICT
        )""",
        """CREATE TABLE operations (
            operation_id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL,
            node_id TEXT,
            status TEXT NOT NULL CHECK(status IN (
                'planned', 'running', 'succeeded', 'failed',
                'blocked', 'skipped', 'unverified'
            )),
            created_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT,
            record_json TEXT NOT NULL,
            FOREIGN KEY(task_id) REFERENCES tasks(task_id) ON DELETE CASCADE,
            FOREIGN KEY(node_id) REFERENCES task_nodes(node_id) ON DELETE SET NULL
        )""",
        """CREATE TABLE verifications (
            verification_id TEXT PRIMARY KEY,
            task_id TEXT,
            subject_type TEXT NOT NULL,
            subject_id TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('passed', 'failed', 'inconclusive', 'not_run')),
            checked_at TEXT NOT NULL,
            record_json TEXT NOT NULL,
            FOREIGN KEY(task_id) REFERENCES tasks(task_id) ON DELETE SET NULL
        )""",
        """CREATE TABLE provenance (
            provenance_id TEXT PRIMARY KEY,
            subject_type TEXT NOT NULL,
            subject_id TEXT NOT NULL,
            origin_type TEXT NOT NULL CHECK(origin_type IN (
                'user_input', 'measured_data', 'derived_value', 'algorithm_constant',
                'evolved_parameter', 'imported_knowledge', 'external_observation',
                'system_default'
            )),
            source TEXT NOT NULL,
            created_at TEXT NOT NULL,
            record_json TEXT NOT NULL
        )""",
        """CREATE TABLE provenance_parents (
            provenance_id TEXT NOT NULL,
            parent_id TEXT NOT NULL,
            ordinal INTEGER NOT NULL CHECK(ordinal >= 0),
            PRIMARY KEY(provenance_id, parent_id),
            CHECK(provenance_id <> parent_id),
            FOREIGN KEY(provenance_id) REFERENCES provenance(provenance_id) ON DELETE CASCADE,
            FOREIGN KEY(parent_id) REFERENCES provenance(provenance_id) ON DELETE RESTRICT
        )""",
        """CREATE TABLE events (
            sequence INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id TEXT NOT NULL UNIQUE,
            task_id TEXT,
            correlation_id TEXT NOT NULL,
            component TEXT NOT NULL,
            event_type TEXT NOT NULL,
            occurred_at TEXT NOT NULL,
            record_json TEXT NOT NULL,
            FOREIGN KEY(task_id) REFERENCES tasks(task_id) ON DELETE SET NULL
        )""",
        "CREATE INDEX idx_tasks_status_created ON tasks(status, created_at)",
        "CREATE INDEX idx_task_graphs_task ON task_graphs(task_id)",
        "CREATE INDEX idx_task_nodes_graph_order ON task_nodes(graph_id, ordinal)",
        "CREATE INDEX idx_operations_task_created ON operations(task_id, created_at)",
        "CREATE INDEX idx_verifications_task_checked ON verifications(task_id, checked_at)",
        "CREATE INDEX idx_provenance_subject ON provenance(subject_type, subject_id)",
        "CREATE INDEX idx_events_task_sequence ON events(task_id, sequence)",
        "CREATE INDEX idx_events_correlation_sequence ON events(correlation_id, sequence)",
        "CREATE INDEX idx_events_type_sequence ON events(event_type, sequence)",
    )),
)


class SQLiteStore:
    """Single-connection, thread-safe SQLite store with nested transactions."""

    def __init__(self, path: str | Path) -> None:
        path_value = str(path)
        if not path_value:
            raise ValueError("A database path is required.")
        if path_value != ":memory:" and not Path(path_value).parent.exists():
            raise FileNotFoundError(f"Database parent directory does not exist: {Path(path_value).parent}")
        self.path = path_value
        self._lock = RLock()
        self._transaction_depth = 0
        self._closed = False
        self._connection = sqlite3.connect(
            self.path,
            timeout=5.0,
            isolation_level=None,
            check_same_thread=False,
        )
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._connection.execute("PRAGMA busy_timeout = 5000")
        self._connection.execute("PRAGMA synchronous = FULL")
        try:
            self.migrate()
        except BaseException:
            self._connection.close()
            self._closed = True
            raise

    def _ensure_open(self) -> None:
        if self._closed:
            raise StorageClosedError("SQLiteStore is closed.")

    @contextmanager
    def transaction(self) -> Iterator[SQLiteStore]:
        """Begin an immediate transaction; nested calls use savepoints."""
        with self._lock:
            self._ensure_open()
            depth = self._transaction_depth
            savepoint = f"origin_sp_{depth}"
            if depth == 0:
                self._connection.execute("BEGIN IMMEDIATE")
            else:
                self._connection.execute(f"SAVEPOINT {savepoint}")
            self._transaction_depth = depth + 1
            try:
                yield self
                if depth == 0:
                    self._connection.execute("COMMIT")
                else:
                    self._connection.execute(f"RELEASE SAVEPOINT {savepoint}")
            except BaseException:
                try:
                    if depth == 0:
                        self._connection.execute("ROLLBACK")
                    else:
                        self._connection.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                        self._connection.execute(f"RELEASE SAVEPOINT {savepoint}")
                except sqlite3.Error:
                    pass
                raise
            finally:
                self._transaction_depth = depth

    def migrate(self) -> int:
        """Apply unapplied migrations atomically and return the schema version."""
        with self.transaction():
            self._connection.execute(
                """CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL
                )"""
            )
            row = self._connection.execute(
                "SELECT COALESCE(MAX(version), 0) AS version FROM schema_migrations"
            ).fetchone()
            current = int(row["version"])
            if current > SCHEMA_VERSION:
                raise UnsupportedSchemaVersionError(
                    f"Database schema {current} is newer than supported schema {SCHEMA_VERSION}."
                )
            for version, statements in _MIGRATIONS:
                if version <= current:
                    continue
                for statement in statements:
                    self._connection.execute(statement)
                self._connection.execute(
                    "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                    (version, _utc_now_iso()),
                )
            return self.schema_version

    @property
    def schema_version(self) -> int:
        with self._lock:
            self._ensure_open()
            row = self._connection.execute(
                "SELECT COALESCE(MAX(version), 0) AS version FROM schema_migrations"
            ).fetchone()
            return int(row["version"])

    def save_task(self, record: TaskEnvelope, *, overwrite: bool = False) -> None:
        if not isinstance(record, TaskEnvelope):
            raise TypeError("save_task() accepts TaskEnvelope.")
        if not isinstance(overwrite, bool):
            raise TypeError("overwrite must be bool.")
        sql = """INSERT INTO tasks(
            task_id, parent_task_id, correlation_id, status, created_at, input_sha256, record_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?)"""
        values = (
            record.task_id,
            record.parent_task_id,
            record.correlation_id,
            record.status.value,
            record.to_dict()["created_at"],
            record.input_sha256,
            record.to_json(),
        )
        if overwrite:
            sql += """ ON CONFLICT(task_id) DO UPDATE SET
                parent_task_id=excluded.parent_task_id,
                correlation_id=excluded.correlation_id,
                status=excluded.status,
                created_at=excluded.created_at,
                input_sha256=excluded.input_sha256,
                record_json=excluded.record_json"""
        try:
            with self.transaction():
                self._connection.execute(sql, values)
        except sqlite3.IntegrityError as exc:
            raise StorageIntegrityError(f"Task could not be saved: {exc}") from exc

    def get_task(self, task_id: str) -> TaskEnvelope | None:
        task_id = _required_filter(task_id, "task_id")
        with self._lock:
            self._ensure_open()
            row = self._connection.execute(
                "SELECT record_json FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
        return None if row is None else TaskEnvelope.from_json(row["record_json"])

    def save_task_graph(self, graph: TaskGraph) -> None:
        if not isinstance(graph, TaskGraph):
            raise TypeError("save_task_graph() accepts TaskGraph.")
        try:
            with self.transaction():
                self._connection.execute(
                    "INSERT INTO task_graphs(graph_id, task_id, created_at, record_json) VALUES (?, ?, ?, ?)",
                    (graph.graph_id, graph.task_id, graph.to_dict()["created_at"], graph.to_json()),
                )
                for ordinal, node in enumerate(graph.nodes):
                    self._connection.execute(
                        """INSERT INTO task_nodes(node_id, graph_id, ordinal, status, record_json)
                           VALUES (?, ?, ?, ?, ?)""",
                        (node.node_id, graph.graph_id, ordinal, node.status.value, node.to_json()),
                    )
                for node in graph.nodes:
                    for ordinal, dependency_id in enumerate(node.dependencies):
                        self._connection.execute(
                            """INSERT INTO task_node_dependencies(
                                graph_id, node_id, dependency_id, ordinal
                            ) VALUES (?, ?, ?, ?)""",
                            (graph.graph_id, node.node_id, dependency_id, ordinal),
                        )
                    if node.parent_node_id is not None:
                        self._connection.execute(
                            """INSERT INTO task_node_parents(graph_id, node_id, parent_node_id)
                               VALUES (?, ?, ?)""",
                            (graph.graph_id, node.node_id, node.parent_node_id),
                        )
        except sqlite3.IntegrityError as exc:
            raise StorageIntegrityError(f"TaskGraph could not be saved: {exc}") from exc

    def get_task_graph(self, graph_id: str) -> TaskGraph | None:
        graph_id = _required_filter(graph_id, "graph_id")
        with self._lock:
            self._ensure_open()
            row = self._connection.execute(
                "SELECT record_json FROM task_graphs WHERE graph_id = ?", (graph_id,)
            ).fetchone()
        return None if row is None else TaskGraph.from_json(row["record_json"])

    def save_operation(self, record: OperationRecord) -> None:
        if not isinstance(record, OperationRecord):
            raise TypeError("save_operation() accepts OperationRecord.")
        try:
            with self.transaction():
                if record.node_id is not None:
                    row = self._connection.execute(
                        """SELECT tg.task_id FROM task_nodes AS tn
                           JOIN task_graphs AS tg ON tg.graph_id = tn.graph_id
                           WHERE tn.node_id = ?""",
                        (record.node_id,),
                    ).fetchone()
                    if row is None or row["task_id"] != record.task_id:
                        raise StorageReferenceError(
                            "Operation node_id must exist in a graph belonging to the same task."
                        )
                self._connection.execute(
                    """INSERT INTO operations(
                        operation_id, task_id, node_id, status, created_at,
                        started_at, finished_at, record_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        record.operation_id,
                        record.task_id,
                        record.node_id,
                        record.status.value,
                        record.to_dict()["created_at"],
                        record.to_dict()["started_at"],
                        record.to_dict()["finished_at"],
                        record.to_json(),
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise StorageIntegrityError(f"Operation could not be saved: {exc}") from exc

    def get_operation(self, operation_id: str) -> OperationRecord | None:
        operation_id = _required_filter(operation_id, "operation_id")
        return self._get_record("operations", "operation_id", operation_id, OperationRecord)

    def save_verification(self, record: VerificationRecord) -> None:
        if not isinstance(record, VerificationRecord):
            raise TypeError("save_verification() accepts VerificationRecord.")
        try:
            with self.transaction():
                self._connection.execute(
                    """INSERT INTO verifications(
                        verification_id, task_id, subject_type, subject_id,
                        status, checked_at, record_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        record.verification_id,
                        record.task_id,
                        record.subject_type,
                        record.subject_id,
                        record.status.value,
                        record.to_dict()["checked_at"],
                        record.to_json(),
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise StorageIntegrityError(f"Verification could not be saved: {exc}") from exc

    def get_verification(self, verification_id: str) -> VerificationRecord | None:
        verification_id = _required_filter(verification_id, "verification_id")
        return self._get_record("verifications", "verification_id", verification_id, VerificationRecord)

    def save_provenance(self, record: ProvenanceRecord) -> None:
        if not isinstance(record, ProvenanceRecord):
            raise TypeError("save_provenance() accepts ProvenanceRecord.")
        try:
            with self.transaction():
                self._connection.execute(
                    """INSERT INTO provenance(
                        provenance_id, subject_type, subject_id, origin_type,
                        source, created_at, record_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        record.provenance_id,
                        record.subject_type,
                        record.subject_id,
                        record.origin_type.value,
                        record.source,
                        record.to_dict()["created_at"],
                        record.to_json(),
                    ),
                )
                for ordinal, parent_id in enumerate(record.parent_ids):
                    self._connection.execute(
                        """INSERT INTO provenance_parents(provenance_id, parent_id, ordinal)
                           VALUES (?, ?, ?)""",
                        (record.provenance_id, parent_id, ordinal),
                    )
        except sqlite3.IntegrityError as exc:
            raise StorageIntegrityError(f"Provenance could not be saved: {exc}") from exc

    def get_provenance(self, provenance_id: str) -> ProvenanceRecord | None:
        provenance_id = _required_filter(provenance_id, "provenance_id")
        return self._get_record("provenance", "provenance_id", provenance_id, ProvenanceRecord)

    def append_event(self, record: EventRecord) -> int:
        """Append an event and return its database sequence number."""
        if not isinstance(record, EventRecord):
            raise TypeError("append_event() accepts EventRecord.")
        try:
            with self.transaction():
                cursor = self._connection.execute(
                    """INSERT INTO events(
                        event_id, task_id, correlation_id, component, event_type,
                        occurred_at, record_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        record.event_id,
                        record.task_id,
                        record.correlation_id,
                        record.component,
                        record.event_type,
                        record.to_dict()["occurred_at"],
                        record.to_json(),
                    ),
                )
                return int(cursor.lastrowid)
        except sqlite3.IntegrityError as exc:
            raise StorageIntegrityError(f"Event could not be appended: {exc}") from exc

    def get_event(self, event_id: str) -> EventRecord | None:
        event_id = _required_filter(event_id, "event_id")
        return self._get_record("events", "event_id", event_id, EventRecord)

    def list_events(
        self,
        *,
        task_id: str | None = None,
        correlation_id: str | None = None,
        event_type: str | None = None,
        limit: int | None = None,
    ) -> tuple[EventRecord, ...]:
        task_id = _required_filter(task_id, "task_id")
        correlation_id = _required_filter(correlation_id, "correlation_id")
        event_type = _required_filter(event_type, "event_type")
        limit = _validate_limit(limit)
        clauses: list[str] = []
        parameters: list[object] = []
        for column, value in (
            ("task_id", task_id),
            ("correlation_id", correlation_id),
            ("event_type", event_type),
        ):
            if value is not None:
                clauses.append(f"{column} = ?")
                parameters.append(value)
        sql = "SELECT record_json FROM events"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY sequence ASC"
        if limit is not None:
            sql += " LIMIT ?"
            parameters.append(limit)
        with self._lock:
            self._ensure_open()
            rows = self._connection.execute(sql, tuple(parameters)).fetchall()
        return tuple(EventRecord.from_json(row["record_json"]) for row in rows)

    def _get_record(self, table: str, key_column: str, key: str, model_type: type[T]) -> T | None:
        # Table and column names are fixed by internal call sites, never user input.
        with self._lock:
            self._ensure_open()
            row = self._connection.execute(
                f"SELECT record_json FROM {table} WHERE {key_column} = ?", (key,)
            ).fetchone()
        return None if row is None else model_type.from_json(row["record_json"])

    def integrity_check(self) -> tuple[str, ...]:
        with self._lock:
            self._ensure_open()
            rows = self._connection.execute("PRAGMA integrity_check").fetchall()
        return tuple(str(row[0]) for row in rows)

    def foreign_key_check(self) -> tuple[tuple[object, ...], ...]:
        with self._lock:
            self._ensure_open()
            rows = self._connection.execute("PRAGMA foreign_key_check").fetchall()
        return tuple(tuple(row) for row in rows)

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            if self._transaction_depth:
                raise StorageError("Cannot close SQLiteStore inside an active transaction.")
            self._connection.close()
            self._closed = True

    def __enter__(self) -> SQLiteStore:
        self._ensure_open()
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()


__all__ = [
    "SCHEMA_VERSION",
    "SQLiteStore",
    "StorageClosedError",
    "StorageError",
    "StorageIntegrityError",
    "StorageReferenceError",
    "UnsupportedSchemaVersionError",
]
