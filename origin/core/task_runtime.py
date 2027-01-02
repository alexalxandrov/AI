"""Transactional task lifecycle service for ORIGIN.

TaskRuntime coordinates typed task records, SQLite persistence, durable events,
and provenance. It deliberately does not execute task nodes or solver code.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Iterable
from uuid import NAMESPACE_URL, uuid4, uuid5

from .events import DurableEventBus, DurableEventPublishReceipt
from .models import (
    EventRecord,
    ProvenanceRecord,
    ProvenanceType,
    TaskEnvelope,
    TaskGraph,
    TaskNodeStatus,
    TaskStatus,
)
from .storage import SQLiteStore, StoredEvent


RUNTIME_VERSION = "0.1.0"


class TaskRuntimeError(RuntimeError):
    """Base class for task lifecycle errors."""


class TaskNotFoundError(TaskRuntimeError):
    """Raised when an operation references an unknown task."""


class TaskRuntimeConflictError(TaskRuntimeError):
    """Raised when an idempotency key is reused for different task data."""


class TaskTransitionError(TaskRuntimeError):
    """Raised when a task status transition is not allowed."""


class TaskRetryError(TaskRuntimeError):
    """Raised when a retry does not follow the approved child-task policy."""


@dataclass(frozen=True, slots=True)
class TaskCommandResult:
    """Durable outcome of one task lifecycle command."""

    task_id: str
    status: TaskStatus
    changed: bool
    event_id: str | None
    event_sequence: int | None
    duplicate: bool
    provenance_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class TaskTrace:
    """Persisted task state and its ordered event/provenance history."""

    task: TaskEnvelope
    graphs: tuple[TaskGraph, ...]
    events: tuple[StoredEvent, ...]
    provenance: tuple[ProvenanceRecord, ...]


_ALLOWED_TRANSITIONS: dict[TaskStatus, frozenset[TaskStatus]] = {
    TaskStatus.QUEUED: frozenset({
        TaskStatus.RUNNING,
        TaskStatus.BLOCKED,
        TaskStatus.CANCELLED,
        TaskStatus.NEEDS_CLARIFICATION,
        TaskStatus.UNSUPPORTED,
    }),
    TaskStatus.RUNNING: frozenset({
        TaskStatus.SUCCEEDED,
        TaskStatus.FAILED,
        TaskStatus.BLOCKED,
        TaskStatus.CANCELLED,
        TaskStatus.NEEDS_CLARIFICATION,
    }),
    TaskStatus.BLOCKED: frozenset({
        TaskStatus.QUEUED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
    }),
    TaskStatus.NEEDS_CLARIFICATION: frozenset({TaskStatus.CANCELLED}),
    TaskStatus.SUCCEEDED: frozenset(),
    TaskStatus.FAILED: frozenset(),
    TaskStatus.CANCELLED: frozenset(),
    TaskStatus.UNSUPPORTED: frozenset(),
}


def _stable_id(kind: str, value: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"origin:{kind}:{value}"))


def _task_input_provenance(
    task: TaskEnvelope, parent_provenance_id: str | None = None
) -> ProvenanceRecord:
    return ProvenanceRecord(
        subject_type="task",
        subject_id=task.task_id,
        origin_type=ProvenanceType.USER_INPUT,
        source=task.request_source,
        provenance_id=_stable_id("task-input", task.task_id),
        method="TaskRuntime.submit_task",
        method_version=RUNTIME_VERSION,
        parent_ids=(parent_provenance_id,) if parent_provenance_id is not None else (),
        details={
            "input_sha256": task.input_sha256,
            "request_source": task.request_source,
            "task_type": task.task_type,
        },
        created_at=task.created_at,
    )


def _task_received_event(
    task: TaskEnvelope, provenance_id: str
) -> EventRecord:
    return EventRecord(
        component="task_runtime",
        event_type="task.received",
        event_id=_stable_id("task-received", task.task_id),
        occurred_at=task.created_at,
        task_id=task.task_id,
        correlation_id=task.correlation_id,
        message=f"Task accepted: {task.task_id}",
        payload={
            "task_type": task.task_type,
            "goal": task.goal,
            "input_sha256": task.input_sha256,
            "status": TaskStatus.QUEUED.value,
            "parent_task_id": task.parent_task_id,
        },
        provenance_ids=(provenance_id,),
    )


def _task_graph_provenance(
    task: TaskEnvelope,
    graph: TaskGraph,
    input_provenance_id: str,
) -> ProvenanceRecord:
    return ProvenanceRecord(
        subject_type="task_graph",
        subject_id=graph.graph_id,
        origin_type=ProvenanceType.DERIVED_VALUE,
        source="ORIGIN TaskRuntime",
        provenance_id=_stable_id("task-graph", graph.graph_id),
        method="TaskRuntime.save_task_graph",
        method_version=RUNTIME_VERSION,
        parent_ids=(input_provenance_id,),
        details={
            "task_id": task.task_id,
            "node_count": len(graph.nodes),
            "topological_order": list(graph.topological_order()),
        },
        created_at=graph.created_at,
    )


def _task_graph_event(
    task: TaskEnvelope,
    graph: TaskGraph,
    graph_provenance_id: str,
    input_provenance_id: str,
) -> EventRecord:
    return EventRecord(
        component="task_runtime",
        event_type="task.graph_created",
        event_id=_stable_id("task-graph-created", graph.graph_id),
        occurred_at=graph.created_at,
        task_id=task.task_id,
        correlation_id=task.correlation_id,
        message=f"Task graph created: {graph.graph_id}",
        payload={
            "graph_id": graph.graph_id,
            "node_count": len(graph.nodes),
            "topological_order": list(graph.topological_order()),
        },
        provenance_ids=(input_provenance_id, graph_provenance_id),
    )


def _normalise_status(value: TaskStatus | str) -> TaskStatus:
    if isinstance(value, TaskStatus):
        return value
    try:
        return TaskStatus(value)
    except (TypeError, ValueError) as exc:
        allowed = ", ".join(item.value for item in TaskStatus)
        raise TaskTransitionError(f"Unknown task status; expected one of: {allowed}.") from exc


def _same_task_identity(existing: TaskEnvelope, requested: TaskEnvelope) -> bool:
    left = existing.to_dict()
    right = requested.to_dict()
    # Status is mutable lifecycle state; all other envelope fields identify
    # the accepted request and remain immutable within the task's history.
    left.pop("status", None)
    right.pop("status", None)
    return left == right


class TaskRuntime:
    """Single-task lifecycle coordinator with atomic SQLite/event updates.

    The caller owns SQLiteStore. No solver, parallel executor, UI, or OS control
    is started by this service.
    """

    def __init__(self, store: SQLiteStore) -> None:
        if not isinstance(store, SQLiteStore):
            raise TypeError("store must be a SQLiteStore instance.")
        self.store = store
        self.events = DurableEventBus(store)

    def submit_task(self, task: TaskEnvelope) -> TaskCommandResult:
        """Persist an accepted queued task, provenance, and task.received atomically.

        Replaying an identical TaskEnvelope is idempotent, including after the
        task has moved to another lifecycle status.
        """
        if not isinstance(task, TaskEnvelope):
            raise TypeError("submit_task() accepts TaskEnvelope instances.")
        if task.status is not TaskStatus.QUEUED:
            raise TaskTransitionError("A new task must start in the queued status.")

        with self.store.transaction():
            parent_provenance_id = None
            if task.parent_task_id is not None:
                parent = self.store.get_task(task.parent_task_id)
                if parent is None:
                    raise TaskNotFoundError(
                        f"Parent task {task.parent_task_id!r} does not exist."
                    )
                parent_provenance_id = _stable_id("task-input", parent.task_id)
                if self.store.get_provenance(parent_provenance_id) is None:
                    raise TaskRuntimeConflictError(
                        "Parent task has no input provenance record; cannot preserve lineage."
                    )

            provenance = _task_input_provenance(task, parent_provenance_id)
            event = _task_received_event(task, provenance.provenance_id)
            existing = self.store.get_task(task.task_id)
            if existing is not None:
                if not _same_task_identity(existing, task):
                    raise TaskRuntimeConflictError(
                        f"task_id {task.task_id!r} already belongs to different input data."
                    )
                stored_provenance = self.store.get_provenance(provenance.provenance_id)
                if stored_provenance is None:
                    raise TaskRuntimeConflictError(
                        "Existing task has no matching input provenance record."
                    )
                receipt = self.events.publish(event)
                return TaskCommandResult(
                    task_id=existing.task_id,
                    status=existing.status,
                    changed=False,
                    event_id=receipt.event_id,
                    event_sequence=receipt.sequence,
                    duplicate=True,
                    provenance_ids=(provenance.provenance_id,),
                )

            self.store.save_task(task)
            self.store.save_provenance(provenance)
            receipt = self.events.publish(event)

        return self._result(task, receipt, changed=True, provenance_ids=(provenance.provenance_id,))

    def transition_task(
        self,
        task_id: str,
        new_status: TaskStatus | str,
        *,
        reason: str | None = None,
    ) -> TaskCommandResult:
        """Apply one allowed status transition and append its event atomically."""
        target = _normalise_status(new_status)
        if not isinstance(task_id, str) or not task_id.strip():
            raise ValueError("task_id must be a non-empty string.")
        if reason is not None:
            if not isinstance(reason, str) or not reason.strip():
                raise ValueError("reason must be a non-empty string or None.")
            reason = reason.strip()

        with self.store.transaction():
            current = self.store.get_task(task_id)
            if current is None:
                raise TaskNotFoundError(f"Task {task_id!r} does not exist.")
            if current.status is target:
                return TaskCommandResult(
                    task_id=current.task_id,
                    status=current.status,
                    changed=False,
                    event_id=None,
                    event_sequence=None,
                    duplicate=True,
                )

            allowed = _ALLOWED_TRANSITIONS[current.status]
            if target not in allowed:
                choices = ", ".join(sorted(item.value for item in allowed)) or "none (terminal)"
                raise TaskTransitionError(
                    f"Transition {current.status.value} -> {target.value} is not allowed; "
                    f"allowed next statuses: {choices}."
                )

            updated = replace(current, status=target)
            self.store.save_task(updated, overwrite=True)
            event = EventRecord(
                component="task_runtime",
                event_type="task.status_changed",
                task_id=current.task_id,
                correlation_id=current.correlation_id,
                message=f"Task status: {current.status.value} -> {target.value}",
                payload={
                    "from_status": current.status.value,
                    "to_status": target.value,
                    "reason": reason,
                },
            )
            receipt = self.events.publish(event)

        return self._result(updated, receipt, changed=True)

    def retry_failed_task(
        self, parent_task_id: str, child_task: TaskEnvelope
    ) -> TaskCommandResult:
        """Retry a failed task by submitting a new child task; never reopen parent."""
        if not isinstance(child_task, TaskEnvelope):
            raise TypeError("child_task must be a TaskEnvelope.")
        if child_task.parent_task_id != parent_task_id:
            raise TaskRetryError("A retry task must set parent_task_id to the failed task.")
        if child_task.status is not TaskStatus.QUEUED:
            raise TaskRetryError("A retry child task must start in queued status.")

        with self.store.transaction():
            parent = self.store.get_task(parent_task_id)
            if parent is None:
                raise TaskNotFoundError(f"Parent task {parent_task_id!r} does not exist.")
            if parent.status is not TaskStatus.FAILED:
                raise TaskRetryError(
                    "Only a failed task can be retried through a new child task."
                )
            return self.submit_task(child_task)

    def save_task_graph(self, graph: TaskGraph) -> TaskCommandResult:
        """Persist a task DAG and its provenance/event in one transaction."""
        if not isinstance(graph, TaskGraph):
            raise TypeError("save_task_graph() accepts TaskGraph instances.")

        with self.store.transaction():
            task = self.store.get_task(graph.task_id)
            if task is None:
                raise TaskNotFoundError(f"Task {graph.task_id!r} does not exist.")

            existing_graph = self.store.get_task_graph(graph.graph_id)
            if existing_graph is not None and existing_graph != graph:
                raise TaskRuntimeConflictError(
                    f"graph_id {graph.graph_id!r} already belongs to different graph data."
                )

            input_provenance = _task_input_provenance(task)
            stored_input_provenance = self.store.get_provenance(input_provenance.provenance_id)
            if stored_input_provenance is None:
                raise TaskRuntimeConflictError(
                    "Task has no input provenance record; cannot attach a graph trace."
                )

            graph_provenance = _task_graph_provenance(
                task, graph, input_provenance.provenance_id
            )
            stored_graph_provenance = self.store.get_provenance(graph_provenance.provenance_id)

            if existing_graph is None:
                self.store.save_task_graph(graph)
            if stored_graph_provenance is None:
                self.store.save_provenance(graph_provenance)

            event = _task_graph_event(
                task,
                graph,
                graph_provenance.provenance_id,
                input_provenance.provenance_id,
            )
            receipt = self.events.publish(event)

        return self._result(
            task,
            receipt,
            changed=existing_graph is None,
            provenance_ids=(
                input_provenance.provenance_id,
                graph_provenance.provenance_id,
            ),
        )

    def link_workflow_event(self, task_id: str, source_event: EventRecord) -> bool:
        """Link a durable coordinator event into the task's unified event stream.

        Only bounded identifying/status fields are copied; executor outputs and
        arbitrary nested payloads remain in their original workflow event.
        Replaying the same source event is idempotent and conflicting replay fails closed.
        """
        if not isinstance(source_event, EventRecord):
            raise TypeError("source_event must be an EventRecord.")
        if not source_event.event_type.startswith("agent.workflow_"):
            raise ValueError("Only AgentCoordinator workflow events can be linked.")
        if not isinstance(task_id, str) or not task_id.strip():
            raise ValueError("task_id must be a non-empty string.")

        source_payload = source_event.payload
        payload = {
            "source_event_id": source_event.event_id,
            "source_event_type": source_event.event_type,
            "source_component": source_event.component,
            "workflow_id": source_event.correlation_id,
            "source_task_id": source_event.task_id,
        }
        for key in (
            "plan_sha256", "step_id", "agent_id", "agent_version", "candidate_id",
            "role", "status", "error", "reason", "execution_id", "target_step_id",
            "verdict", "verification_status", "output_sha256", "requested_by",
            "verifier_agent_id", "target_execution_id", "independent",
        ):
            value = source_payload.get(key)
            if isinstance(value, (str, bool, int)) and (not isinstance(value, str) or len(value) <= 1000):
                payload[key] = value

        event_id = _stable_id(
            "task-workflow-event", f"{task_id}:{source_event.event_id}",
        )
        with self.store.transaction():
            task = self.store.get_task(task_id)
            if task is None:
                raise TaskNotFoundError(f"Task {task_id!r} does not exist.")
            existing = next(
                (item for item in self.store.list_events(task_id=task_id)
                 if item.event_id == event_id),
                None,
            )
            if existing is not None:
                if existing.event_type != "task.workflow_event_linked" or dict(existing.payload) != payload:
                    raise TaskRuntimeConflictError(
                        "A workflow-event link replay conflicts with its durable source event."
                    )
                return False
            linked = EventRecord(
                component="task_runtime",
                event_type="task.workflow_event_linked",
                event_id=event_id,
                occurred_at=source_event.occurred_at,
                task_id=task.task_id,
                correlation_id=task.correlation_id,
                message=source_event.message,
                payload=payload,
                provenance_ids=source_event.provenance_ids,
            )
            self.events.publish(linked)
        return True

    def record_node_status(
        self,
        task_id: str,
        node_id: str,
        status: TaskNodeStatus | str,
        *,
        source_event_id: str,
        source_event_type: str,
        reason: str | None = None,
    ) -> bool:
        """Append an idempotent task-node status projection from a durable worker event.

        The planned TaskGraph remains immutable. Runtime node state is represented
        by task-scoped events, preserving the original plan and its provenance.
        Returns True only when a new status event was appended.
        """
        if not isinstance(status, TaskNodeStatus):
            try:
                status = TaskNodeStatus(status)
            except (TypeError, ValueError) as exc:
                raise TaskRuntimeError("Unknown task-node status.") from exc
        for value, name in (
            (source_event_id, "source_event_id"),
            (source_event_type, "source_event_type"),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string.")
        if reason is not None and (not isinstance(reason, str) or not reason.strip()):
            raise ValueError("reason must be a non-empty string or None.")

        event_id = _stable_id("task-node-status", f"{task_id}:{source_event_id}")
        with self.store.transaction():
            task = self.store.get_task(task_id)
            if task is None:
                raise TaskNotFoundError(f"Task {task_id!r} does not exist.")
            graphs = self.store.list_task_graphs(task_id)
            node = next(
                (item for graph in graphs for item in graph.nodes if item.node_id == node_id),
                None,
            )
            if node is None:
                raise TaskRuntimeConflictError(
                    f"Task node {node_id!r} does not belong to task {task_id!r}."
                )
            existing = next(
                (item for item in self.store.list_events(task_id=task_id)
                 if item.event_id == event_id),
                None,
            )
            payload = {
                "node_id": node_id,
                "planner_step_id": node.metadata.get("planner_step_id"),
                "status": status.value,
                "source_event_id": source_event_id,
                "source_event_type": source_event_type,
                "reason": reason,
            }
            if existing is not None:
                if existing.event_type != "task.node_status_changed" or dict(existing.payload) != payload:
                    raise TaskRuntimeConflictError(
                        "A task-node status replay conflicts with its durable source event."
                    )
                return False

            prior = [
                stored.event for stored in self.store.list_task_event_snapshots(task_id)
                if stored.event.event_type == "task.node_status_changed"
                and stored.event.payload.get("node_id") == node_id
            ]
            current = node.status
            if prior:
                try:
                    current = TaskNodeStatus(prior[-1].payload["status"])
                except (KeyError, ValueError) as exc:
                    raise TaskRuntimeConflictError(
                        "Stored task-node status history is malformed."
                    ) from exc
            if current is status:
                return False
            allowed = {
                TaskNodeStatus.QUEUED: {
                    TaskNodeStatus.RUNNING, TaskNodeStatus.FAILED,
                    TaskNodeStatus.CANCELLED, TaskNodeStatus.BLOCKED,
                },
                TaskNodeStatus.RUNNING: {
                    TaskNodeStatus.SUCCEEDED, TaskNodeStatus.FAILED,
                    TaskNodeStatus.CANCELLED, TaskNodeStatus.BLOCKED,
                    TaskNodeStatus.NEEDS_REVIEW,
                },
            }
            if status not in allowed.get(current, set()):
                raise TaskRuntimeConflictError(
                    f"Invalid task-node status transition: {current.value} -> {status.value}."
                )
            event = EventRecord(
                component="task_runtime",
                event_type="task.node_status_changed",
                event_id=event_id,
                occurred_at=datetime.now(timezone.utc),
                task_id=task_id,
                correlation_id=task.correlation_id,
                message=f"Task node {node_id} changed status to {status.value}.",
                payload=payload,
            )
            self.events.publish(event)
        return True

    def cancel_task(
        self, task_id: str, *, reason: str = "cooperative cancellation"
    ) -> TaskCommandResult:
        """Mark cancellation at a safe checkpoint; this does not interrupt code.

        An executing worker must stop cooperatively before invoking this method.
        The emergency STOP for Computer Control is an independent mechanism.
        """
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("reason must be a non-empty string.")
        return self.transition_task(task_id, TaskStatus.CANCELLED, reason=reason)

    def get_task(self, task_id: str) -> TaskEnvelope | None:
        return self.store.get_task(task_id)

    def get_trace(self, task_id: str) -> TaskTrace:
        task = self.store.get_task(task_id)
        if task is None:
            raise TaskNotFoundError(f"Task {task_id!r} does not exist.")
        stored_graphs = self.store.list_task_graphs(task_id)
        events = self.store.list_task_event_snapshots(task_id)
        # The persisted DAG is the immutable plan. Project the latest durable
        # node-status events onto copies returned to readers; never rewrite plan
        # provenance or the original graph record.
        node_states: dict[str, tuple[TaskNodeStatus, str | None]] = {}
        for stored in events:
            event = stored.event
            if event.event_type != "task.node_status_changed":
                continue
            node_id = event.payload.get("node_id")
            raw_status = event.payload.get("status")
            if not isinstance(node_id, str):
                raise TaskRuntimeConflictError("Stored task-node event has no valid node_id.")
            try:
                status = TaskNodeStatus(raw_status)
            except (TypeError, ValueError) as exc:
                raise TaskRuntimeConflictError("Stored task-node event has an invalid status.") from exc
            reason = event.payload.get("reason")
            if reason is not None and not isinstance(reason, str):
                raise TaskRuntimeConflictError("Stored task-node event has an invalid reason.")
            node_states[node_id] = (status, reason)
        graphs_list: list[TaskGraph] = []
        known_node_ids: set[str] = set()
        for graph in stored_graphs:
            projected_nodes = []
            for node in graph.nodes:
                known_node_ids.add(node.node_id)
                state = node_states.get(node.node_id)
                projected_nodes.append(
                    replace(node, status=state[0], reason=state[1]) if state is not None else node
                )
            graphs_list.append(replace(graph, nodes=tuple(projected_nodes)))
        unknown_node_ids = set(node_states) - known_node_ids
        if unknown_node_ids:
            raise TaskRuntimeConflictError(
                "Task-node status history references nodes absent from every stored graph."
            )
        graphs = tuple(graphs_list)
        provenance: dict[str, ProvenanceRecord] = {}
        for record in self.store.list_provenance(subject_type="task", subject_id=task_id):
            provenance[record.provenance_id] = record
        for graph in graphs:
            for record in self.store.list_provenance(
                subject_type="task_graph", subject_id=graph.graph_id
            ):
                provenance[record.provenance_id] = record
        # Hypothesis and branch records are event-sourced; load their provenance
        # directly from the durable events so trace inspection remains complete.
        for stored in events:
            for provenance_id in stored.event.provenance_ids:
                record = self.store.get_provenance(provenance_id)
                if record is None:
                    raise TaskRuntimeConflictError(
                        f"Task event references missing provenance record {provenance_id!r}."
                    )
                provenance[record.provenance_id] = record

        # Resolve provenance ancestors so a child task trace is self-contained
        # enough to inspect its input lineage without separately fetching IDs.
        pending_parent_ids = [
            parent_id
            for record in provenance.values()
            for parent_id in record.parent_ids
        ]
        while pending_parent_ids:
            parent_id = pending_parent_ids.pop()
            if parent_id in provenance:
                continue
            parent_record = self.store.get_provenance(parent_id)
            if parent_record is None:
                raise TaskRuntimeConflictError(
                    f"Provenance lineage references missing parent record {parent_id!r}."
                )
            provenance[parent_record.provenance_id] = parent_record
            pending_parent_ids.extend(parent_record.parent_ids)

        ordered_provenance = tuple(
            sorted(provenance.values(), key=lambda item: (item.created_at, item.provenance_id))
        )
        return TaskTrace(
            task=task,
            graphs=graphs,
            events=events,
            provenance=ordered_provenance,
        )

    def dispatch_events(self, *, limit: int | None = 1000):
        """Deliver durable event subscriptions at an explicit application checkpoint."""
        return self.events.dispatch_pending(limit=limit)

    @staticmethod
    def _result(
        task: TaskEnvelope,
        receipt: DurableEventPublishReceipt,
        *,
        changed: bool,
        provenance_ids: tuple[str, ...] = (),
    ) -> TaskCommandResult:
        return TaskCommandResult(
            task_id=task.task_id,
            status=task.status,
            changed=changed,
            event_id=receipt.event_id,
            event_sequence=receipt.sequence,
            duplicate=receipt.duplicate,
            provenance_ids=provenance_ids,
        )


__all__ = [
    "RUNTIME_VERSION",
    "TaskCommandResult",
    "TaskNotFoundError",
    "TaskRetryError",
    "TaskRuntime",
    "TaskRuntimeConflictError",
    "TaskRuntimeError",
    "TaskTrace",
    "TaskTransitionError",
]
