import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from origin.core import (
    EventRecord,
    ProvenanceRecord,
    ProvenanceType,
    SQLiteStore,
    TaskEnvelope,
    TaskGraph,
    TaskNode,
    TaskNotFoundError,
    TaskRetryError,
    TaskRuntime,
    TaskRuntimeConflictError,
    TaskStatus,
    TaskTransitionError,
)


def task(task_id="task-1", *, source="Решить 2 + 2", parent_task_id=None, status=TaskStatus.QUEUED):
    return TaskEnvelope(
        source_text=source,
        task_id=task_id,
        correlation_id=f"corr-{task_id}",
        task_type="math",
        goal="Проверить базовый runtime",
        parent_task_id=parent_task_id,
        status=status,
    )


def graph(task_id="task-1", graph_id="graph-1"):
    first = TaskNode(
        node_id=f"{graph_id}-input",
        node_type="input",
        title="Входные данные",
    )
    second = TaskNode(
        node_id=f"{graph_id}-operation",
        node_type="operation",
        title="Вычисление",
        dependencies=(first.node_id,),
        parent_node_id=first.node_id,
    )
    return TaskGraph(task_id=task_id, graph_id=graph_id, nodes=(first, second))


class TaskRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "origin.sqlite3"
        self.store = SQLiteStore(self.path)
        self.runtime = TaskRuntime(self.store)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_submit_persists_task_provenance_and_event_in_order(self):
        request = task()
        result = self.runtime.submit_task(request)

        self.assertEqual(result.task_id, request.task_id)
        self.assertEqual(result.status, TaskStatus.QUEUED)
        self.assertTrue(result.changed)
        self.assertFalse(result.duplicate)
        self.assertEqual(result.event_sequence, 1)
        self.assertEqual(self.store.get_task(request.task_id), request)

        trace = self.runtime.get_trace(request.task_id)
        self.assertEqual(len(trace.events), 1)
        self.assertEqual(trace.events[0].sequence, 1)
        event = trace.events[0].event
        self.assertEqual(event.event_type, "task.received")
        self.assertEqual(event.task_id, request.task_id)
        self.assertEqual(event.correlation_id, request.correlation_id)
        self.assertEqual(event.provenance_ids, result.provenance_ids)
        self.assertEqual(len(trace.provenance), 1)
        self.assertEqual(trace.provenance[0].origin_type, ProvenanceType.USER_INPUT)
        self.assertEqual(trace.provenance[0].details["input_sha256"], request.input_sha256)

    def test_identical_submit_is_idempotent_even_after_status_changes(self):
        request = task()
        first = self.runtime.submit_task(request)
        self.runtime.transition_task(request.task_id, TaskStatus.RUNNING)
        duplicate = self.runtime.submit_task(request)

        self.assertTrue(first.changed)
        self.assertFalse(duplicate.changed)
        self.assertTrue(duplicate.duplicate)
        self.assertEqual(duplicate.status, TaskStatus.RUNNING)
        trace = self.runtime.get_trace(request.task_id)
        self.assertEqual(
            [item.event.event_type for item in trace.events],
            ["task.received", "task.status_changed"],
        )

    def test_same_task_id_with_different_input_is_a_conflict(self):
        original = task()
        self.runtime.submit_task(original)
        with self.assertRaises(TaskRuntimeConflictError):
            self.runtime.submit_task(task(source="Решить 7 * 8"))
        self.assertEqual(self.store.get_task(original.task_id), original)
        self.assertEqual(len(self.runtime.get_trace(original.task_id).events), 1)

    def test_new_tasks_must_start_queued(self):
        with self.assertRaises(TaskTransitionError):
            self.runtime.submit_task(task(status=TaskStatus.RUNNING))

    def test_allowed_status_transitions_are_persisted_with_correlated_events(self):
        request = task()
        self.runtime.submit_task(request)
        running = self.runtime.transition_task(request.task_id, TaskStatus.RUNNING)
        succeeded = self.runtime.transition_task(request.task_id, TaskStatus.SUCCEEDED)

        self.assertEqual(running.status, TaskStatus.RUNNING)
        self.assertEqual(succeeded.status, TaskStatus.SUCCEEDED)
        self.assertEqual(running.event_sequence, 2)
        self.assertEqual(succeeded.event_sequence, 3)
        trace = self.runtime.get_trace(request.task_id)
        self.assertEqual(trace.task.status, TaskStatus.SUCCEEDED)
        self.assertEqual([item.sequence for item in trace.events], [1, 2, 3])
        for item in trace.events:
            self.assertEqual(item.event.task_id, request.task_id)
            self.assertEqual(item.event.correlation_id, request.correlation_id)

    def test_repeating_current_status_is_an_idempotent_noop(self):
        request = task()
        self.runtime.submit_task(request)
        self.runtime.transition_task(request.task_id, TaskStatus.RUNNING)
        before = len(self.store.list_task_event_snapshots(request.task_id))
        result = self.runtime.transition_task(request.task_id, TaskStatus.RUNNING)
        after = len(self.store.list_task_event_snapshots(request.task_id))
        self.assertFalse(result.changed)
        self.assertTrue(result.duplicate)
        self.assertIsNone(result.event_id)
        self.assertEqual(before, after)

    def test_invalid_transition_does_not_change_task_or_append_event(self):
        request = task()
        self.runtime.submit_task(request)
        with self.assertRaises(TaskTransitionError):
            self.runtime.transition_task(request.task_id, TaskStatus.SUCCEEDED)
        self.assertEqual(self.store.get_task(request.task_id).status, TaskStatus.QUEUED)
        self.assertEqual(len(self.store.list_task_event_snapshots(request.task_id)), 1)

    def test_failed_transition_is_terminal_and_not_reopened(self):
        request = task()
        self.runtime.submit_task(request)
        self.runtime.transition_task(request.task_id, TaskStatus.RUNNING)
        self.runtime.transition_task(request.task_id, TaskStatus.FAILED)
        with self.assertRaises(TaskTransitionError):
            self.runtime.transition_task(request.task_id, TaskStatus.QUEUED)
        self.assertEqual(self.store.get_task(request.task_id).status, TaskStatus.FAILED)

    def test_status_write_rolls_back_when_durable_event_publish_fails(self):
        request = task()
        self.runtime.submit_task(request)
        with patch.object(self.runtime.events, "publish", side_effect=OSError("database unavailable")):
            with self.assertRaisesRegex(OSError, "database unavailable"):
                self.runtime.transition_task(request.task_id, TaskStatus.RUNNING)
        self.assertEqual(self.store.get_task(request.task_id).status, TaskStatus.QUEUED)
        self.assertEqual(len(self.store.list_task_event_snapshots(request.task_id)), 1)

    def test_task_submission_rolls_back_task_and_provenance_when_publish_fails(self):
        request = task()
        with patch.object(self.runtime.events, "publish", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                self.runtime.submit_task(request)
        self.assertIsNone(self.store.get_task(request.task_id))
        self.assertEqual(
            self.store.list_provenance(subject_type="task", subject_id=request.task_id),
            (),
        )
        self.assertEqual(self.store.list_events(task_id=request.task_id), ())

    def test_graph_is_saved_with_event_and_derived_provenance(self):
        request = task()
        self.runtime.submit_task(request)
        task_graph = graph()
        result = self.runtime.save_task_graph(task_graph)

        self.assertEqual(result.status, TaskStatus.QUEUED)
        self.assertTrue(result.changed)
        self.assertEqual(result.event_sequence, 2)
        trace = self.runtime.get_trace(request.task_id)
        self.assertEqual(trace.graphs, (task_graph,))
        graph_event = trace.events[-1].event
        self.assertEqual(graph_event.event_type, "task.graph_created")
        self.assertEqual(graph_event.task_id, request.task_id)
        self.assertEqual(graph_event.correlation_id, request.correlation_id)
        self.assertEqual(len(graph_event.provenance_ids), 2)
        graph_provenance = next(
            item for item in trace.provenance if item.subject_type == "task_graph"
        )
        self.assertEqual(graph_provenance.origin_type, ProvenanceType.DERIVED_VALUE)
        self.assertEqual(graph_provenance.parent_ids, (trace.provenance[0].provenance_id,))

    def test_node_status_events_project_onto_trace_without_mutating_saved_plan(self):
        request = task()
        self.runtime.submit_task(request)
        planned = TaskGraph(
            task_id=request.task_id,
            graph_id="graph-node-state",
            nodes=(TaskNode(
                node_id="graph-node-state-compute",
                node_type="operation",
                title="Вычисление",
                metadata={"planner_step_id": "compute"},
            ),),
        )
        self.runtime.save_task_graph(planned)

        self.assertTrue(self.runtime.record_node_status(
            request.task_id, "graph-node-state-compute", "running",
            source_event_id="coordinator-start-1",
            source_event_type="agent.workflow_step_started",
        ))
        self.assertTrue(self.runtime.record_node_status(
            request.task_id, "graph-node-state-compute", "succeeded",
            source_event_id="coordinator-complete-1",
            source_event_type="agent.workflow_step_completed",
        ))
        self.assertFalse(self.runtime.record_node_status(
            request.task_id, "graph-node-state-compute", "succeeded",
            source_event_id="coordinator-complete-1",
            source_event_type="agent.workflow_step_completed",
        ))

        trace = self.runtime.get_trace(request.task_id)
        self.assertEqual(trace.graphs[0].nodes[0].status.value, "succeeded")
        self.assertEqual(planned.nodes[0].status.value, "queued")
        self.assertEqual(
            self.store.list_task_graphs(request.task_id)[0].nodes[0].status.value,
            "queued",
        )
        self.assertEqual(
            [item.sequence for item in trace.events],
            sorted(item.sequence for item in trace.events),
        )

    def test_node_status_projection_survives_sqlite_reopen(self):
        request = task()
        self.runtime.submit_task(request)
        planned = TaskGraph(
            task_id=request.task_id,
            graph_id="graph-reopen-state",
            nodes=(TaskNode(
                node_id="graph-reopen-state-compute",
                node_type="operation",
                title="Вычисление",
                metadata={"planner_step_id": "compute"},
            ),),
        )
        self.runtime.save_task_graph(planned)
        self.runtime.record_node_status(
            request.task_id, "graph-reopen-state-compute", "running",
            source_event_id="worker-start",
            source_event_type="agent.workflow_step_started",
        )
        self.runtime.record_node_status(
            request.task_id, "graph-reopen-state-compute", "succeeded",
            source_event_id="worker-complete",
            source_event_type="agent.workflow_step_completed",
        )

        self.store.close()
        self.store = SQLiteStore(self.path)
        self.runtime = TaskRuntime(self.store)

        trace = self.runtime.get_trace(request.task_id)
        self.assertEqual(trace.graphs[0].nodes[0].status.value, "succeeded")
        self.assertEqual(
            [item.event.event_type for item in trace.events],
            [
                "task.received",
                "task.graph_created",
                "task.node_status_changed",
                "task.node_status_changed",
            ],
        )
        self.assertEqual(
            [item.sequence for item in trace.events],
            sorted(item.sequence for item in trace.events),
        )
        self.assertEqual(
            self.store.list_task_graphs(request.task_id)[0].nodes[0].status.value,
            "queued",
        )

    def test_workflow_event_links_are_idempotent_and_task_scoped(self):
        from origin.core.models import EventRecord

        request = task()
        self.runtime.submit_task(request)
        source = EventRecord(
            component="agent_coordinator",
            event_type="agent.workflow_verification_completed",
            correlation_id="workflow-1",
            message="Независимая проверка пройдена.",
            payload={
                "workflow_id": "workflow-1",
                "target_step_id": "compute",
                "verdict": "passed",
                "verification_status": "passed",
                "output": {"must_not_be_copied": "large or sensitive"},
            },
        )

        self.assertTrue(self.runtime.link_workflow_event(request.task_id, source))
        self.assertFalse(self.runtime.link_workflow_event(request.task_id, source))
        linked = [
            item.event for item in self.runtime.get_trace(request.task_id).events
            if item.event.event_type == "task.workflow_event_linked"
        ]
        self.assertEqual(len(linked), 1)
        self.assertEqual(linked[0].payload["source_event_id"], source.event_id)
        self.assertEqual(linked[0].payload["source_event_type"], source.event_type)
        self.assertIsNone(linked[0].payload["source_task_id"])
        self.assertEqual(linked[0].payload["verdict"], "passed")
        self.assertNotIn("output", linked[0].payload)

        conflicting = EventRecord(
            component="agent_coordinator",
            event_type=source.event_type,
            event_id=source.event_id,
            correlation_id=source.correlation_id,
            payload={"verdict": "failed"},
        )
        with self.assertRaises(TaskRuntimeConflictError):
            self.runtime.link_workflow_event(request.task_id, conflicting)

    def test_repeating_same_graph_does_not_duplicate_event_or_graph(self):
        request = task()
        self.runtime.submit_task(request)
        task_graph = graph()
        first = self.runtime.save_task_graph(task_graph)
        second = self.runtime.save_task_graph(task_graph)
        self.assertTrue(first.changed)
        self.assertFalse(second.changed)
        self.assertTrue(second.duplicate)
        trace = self.runtime.get_trace(request.task_id)
        self.assertEqual(trace.graphs, (task_graph,))
        self.assertEqual([item.event.event_type for item in trace.events], [
            "task.received", "task.graph_created"
        ])

    def test_reusing_graph_id_for_different_graph_is_a_conflict(self):
        request = task()
        self.runtime.submit_task(request)
        original = graph()
        self.runtime.save_task_graph(original)
        changed = TaskGraph(
            task_id=request.task_id,
            graph_id=original.graph_id,
            nodes=(TaskNode(node_id="different-node", node_type="input", title="Other"),),
        )
        with self.assertRaises(TaskRuntimeConflictError):
            self.runtime.save_task_graph(changed)
        self.assertEqual(self.runtime.get_trace(request.task_id).graphs, (original,))

    def test_graph_requires_existing_task_and_rolls_back_on_event_failure(self):
        missing_graph = graph(task_id="missing")
        with self.assertRaises(TaskNotFoundError):
            self.runtime.save_task_graph(missing_graph)

        request = task()
        self.runtime.submit_task(request)
        task_graph = graph()
        with patch.object(self.runtime.events, "publish", side_effect=OSError("event store fault")):
            with self.assertRaisesRegex(OSError, "event store fault"):
                self.runtime.save_task_graph(task_graph)
        self.assertEqual(self.store.list_task_graphs(request.task_id), ())
        self.assertEqual(
            self.store.list_provenance(subject_type="task_graph", subject_id=task_graph.graph_id),
            (),
        )
        self.assertEqual(len(self.runtime.get_trace(request.task_id).events), 1)

    def test_trace_fails_closed_when_event_provenance_is_missing(self):
        request = task()
        self.runtime.submit_task(request)
        provenance_id = self.store.list_events(task_id=request.task_id)[0].provenance_ids[0]
        with self.store.transaction():
            self.store._connection.execute(
                "DELETE FROM provenance WHERE provenance_id = ?", (provenance_id,)
            )

        with self.assertRaisesRegex(
            TaskRuntimeConflictError, "event references missing provenance"
        ):
            self.runtime.get_trace(request.task_id)

    def test_trace_fails_closed_when_provenance_parent_is_missing(self):
        request = task()
        self.runtime.submit_task(request)
        parent = ProvenanceRecord(
            subject_type="reasoning_operation",
            subject_id="operation-parent",
            origin_type=ProvenanceType.USER_INPUT,
            source="test",
            provenance_id="provenance-parent",
        )
        record = ProvenanceRecord(
            subject_type="reasoning_branch",
            subject_id="branch-missing-parent",
            origin_type=ProvenanceType.DERIVED_VALUE,
            source="test",
            provenance_id="provenance-child",
            parent_ids=(parent.provenance_id,),
            method="test.missing_parent",
        )
        self.store.save_provenance(parent)
        self.store.save_provenance(record)
        self.runtime.events.publish(EventRecord(
            component="test",
            event_type="reasoning.branch_created",
            task_id=request.task_id,
            correlation_id=request.correlation_id,
            provenance_ids=(record.provenance_id,),
        ))
        # Simulate on-disk corruption: normal writes are protected by FK
        # constraints, so disable enforcement only around the corrupting DELETE.
        self.store._connection.execute("PRAGMA foreign_keys = OFF")
        try:
            with self.store.transaction():
                self.store._connection.execute(
                    "DELETE FROM provenance WHERE provenance_id = ?",
                    (parent.provenance_id,),
                )
        finally:
            self.store._connection.execute("PRAGMA foreign_keys = ON")

        with self.assertRaisesRegex(
            TaskRuntimeConflictError, "lineage references missing parent"
        ):
            self.runtime.get_trace(request.task_id)

    def test_retry_failed_task_creates_child_and_preserves_parent(self):
        parent = task("parent")
        self.runtime.submit_task(parent)
        self.runtime.transition_task(parent.task_id, TaskStatus.RUNNING)
        self.runtime.transition_task(parent.task_id, TaskStatus.FAILED)

        child = task("retry-1", source=parent.source_text, parent_task_id=parent.task_id)
        result = self.runtime.retry_failed_task(parent.task_id, child)

        self.assertEqual(result.task_id, child.task_id)
        self.assertEqual(result.status, TaskStatus.QUEUED)
        self.assertEqual(self.store.get_task(parent.task_id).status, TaskStatus.FAILED)
        self.assertEqual(self.store.get_task(child.task_id).parent_task_id, parent.task_id)
        child_trace = self.runtime.get_trace(child.task_id)
        child_event = child_trace.events[0].event
        self.assertEqual(child_event.event_type, "task.received")
        self.assertEqual(child_event.payload["parent_task_id"], parent.task_id)
        parent_provenance_id = self.runtime.get_trace(parent.task_id).provenance[0].provenance_id
        child_provenance = next(
            record for record in child_trace.provenance
            if record.subject_type == "task" and record.subject_id == child.task_id
        )
        self.assertEqual(child_provenance.parent_ids, (parent_provenance_id,))
        self.assertTrue(
            any(record.provenance_id == parent_provenance_id for record in child_trace.provenance)
        )

    def test_retry_requires_failed_parent_and_correct_child_link(self):
        parent = task("parent")
        self.runtime.submit_task(parent)
        child = task("child")
        with self.assertRaises(TaskRetryError):
            self.runtime.retry_failed_task(parent.task_id, child)
        with self.assertRaises(TaskRetryError):
            self.runtime.retry_failed_task(
                parent.task_id,
                task("child-linked", parent_task_id=parent.task_id, status=TaskStatus.RUNNING),
            )
        self.runtime.transition_task(parent.task_id, TaskStatus.RUNNING)
        with self.assertRaises(TaskRetryError):
            self.runtime.retry_failed_task(
                parent.task_id, task("child-linked", parent_task_id=parent.task_id)
            )

    def test_cancel_is_a_cooperative_status_transition(self):
        request = task()
        self.runtime.submit_task(request)
        self.runtime.transition_task(request.task_id, TaskStatus.RUNNING)
        result = self.runtime.cancel_task(request.task_id, reason="safe checkpoint reached")
        self.assertEqual(result.status, TaskStatus.CANCELLED)
        event = self.runtime.get_trace(request.task_id).events[-1].event
        self.assertEqual(event.event_type, "task.status_changed")
        self.assertEqual(event.payload["to_status"], TaskStatus.CANCELLED.value)
        self.assertEqual(event.payload["reason"], "safe checkpoint reached")
        with self.assertRaises(TaskTransitionError):
            self.runtime.transition_task(request.task_id, TaskStatus.RUNNING)

    def test_blocked_can_resume_but_clarification_requires_a_follow_up_task(self):
        request = task()
        self.runtime.submit_task(request)
        self.runtime.transition_task(request.task_id, TaskStatus.BLOCKED)
        self.runtime.transition_task(request.task_id, TaskStatus.QUEUED)
        self.runtime.transition_task(request.task_id, TaskStatus.RUNNING)
        self.runtime.transition_task(request.task_id, TaskStatus.NEEDS_CLARIFICATION)
        with self.assertRaises(TaskTransitionError):
            self.runtime.transition_task(request.task_id, TaskStatus.QUEUED)
        follow_up = task("clarification-child", parent_task_id=request.task_id)
        self.runtime.submit_task(follow_up)
        self.assertEqual(self.store.get_task(request.task_id).status, TaskStatus.NEEDS_CLARIFICATION)
        self.assertEqual(self.store.get_task(follow_up.task_id).parent_task_id, request.task_id)

    def test_trace_and_event_sequences_survive_database_reopen(self):
        request = task()
        self.runtime.submit_task(request)
        self.runtime.save_task_graph(graph())
        self.runtime.transition_task(request.task_id, TaskStatus.RUNNING)
        expected = self.runtime.get_trace(request.task_id)
        self.store.close()

        self.store = SQLiteStore(self.path)
        self.runtime = TaskRuntime(self.store)
        recovered = self.runtime.get_trace(request.task_id)

        self.assertEqual(recovered.task.status, TaskStatus.RUNNING)
        self.assertEqual(recovered.graphs, expected.graphs)
        self.assertEqual(recovered.events, expected.events)
        self.assertEqual(recovered.provenance, expected.provenance)
        self.assertEqual([item.sequence for item in recovered.events], [1, 2, 3])

    def test_unknown_task_is_reported(self):
        with self.assertRaises(TaskNotFoundError):
            self.runtime.transition_task("missing-task", TaskStatus.RUNNING)
        with self.assertRaises(TaskNotFoundError):
            self.runtime.get_trace("missing-task")


if __name__ == "__main__":
    unittest.main()
