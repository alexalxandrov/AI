import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from origin.core.models import (
    EventRecord, OperationRecord, OperationStatus, ProvenanceRecord, ProvenanceType,
    TaskEnvelope, TaskGraph, TaskNode, VerificationRecord, VerificationStatus,
)
from origin.core.storage import (
    SCHEMA_VERSION, SQLiteStore, StorageClosedError, StorageError,
    StorageIntegrityError, StorageReferenceError, UnsupportedSchemaVersionError,
)


class SQLiteStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp.name) / "origin.sqlite3"
        self.store = SQLiteStore(self.db_path)
        self.task = TaskEnvelope(
            source_text="Проверить хранилище", task_id="task-main", correlation_id="corr-main"
        )
        self.store.save_task(self.task)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_new_database_migrates_and_migrate_is_idempotent(self):
        self.assertEqual(self.store.schema_version, SCHEMA_VERSION)
        self.assertEqual(self.store.migrate(), SCHEMA_VERSION)
        with self.store._lock:
            foreign_keys = self.store._connection.execute("PRAGMA foreign_keys").fetchone()[0]
        self.assertEqual(foreign_keys, 1)

    def test_task_round_trip_and_explicit_overwrite(self):
        self.assertEqual(self.store.get_task(self.task.task_id), self.task)
        updated = TaskEnvelope(
            source_text=self.task.source_text,
            task_id=self.task.task_id,
            correlation_id=self.task.correlation_id,
            status="running",
        )
        with self.assertRaises(StorageIntegrityError):
            self.store.save_task(updated)
        self.store.save_task(updated, overwrite=True)
        self.assertEqual(self.store.get_task(self.task.task_id), updated)

    def test_task_parent_must_exist(self):
        child = TaskEnvelope(source_text="child", task_id="child", parent_task_id="missing")
        with self.assertRaises(StorageIntegrityError):
            self.store.save_task(child)

    def test_task_graph_is_saved_atomically_with_relations(self):
        graph = TaskGraph(
            task_id=self.task.task_id,
            graph_id="graph-1",
            nodes=(
                TaskNode(node_id="node-1", node_type="input", title="Вход"),
                TaskNode(node_id="node-2", node_type="operation", title="Сложение",
                         dependencies=("node-1",), parent_node_id="node-1"),
            ),
        )
        self.store.save_task_graph(graph)
        self.assertEqual(self.store.get_task_graph(graph.graph_id), graph)
        with self.store._lock:
            deps = self.store._connection.execute(
                "SELECT node_id, dependency_id FROM task_node_dependencies"
            ).fetchall()
            parents = self.store._connection.execute(
                "SELECT node_id, parent_node_id FROM task_node_parents"
            ).fetchall()
        self.assertEqual((deps[0]["node_id"], deps[0]["dependency_id"]), ("node-2", "node-1"))
        self.assertEqual((parents[0]["node_id"], parents[0]["parent_node_id"]), ("node-2", "node-1"))

    def test_graph_requires_existing_task(self):
        with self.assertRaises(StorageIntegrityError):
            self.store.save_task_graph(TaskGraph(task_id="missing-task", nodes=()))

    def test_operation_round_trip_and_task_node_consistency(self):
        graph = TaskGraph(
            task_id=self.task.task_id,
            graph_id="graph-op",
            nodes=(TaskNode(node_id="node-op", node_type="operation", title="Вычисление"),),
        )
        self.store.save_task_graph(graph)
        base = datetime.now(timezone.utc)
        operation = OperationRecord(
            task_id=self.task.task_id, engine_id="math", engine_version="0.1",
            algorithm="addition", operation_id="operation-1", node_id="node-op",
            status=OperationStatus.SUCCEEDED, created_at=base,
            started_at=base + timedelta(milliseconds=1),
            finished_at=base + timedelta(milliseconds=2),
        )
        self.store.save_operation(operation)
        self.assertEqual(self.store.get_operation(operation.operation_id), operation)

    def test_operation_cannot_point_to_node_of_another_task(self):
        other = TaskEnvelope(source_text="other", task_id="task-other")
        self.store.save_task(other)
        self.store.save_task_graph(TaskGraph(
            task_id=other.task_id, graph_id="graph-other",
            nodes=(TaskNode(node_id="node-other", node_type="step", title="Другой"),),
        ))
        operation = OperationRecord(
            task_id=self.task.task_id, engine_id="math", engine_version="1",
            algorithm="sample", node_id="node-other",
        )
        with self.assertRaises(StorageReferenceError):
            self.store.save_operation(operation)

    def test_verification_round_trip(self):
        record = VerificationRecord(
            subject_type="operation", subject_id="operation-1",
            verifier="exact-checker", method="recompute",
            verification_id="verification-1", task_id=self.task.task_id,
            status=VerificationStatus.PASSED, independent=True,
        )
        self.store.save_verification(record)
        self.assertEqual(self.store.get_verification(record.verification_id), record)

    def test_provenance_parent_links_round_trip(self):
        parent = ProvenanceRecord(
            subject_type="parameter", subject_id="constant-x",
            origin_type=ProvenanceType.ALGORITHM_CONSTANT,
            source="origin.math", provenance_id="prov-parent",
        )
        child = ProvenanceRecord(
            subject_type="result", subject_id="result-1",
            origin_type=ProvenanceType.DERIVED_VALUE, source="operation-1",
            provenance_id="prov-child", parent_ids=("prov-parent",),
        )
        self.store.save_provenance(parent)
        self.store.save_provenance(child)
        self.assertEqual(self.store.get_provenance("prov-child"), child)

    def test_provenance_requires_existing_parent(self):
        child = ProvenanceRecord(
            subject_type="result", subject_id="result-2",
            origin_type=ProvenanceType.DERIVED_VALUE, source="operation",
            parent_ids=("missing-provenance",),
        )
        with self.assertRaises(StorageIntegrityError):
            self.store.save_provenance(child)
        self.assertIsNone(self.store.get_provenance(child.provenance_id))

    def test_events_round_trip_and_filter_in_sequence_order(self):
        first = EventRecord(component="engine", event_type="task.started",
                            event_id="event-1", task_id=self.task.task_id, correlation_id="corr-a")
        second = EventRecord(component="engine", event_type="operation.completed",
                             event_id="event-2", task_id=self.task.task_id, correlation_id="corr-a")
        third = EventRecord(component="engine", event_type="task.started",
                            event_id="event-3", task_id=self.task.task_id, correlation_id="corr-b")
        self.assertEqual(self.store.append_event(first), 1)
        self.assertEqual(self.store.append_event(second), 2)
        self.assertEqual(self.store.append_event(third), 3)
        self.assertEqual(self.store.get_event("event-2"), second)
        self.assertEqual(self.store.list_events(), (first, second, third))
        self.assertEqual(self.store.list_events(correlation_id="corr-a"), (first, second))
        self.assertEqual(self.store.list_events(event_type="task.started"), (first, third))
        self.assertEqual(self.store.list_events(limit=1), (first,))
        self.assertEqual(self.store.list_events(limit=0), ())

    def test_event_task_reference_must_exist(self):
        record = EventRecord(component="engine", event_type="task.event", task_id="missing-task")
        with self.assertRaises(StorageIntegrityError):
            self.store.append_event(record)

    def test_duplicate_event_id_is_rejected(self):
        record = EventRecord(component="engine", event_type="same", event_id="duplicate-event")
        self.store.append_event(record)
        with self.assertRaises(StorageIntegrityError):
            self.store.append_event(record)

    def test_outer_transaction_rolls_back_nested_successful_writes(self):
        new_task = TaskEnvelope(source_text="temporary", task_id="task-temporary")
        invalid_event = EventRecord(component="engine", event_type="invalid.reference", task_id="missing")
        with self.assertRaises(StorageIntegrityError):
            with self.store.transaction():
                self.store.save_task(new_task)
                self.store.append_event(invalid_event)
        self.assertIsNone(self.store.get_task(new_task.task_id))

    def test_nested_savepoint_can_rollback_without_aborting_outer_transaction(self):
        first = TaskEnvelope(source_text="first", task_id="nested-first")
        second = TaskEnvelope(source_text="second", task_id="nested-second")
        with self.store.transaction():
            self.store.save_task(first)
            with self.assertRaises(StorageIntegrityError):
                self.store.save_task(first)
            self.store.save_task(second)
        self.assertEqual(self.store.get_task(first.task_id), first)
        self.assertEqual(self.store.get_task(second.task_id), second)

    def test_records_survive_reopen(self):
        event = EventRecord(
            component="storage", event_type="persisted",
            task_id=self.task.task_id, event_id="persisted-event",
        )
        self.store.append_event(event)
        self.store.close()
        reopened = SQLiteStore(self.db_path)
        try:
            self.assertEqual(reopened.get_task(self.task.task_id), self.task)
            self.assertEqual(reopened.get_event(event.event_id), event)
            self.assertEqual(reopened.integrity_check(), ("ok",))
            self.assertEqual(reopened.foreign_key_check(), ())
        finally:
            reopened.close()
        self.store = SQLiteStore(self.db_path)

    def test_concurrent_event_appends_are_serialised(self):
        records = [
            EventRecord(component="parallel", event_type="sample", event_id=f"parallel-{number}")
            for number in range(60)
        ]
        with ThreadPoolExecutor(max_workers=6) as pool:
            sequences = list(pool.map(self.store.append_event, records))
        self.assertEqual(len(set(sequences)), len(records))
        self.assertEqual(len(self.store.list_events()), len(records))
        self.assertEqual(tuple(sorted(sequences)), tuple(range(1, len(records) + 1)))

    def test_integrity_and_foreign_key_checks_are_clean(self):
        self.assertEqual(self.store.integrity_check(), ("ok",))
        self.assertEqual(self.store.foreign_key_check(), ())

    def test_close_is_idempotent_and_rejects_future_calls(self):
        self.store.close()
        self.store.close()
        with self.assertRaises(StorageClosedError):
            self.store.get_task(self.task.task_id)

    def test_cannot_close_inside_active_transaction(self):
        with self.store.transaction():
            with self.assertRaises(StorageError):
                self.store.close()

    def test_future_schema_version_is_rejected(self):
        path = Path(self.temp.name) / "future.sqlite3"
        connection = sqlite3.connect(path)
        connection.execute(
            "CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
            (SCHEMA_VERSION + 99, "2026-12-31T00:00:00Z"),
        )
        connection.commit()
        connection.close()
        with self.assertRaises(UnsupportedSchemaVersionError):
            SQLiteStore(path)


if __name__ == "__main__":
    unittest.main()
