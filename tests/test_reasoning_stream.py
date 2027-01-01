from __future__ import annotations

import io
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from origin.core.models import (
    EventRecord, OperationRecord, OperationStatus, TaskGraph, TaskNode,
    TaskNodeStatus, VerificationRecord, VerificationStatus,
)
from origin.core.reasoning import ReasoningEngine, ReasoningExecutionError, StreamEvent
from origin.core.storage import SQLiteStore
from origin.tui.reasoning_stream import StreamRenderer, format_event, render_graph, render_trace


STAMP = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)


class BrokenStream:
    def write(self, value):
        raise BrokenPipeError()

    def flush(self):
        raise AssertionError("flush must not run after failed write")


class ReasoningStreamTests(unittest.TestCase):
    def test_events_keep_durable_sequence_order(self):
        output = io.StringIO()
        renderer = StreamRenderer(output, width=120)
        for sequence in (4, 5, 6):
            event = EventRecord(
                component="test", event_type="reasoning.operation_started",
                occurred_at=STAMP, payload={"node_id": f"n{sequence}"},
            )
            renderer.render(StreamEvent(sequence, event))
        lines = output.getvalue().splitlines()
        self.assertEqual([line.split("]", 1)[0] for line in lines],
                         ["[00004 12:00:00", "[00005 12:00:00", "[00006 12:00:00"])

    def test_non_terminal_fallback_emits_plain_text_without_ansi(self):
        output = io.StringIO()
        renderer = StreamRenderer(output, width=90)
        renderer.render(StreamEvent(1, EventRecord(
            component="test", event_type="task.received", occurred_at=STAMP,
            message="Задача принята",
        )))
        self.assertNotIn("\x1b", output.getvalue())
        self.assertIn("[ЗАДАЧА]", output.getvalue())

    def test_long_event_message_is_bounded(self):
        event = EventRecord(
            component="test", event_type="reasoning.operation_failed",
            occurred_at=STAMP, message="ошибка " * 100,
        )
        line = format_event(9, event, width=72)
        self.assertLessEqual(len(line), 72)
        self.assertTrue(line.endswith("…"))

    def test_broken_output_pipe_stops_rendering_without_aborting_reasoning(self):
        renderer = StreamRenderer(BrokenStream())
        renderer.render(StreamEvent(1, EventRecord(
            component="test", event_type="task.received", occurred_at=STAMP,
        )))
        self.assertTrue(renderer.closed)
        renderer.render(StreamEvent(2, EventRecord(
            component="test", event_type="task.status_changed", occurred_at=STAMP,
        )))

    def test_dag_branches_show_dependency_and_verification_state(self):
        graph = TaskGraph(task_id="task-stream", graph_id="graph-stream", nodes=(
            TaskNode(node_id="root", node_type="input", title="Вход"),
            TaskNode(node_id="left", node_type="math", title="Левая ветвь",
                     dependencies=("root",), metadata={"capability_id": "math.evaluate", "capability_version": "0.1.0"}),
            TaskNode(node_id="right", node_type="logic", title="Правая ветвь",
                     dependencies=("root",), metadata={"capability_id": "logic.propositional", "capability_version": "0.1.0"}),
            TaskNode(node_id="blocked", node_type="math", title="Заблокированная ветвь",
                     dependencies=("left", "right"), metadata={"capability_id": "math.evaluate"}),
        ))
        passed = VerificationRecord(
            subject_type="reasoning_operation", subject_id="op-left",
            verifier="independent", method="reference", verification_id="verify-left",
            status=VerificationStatus.PASSED, task_id="task-stream", independent=True,
            checked_at=STAMP,
        )
        not_run = VerificationRecord(
            subject_type="reasoning_operation", subject_id="op-blocked",
            verifier="independent", method="dependency_gate", verification_id="verify-blocked",
            status=VerificationStatus.NOT_RUN, task_id="task-stream", independent=True,
            checked_at=STAMP,
        )
        operations = (
            OperationRecord(
                task_id="task-stream", node_id="left", engine_id="math.evaluate",
                engine_version="0.1.0", algorithm="exact", operation_id="op-left",
                status=OperationStatus.SUCCEEDED, created_at=STAMP, started_at=STAMP,
                finished_at=STAMP, input_hashes=("a" * 64,), result_hash="b" * 64,
                verification_ids=("verify-left",),
            ),
            OperationRecord(
                task_id="task-stream", node_id="blocked", engine_id="math.evaluate",
                engine_version="0.1.0", algorithm="dependency_gate", operation_id="op-blocked",
                status=OperationStatus.BLOCKED, created_at=STAMP, finished_at=STAMP,
                input_hashes=("c" * 64,), verification_ids=("verify-blocked",),
            ),
        )
        lines = render_graph(graph, operations, (passed, not_run), width=160)
        rendered = "\n".join(lines)
        self.assertIn("зависит: root", rendered)
        self.assertIn("ПРОВЕРЕНО", rendered)
        self.assertIn("БЛОКИРОВКА", rendered)
        self.assertIn("НЕ ЗАПУЩЕНА", rendered)
        self.assertIn("зависит: left, right", rendered)

    def test_live_success_event_carries_capability_and_verification_evidence(self):
        request = {"operations": [{
            "node_id": "sum", "capability": "math.evaluate",
            "arguments": {"expression": "2+2"},
        }]}
        with SQLiteStore(":memory:") as store:
            result = ReasoningEngine(store).execute(request)
            snapshots = store.list_task_event_snapshots(result.task_id)
            event = next(item.event for item in snapshots
                         if item.event.event_type == "math.expression_evaluated")
        self.assertEqual(event.payload["capability_version"], "0.1.0")
        self.assertEqual(event.payload["operation_status"], "succeeded")
        self.assertEqual(event.payload["verification_status"], "passed")
        self.assertTrue(event.payload["verifier"])

    def test_failure_and_blocked_events_have_explicit_audit_states(self):
        request = {"operations": [
            {"node_id": "bad", "capability": "math.evaluate",
             "arguments": {"expression": "1/0"}},
            {"node_id": "dependent", "capability": "math.evaluate",
             "depends_on": ["bad"], "arguments": {"expression": "2+2"}},
        ]}
        with SQLiteStore(":memory:") as store:
            with self.assertRaises(ReasoningExecutionError):
                ReasoningEngine(store).execute(request)
            task_row = store._connection.execute("SELECT task_id FROM tasks").fetchone()
            snapshots = store.list_task_event_snapshots(task_row["task_id"])
            failed = next(item.event for item in snapshots
                          if item.event.event_type == "reasoning.operation_failed")
            blocked = next(item.event for item in snapshots
                           if item.event.event_type == "reasoning.operation_blocked")
        self.assertEqual(failed.payload["operation_status"], "failed")
        self.assertEqual(failed.payload["verification_status"], "not_run")
        self.assertEqual(failed.payload["capability_version"], "0.1.0")
        self.assertEqual(blocked.payload["operation_status"], "blocked")
        self.assertEqual(blocked.payload["verification_status"], "not_run")

    def test_terminal_control_characters_are_removed(self):
        event = EventRecord(
            component="test", event_type="task.received", occurred_at=STAMP,
            message="строка\\n\\x1b[2J продолжение",
        )
        line = format_event(1, event)
        self.assertNotIn("\\x1b", line)
        self.assertNotIn("\\n", line)

    def test_missing_operation_and_verification_are_not_guessed(self):
        graph = TaskGraph(task_id="task-missing", graph_id="graph-missing", nodes=(
            TaskNode(node_id="pending", node_type="math", title="Ожидает"),
        ))
        rendered = "\\n".join(render_graph(graph))
        self.assertIn("[ОЧЕРЕДЬ]", rendered)
        self.assertIn("проверка: НЕТ ЗАПИСИ", rendered)
\n    def test_trace_provenance_is_opt_in(self):
        task = SimpleNamespace(task_id="task-x", status=SimpleNamespace(value="succeeded"), task_type="reasoning.v0")
        trace = SimpleNamespace(task=task, events=(), graphs=())
        provenance = SimpleNamespace(
            provenance_id="prov-123", source="typed input", method="math.evaluate",
            parent_ids=(),
        )
        operation = SimpleNamespace(
            node_id="n1", provenance_ids=("prov-123",), input_hashes=(),
            result_hash=None, verification_ids=(), status=SimpleNamespace(value="succeeded"),
        )
        default = render_trace(trace, (operation,), (), (provenance,))
        detailed = render_trace(trace, (operation,), (), (provenance,), include_provenance=True)
        self.assertNotIn("PROVENANCE", default)
        self.assertIn("PROVENANCE", detailed)
        self.assertIn("typed input", detailed)


if __name__ == "__main__":
    unittest.main()
