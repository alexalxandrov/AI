"""Validated, dependency-free data contracts for the ORIGIN core.

These records describe real tasks and operations. They do not execute work,
load models, or infer events. Timestamps are normalised to UTC and serialised
with an explicit Z suffix.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import MISSING, dataclass, field, fields
from datetime import datetime, timezone
from enum import Enum
from types import MappingProxyType
from typing import Any, TypeVar
from uuid import uuid4


class ModelValidationError(ValueError):
    """Raised when a core record violates its data contract."""


def _new_id() -> str:
    return str(uuid4())


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _identifier(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ModelValidationError(f"{field_name} must be a non-empty string.")
    if value != value.strip() or len(value) > 128 or any(ch.isspace() for ch in value):
        raise ModelValidationError(f"{field_name} must be <=128 characters without whitespace.")
    return value


def _text(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ModelValidationError(f"{field_name} must be a non-empty string.")
    return value


def _optional_text(value: Any, field_name: str) -> str | None:
    if value is None:
        return None
    return _text(value, field_name)


def _optional_identifier(value: Any, field_name: str) -> str | None:
    if value is None:
        return None
    return _identifier(value, field_name)


def _enum(value: Any, enum_type: type[Enum], field_name: str) -> Enum:
    if isinstance(value, enum_type):
        return value
    try:
        return enum_type(value)
    except (TypeError, ValueError) as exc:
        allowed = ", ".join(item.value for item in enum_type)
        raise ModelValidationError(f"{field_name} must be one of: {allowed}.") from exc


def _datetime(value: Any, field_name: str) -> datetime:
    if isinstance(value, str):
        candidate = value[:-1] + "+00:00" if value.endswith("Z") else value
        try:
            value = datetime.fromisoformat(candidate)
        except ValueError as exc:
            raise ModelValidationError(f"{field_name} must be an ISO-8601 timestamp.") from exc
    if not isinstance(value, datetime):
        raise ModelValidationError(f"{field_name} must be a datetime or ISO-8601 string.")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ModelValidationError(f"{field_name} must include an explicit timezone.")
    return value.astimezone(timezone.utc)


def _optional_datetime(value: Any, field_name: str) -> datetime | None:
    if value is None:
        return None
    return _datetime(value, field_name)


def _format_datetime(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _string_tuple(value: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ModelValidationError(f"{field_name} must be a sequence of strings.")
    result = tuple(_text(item, f"{field_name} item") for item in value)
    if len(set(result)) != len(result):
        raise ModelValidationError(f"{field_name} must not contain duplicates.")
    return result


def _freeze_json(value: Any, field_name: str = "value") -> Any:
    """Validate and copy a JSON value into recursively immutable containers."""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ModelValidationError(f"{field_name} must not contain NaN or infinity.")
        return value
    if isinstance(value, Mapping):
        frozen: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise ModelValidationError(f"{field_name} object keys must be strings.")
            frozen[key] = _freeze_json(item, f"{field_name}.{key}")
        return MappingProxyType(frozen)
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_json(item, f"{field_name} item") for item in value)
    raise ModelValidationError(f"{field_name} contains a value that is not JSON-serialisable.")


def _json_object(value: Any, field_name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ModelValidationError(f"{field_name} must be a JSON object.")
    frozen = _freeze_json(value, field_name)
    return frozen


def _optional_sha256(value: Any, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", value):
        raise ModelValidationError(f"{field_name} must be a 64-character SHA-256 hex digest.")
    return value.lower()


def _bool(value: Any, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise ModelValidationError(f"{field_name} must be a boolean.")
    return value


def _optional_int(value: Any, field_name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ModelValidationError(f"{field_name} must be a non-negative integer.")
    return value


def _to_json_value(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return _format_datetime(value)
    if isinstance(value, JsonModel):
        return value.to_dict()
    if isinstance(value, Mapping):
        return {key: _to_json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_to_json_value(item) for item in value]
    return value


T = TypeVar("T", bound="JsonModel")


class JsonModel:
    """Mixin for deterministic JSON round-tripping of immutable records."""

    def to_dict(self) -> dict[str, Any]:
        return {item.name: _to_json_value(getattr(self, item.name)) for item in fields(self)}

    def to_json(self, *, indent: int | None = None) -> str:
        options: dict[str, Any] = {
            "ensure_ascii": False,
            "sort_keys": True,
            "allow_nan": False,
        }
        if indent is None:
            options["separators"] = (",", ":")
        else:
            options["indent"] = indent
        return json.dumps(self.to_dict(), **options)

    @classmethod
    def from_json(cls: type[T], raw: str) -> T:
        if not isinstance(raw, str):
            raise ModelValidationError("JSON input must be a string.")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ModelValidationError(f"Invalid JSON: {exc.msg}.") from exc
        return cls.from_dict(payload)

    @classmethod
    def from_dict(cls: type[T], payload: Mapping[str, Any]) -> T:
        raise NotImplementedError


def _construct(
    model_type: type[T],
    payload: Mapping[str, Any],
    converters: Mapping[str, Any] | None = None,
) -> T:
    if not isinstance(payload, Mapping):
        raise ModelValidationError(f"{model_type.__name__} payload must be a JSON object.")
    allowed = {item.name for item in fields(model_type)}
    unknown = set(payload) - allowed
    if unknown:
        raise ModelValidationError(
            f"{model_type.__name__} contains unknown fields: {', '.join(sorted(unknown))}."
        )
    values = dict(payload)
    for key, converter in (converters or {}).items():
        if key in values:
            values[key] = converter(values[key])
    try:
        return model_type(**values)
    except TypeError as exc:
        raise ModelValidationError(f"Invalid {model_type.__name__} fields: {exc}") from exc


class TaskStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"
    NEEDS_CLARIFICATION = "needs_clarification"
    UNSUPPORTED = "unsupported"


class TaskNodeStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BLOCKED = "blocked"
    PRUNED = "pruned"
    CANCELLED = "cancelled"
    NEEDS_REVIEW = "needs_review"


class OperationStatus(str, Enum):
    PLANNED = "planned"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BLOCKED = "blocked"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"
    UNVERIFIED = "unverified"


class VerificationStatus(str, Enum):
    PASSED = "passed"
    FAILED = "failed"
    INCONCLUSIVE = "inconclusive"
    NOT_RUN = "not_run"


class ProvenanceType(str, Enum):
    USER_INPUT = "user_input"
    MEASURED_DATA = "measured_data"
    DERIVED_VALUE = "derived_value"
    ALGORITHM_CONSTANT = "algorithm_constant"
    EVOLVED_PARAMETER = "evolved_parameter"
    IMPORTED_KNOWLEDGE = "imported_knowledge"
    EXTERNAL_OBSERVATION = "external_observation"
    SYSTEM_DEFAULT = "system_default"


@dataclass(frozen=True, slots=True)
class TaskEnvelope(JsonModel):
    """Immutable intake record for one user/system task."""

    source_text: str
    request_source: str = "user"
    task_type: str = "unclassified"
    goal: str | None = None
    task_id: str = field(default_factory=_new_id)
    correlation_id: str = field(default_factory=_new_id)
    input_sha256: str | None = None
    status: TaskStatus = TaskStatus.QUEUED
    inputs: Mapping[str, Any] = field(default_factory=dict)
    constraints: tuple[str, ...] = ()
    acceptance_criteria: tuple[str, ...] = ()
    budget: Mapping[str, Any] = field(default_factory=dict)
    parent_task_id: str | None = None
    created_at: datetime = field(default_factory=_utc_now)

    def __post_init__(self) -> None:
        _text(self.source_text, "source_text")
        _text(self.request_source, "request_source")
        _text(self.task_type, "task_type")
        object.__setattr__(self, "task_id", _identifier(self.task_id, "task_id"))
        object.__setattr__(self, "correlation_id", _identifier(self.correlation_id, "correlation_id"))
        object.__setattr__(self, "parent_task_id", _optional_identifier(self.parent_task_id, "parent_task_id"))
        object.__setattr__(self, "goal", _optional_text(self.goal, "goal"))
        object.__setattr__(self, "status", _enum(self.status, TaskStatus, "status"))
        object.__setattr__(self, "created_at", _datetime(self.created_at, "created_at"))
        digest = hashlib.sha256(self.source_text.encode("utf-8")).hexdigest()
        supplied_digest = _optional_sha256(self.input_sha256, "input_sha256")
        if supplied_digest is not None and supplied_digest != digest:
            raise ModelValidationError("input_sha256 does not match source_text.")
        object.__setattr__(self, "input_sha256", digest)
        object.__setattr__(self, "inputs", _json_object(self.inputs, "inputs"))
        object.__setattr__(self, "budget", _json_object(self.budget, "budget"))
        object.__setattr__(self, "constraints", _string_tuple(self.constraints, "constraints"))
        object.__setattr__(
            self, "acceptance_criteria",
            _string_tuple(self.acceptance_criteria, "acceptance_criteria"),
        )

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> TaskEnvelope:
        return _construct(cls, payload, {"status": lambda value: _enum(value, TaskStatus, "status")})


@dataclass(frozen=True, slots=True)
class TaskNode(JsonModel):
    """One executable, verifiable, or decision-bearing node in a task graph."""

    node_type: str
    title: str
    node_id: str = field(default_factory=_new_id)
    objective: str | None = None
    status: TaskNodeStatus = TaskNodeStatus.QUEUED
    dependencies: tuple[str, ...] = ()
    parent_node_id: str | None = None
    reason: str | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _text(self.node_type, "node_type")
        _text(self.title, "title")
        object.__setattr__(self, "node_id", _identifier(self.node_id, "node_id"))
        object.__setattr__(self, "objective", _optional_text(self.objective, "objective"))
        object.__setattr__(self, "reason", _optional_text(self.reason, "reason"))
        object.__setattr__(self, "status", _enum(self.status, TaskNodeStatus, "status"))
        object.__setattr__(self, "dependencies", _string_tuple(self.dependencies, "dependencies"))
        object.__setattr__(self, "parent_node_id", _optional_identifier(self.parent_node_id, "parent_node_id"))
        object.__setattr__(self, "metadata", _json_object(self.metadata, "metadata"))

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> TaskNode:
        return _construct(
            cls, payload,
            {"status": lambda value: _enum(value, TaskNodeStatus, "status")},
        )


@dataclass(frozen=True, slots=True)
class TaskGraph(JsonModel):
    """A dependency DAG. Unknown references and all cycles are rejected."""

    task_id: str
    nodes: tuple[TaskNode, ...]
    graph_id: str = field(default_factory=_new_id)
    created_at: datetime = field(default_factory=_utc_now)

    def __post_init__(self) -> None:
        object.__setattr__(self, "task_id", _identifier(self.task_id, "task_id"))
        object.__setattr__(self, "graph_id", _identifier(self.graph_id, "graph_id"))
        object.__setattr__(self, "created_at", _datetime(self.created_at, "created_at"))
        if isinstance(self.nodes, (str, bytes)) or not isinstance(self.nodes, Sequence):
            raise ModelValidationError("nodes must be a sequence of TaskNode records.")
        nodes = tuple(self.nodes)
        if any(not isinstance(node, TaskNode) for node in nodes):
            raise ModelValidationError("Every graph node must be a TaskNode.")
        object.__setattr__(self, "nodes", nodes)
        by_id = {node.node_id: node for node in nodes}
        if len(by_id) != len(nodes):
            raise ModelValidationError("TaskGraph contains duplicate node_id values.")
        for node in nodes:
            if node.node_id in node.dependencies:
                raise ModelValidationError(f"Node {node.node_id} cannot depend on itself.")
            missing = set(node.dependencies) - set(by_id)
            if missing:
                raise ModelValidationError(
                    f"Node {node.node_id} references missing dependencies: {', '.join(sorted(missing))}."
                )
            if node.parent_node_id == node.node_id:
                raise ModelValidationError(f"Node {node.node_id} cannot be its own parent.")
            if node.parent_node_id is not None and node.parent_node_id not in by_id:
                raise ModelValidationError(
                    f"Node {node.node_id} references missing parent {node.parent_node_id}."
                )
        self.topological_order()
        self._validate_parent_tree(by_id)

    @staticmethod
    def _validate_parent_tree(by_id: Mapping[str, TaskNode]) -> None:
        for start in by_id:
            seen: set[str] = set()
            current: str | None = start
            while current is not None:
                if current in seen:
                    raise ModelValidationError("TaskGraph parent_node_id relationships contain a cycle.")
                seen.add(current)
                current = by_id[current].parent_node_id

    def topological_order(self) -> tuple[str, ...]:
        by_id = {node.node_id: node for node in self.nodes}
        indegree = {node.node_id: len(node.dependencies) for node in self.nodes}
        dependents: dict[str, list[str]] = {node.node_id: [] for node in self.nodes}
        for node in self.nodes:
            for dependency in node.dependencies:
                dependents[dependency].append(node.node_id)
        ready = deque(node.node_id for node in self.nodes if indegree[node.node_id] == 0)
        ordered: list[str] = []
        while ready:
            current = ready.popleft()
            ordered.append(current)
            for dependent in dependents[current]:
                indegree[dependent] -= 1
                if indegree[dependent] == 0:
                    ready.append(dependent)
        if len(ordered) != len(self.nodes):
            raise ModelValidationError("TaskGraph dependency relationships contain a cycle.")
        return tuple(ordered)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> TaskGraph:
        def parse_nodes(value: Any) -> tuple[TaskNode, ...]:
            if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
                raise ModelValidationError("nodes must be a sequence.")
            return tuple(item if isinstance(item, TaskNode) else TaskNode.from_dict(item) for item in value)
        return _construct(cls, payload, {"nodes": parse_nodes})


@dataclass(frozen=True, slots=True)
class OperationRecord(JsonModel):
    """Audit record for an actual or planned algorithmic operation."""

    task_id: str
    engine_id: str
    engine_version: str
    algorithm: str
    operation_id: str = field(default_factory=_new_id)
    node_id: str | None = None
    status: OperationStatus = OperationStatus.PLANNED
    created_at: datetime = field(default_factory=_utc_now)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    input_hashes: tuple[str, ...] = ()
    result_hash: str | None = None
    arguments: Mapping[str, Any] = field(default_factory=dict)
    preconditions: tuple[str, ...] = ()
    counters: Mapping[str, Any] = field(default_factory=dict)
    deterministic: bool = True
    seed: int | None = None
    output: Any = None
    verification_ids: tuple[str, ...] = ()
    provenance_ids: tuple[str, ...] = ()
    event_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in ("task_id", "engine_id", "engine_version", "algorithm"):
            _text(getattr(self, name), name)
        object.__setattr__(self, "operation_id", _identifier(self.operation_id, "operation_id"))
        object.__setattr__(self, "node_id", _optional_identifier(self.node_id, "node_id"))
        object.__setattr__(self, "status", _enum(self.status, OperationStatus, "status"))
        object.__setattr__(self, "created_at", _datetime(self.created_at, "created_at"))
        object.__setattr__(self, "started_at", _optional_datetime(self.started_at, "started_at"))
        object.__setattr__(self, "finished_at", _optional_datetime(self.finished_at, "finished_at"))
        input_hashes = tuple(_optional_sha256(item, "input_hashes item") for item in self.input_hashes)
        if any(item is None for item in input_hashes):
            raise ModelValidationError("input_hashes cannot contain null values.")
        object.__setattr__(self, "input_hashes", input_hashes)
        object.__setattr__(self, "result_hash", _optional_sha256(self.result_hash, "result_hash"))
        object.__setattr__(self, "arguments", _json_object(self.arguments, "arguments"))
        object.__setattr__(self, "counters", _json_object(self.counters, "counters"))
        object.__setattr__(self, "preconditions", _string_tuple(self.preconditions, "preconditions"))
        object.__setattr__(self, "verification_ids", _string_tuple(self.verification_ids, "verification_ids"))
        object.__setattr__(self, "provenance_ids", _string_tuple(self.provenance_ids, "provenance_ids"))
        object.__setattr__(self, "event_ids", _string_tuple(self.event_ids, "event_ids"))
        object.__setattr__(self, "deterministic", _bool(self.deterministic, "deterministic"))
        object.__setattr__(self, "seed", _optional_int(self.seed, "seed"))
        object.__setattr__(self, "output", _freeze_json(self.output, "output"))
        if self.started_at is not None and self.started_at < self.created_at:
            raise ModelValidationError("started_at cannot precede created_at.")
        if self.finished_at is not None:
            if self.finished_at < self.created_at:
                raise ModelValidationError("finished_at cannot precede created_at.")
            if self.started_at is not None and self.finished_at < self.started_at:
                raise ModelValidationError("finished_at cannot precede started_at.")
        if self.status is OperationStatus.RUNNING:
            if self.started_at is None or self.finished_at is not None:
                raise ModelValidationError("A running operation requires started_at and no finished_at.")
        elif self.status is OperationStatus.PLANNED:
            if self.started_at is not None or self.finished_at is not None:
                raise ModelValidationError("A planned operation cannot have started_at or finished_at.")
        else:
            if self.finished_at is None:
                raise ModelValidationError("A completed operation status requires finished_at.")
            if self.status in {OperationStatus.SUCCEEDED, OperationStatus.FAILED, OperationStatus.UNVERIFIED}:
                if self.started_at is None:
                    raise ModelValidationError(f"{self.status.value} operation requires started_at.")

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> OperationRecord:
        return _construct(
            cls, payload,
            {
                "status": lambda value: _enum(value, OperationStatus, "status"),
                "created_at": lambda value: _datetime(value, "created_at"),
                "started_at": lambda value: _optional_datetime(value, "started_at"),
                "finished_at": lambda value: _optional_datetime(value, "finished_at"),
            },
        )


@dataclass(frozen=True, slots=True)
class VerificationRecord(JsonModel):
    """Evidence and result of an explicit verification procedure."""

    subject_type: str
    subject_id: str
    verifier: str
    method: str
    verification_id: str = field(default_factory=_new_id)
    status: VerificationStatus = VerificationStatus.NOT_RUN
    task_id: str | None = None
    independent: bool = False
    evidence: tuple[str, ...] = ()
    details: Mapping[str, Any] = field(default_factory=dict)
    checked_at: datetime = field(default_factory=_utc_now)

    def __post_init__(self) -> None:
        for name in ("subject_type", "verifier", "method"):
            _text(getattr(self, name), name)
        object.__setattr__(self, "subject_id", _identifier(self.subject_id, "subject_id"))
        object.__setattr__(self, "verification_id", _identifier(self.verification_id, "verification_id"))
        object.__setattr__(self, "task_id", _optional_identifier(self.task_id, "task_id"))
        object.__setattr__(self, "status", _enum(self.status, VerificationStatus, "status"))
        object.__setattr__(self, "independent", _bool(self.independent, "independent"))
        object.__setattr__(self, "evidence", _string_tuple(self.evidence, "evidence"))
        object.__setattr__(self, "details", _json_object(self.details, "details"))
        object.__setattr__(self, "checked_at", _datetime(self.checked_at, "checked_at"))

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> VerificationRecord:
        return _construct(
            cls, payload,
            {"status": lambda value: _enum(value, VerificationStatus, "status")},
        )


@dataclass(frozen=True, slots=True)
class ProvenanceRecord(JsonModel):
    """Lineage of a value, result, parameter, or decision."""

    subject_type: str
    subject_id: str
    origin_type: ProvenanceType
    source: str
    provenance_id: str = field(default_factory=_new_id)
    method: str | None = None
    method_version: str | None = None
    parent_ids: tuple[str, ...] = ()
    artifact_sha256: str | None = None
    details: Mapping[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=_utc_now)

    def __post_init__(self) -> None:
        for name in ("subject_type", "source"):
            _text(getattr(self, name), name)
        object.__setattr__(self, "subject_id", _identifier(self.subject_id, "subject_id"))
        object.__setattr__(self, "provenance_id", _identifier(self.provenance_id, "provenance_id"))
        object.__setattr__(self, "origin_type", _enum(self.origin_type, ProvenanceType, "origin_type"))
        object.__setattr__(self, "method", _optional_text(self.method, "method"))
        object.__setattr__(self, "method_version", _optional_text(self.method_version, "method_version"))
        object.__setattr__(self, "parent_ids", _string_tuple(self.parent_ids, "parent_ids"))
        if self.provenance_id in self.parent_ids:
            raise ModelValidationError("A provenance record cannot be its own parent.")
        object.__setattr__(self, "artifact_sha256", _optional_sha256(self.artifact_sha256, "artifact_sha256"))
        object.__setattr__(self, "details", _json_object(self.details, "details"))
        object.__setattr__(self, "created_at", _datetime(self.created_at, "created_at"))

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> ProvenanceRecord:
        return _construct(
            cls, payload,
            {"origin_type": lambda value: _enum(value, ProvenanceType, "origin_type")},
        )


@dataclass(frozen=True, slots=True)
class EventRecord(JsonModel):
    """A timestamped, attributable event emitted by a real component."""

    component: str
    event_type: str
    event_id: str = field(default_factory=_new_id)
    occurred_at: datetime = field(default_factory=_utc_now)
    task_id: str | None = None
    correlation_id: str = field(default_factory=_new_id)
    message: str | None = None
    payload: Mapping[str, Any] = field(default_factory=dict)
    provenance_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _text(self.component, "component")
        _text(self.event_type, "event_type")
        object.__setattr__(self, "event_id", _identifier(self.event_id, "event_id"))
        object.__setattr__(self, "task_id", _optional_identifier(self.task_id, "task_id"))
        object.__setattr__(self, "correlation_id", _identifier(self.correlation_id, "correlation_id"))
        object.__setattr__(self, "message", _optional_text(self.message, "message"))
        object.__setattr__(self, "occurred_at", _datetime(self.occurred_at, "occurred_at"))
        object.__setattr__(self, "payload", _json_object(self.payload, "payload"))
        object.__setattr__(self, "provenance_ids", _string_tuple(self.provenance_ids, "provenance_ids"))

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> EventRecord:
        return _construct(cls, payload)


__all__ = [
    "EventRecord",
    "JsonModel",
    "ModelValidationError",
    "OperationRecord",
    "OperationStatus",
    "ProvenanceRecord",
    "ProvenanceType",
    "TaskEnvelope",
    "TaskGraph",
    "TaskNode",
    "TaskNodeStatus",
    "TaskStatus",
    "VerificationRecord",
    "VerificationStatus",
]
