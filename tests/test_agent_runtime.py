from __future__ import annotations

import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
import unittest
from pathlib import Path
from unittest.mock import patch

from origin.agents.factory import AgentFactory, CandidateStatus
from origin.agents.runtime import (
    AgentExecutionError,
    AgentExecutionStatus,
    AgentRuntime,
)
from origin.core.models import TaskStatus, VerificationStatus
from origin.core.storage import SQLiteStore
from origin.tui.reasoning_stream import format_event


def agent_spec(version="0.1.0", *, output_type="integer"):
    return {
        "format_version": "1.0.0",
        "agent_id": "arithmetic-helper",
        "name": "Агент точной арифметики",
        "version": version,
        "description": "Тестовый агент с точным арифметическим механизмом.",
        "purpose": "Вычислять выражение и возвращать числитель и знаменатель.",
        "autonomy_level": "A0",
        "memory_policy": {"mode": "none", "max_bytes": 0, "retention_seconds": 0},
        "capabilities": [{
            "capability_id": "math.evaluate", "version": "0.1.0",
            "scope": ["typed_json_request"],
        }],
        "skill_refs": [],
        "input_contract": {
            "type": "object", "required": ["expression"],
            "properties": {"expression": {"type": "string", "maxLength": 4096}},
        },
        "output_contract": {
            "type": "object", "required": ["numerator", "denominator"],
            "properties": {
                "numerator": {"type": output_type},
                "denominator": {"type": "integer", "minimum": 1},
            },
        },
        "budgets": {
            "max_operations": 4, "max_input_bytes": 8192, "max_output_bytes": 8192,
        },
    }


def operations(expression=None):
    arguments = {"expression": {"$input": "expression"}}
    if expression is not None:
        arguments = {"expression": expression}
    return [{
        "node_id": "sum",
        "capability": "math.evaluate",
        "arguments": arguments,
    }]


def bindings(denominator_path=None):
    return {
        "numerator": {"$ref": "sum", "path": ["numerator"]},
        "denominator": {"$ref": "sum", "path": denominator_path or ["denominator"]},
    }


def fake_regression():
    suites = [
        {"suite_id": name, "passed": 1, "total": 1, "deterministic": 1, "success": True}
        for name in ("exact_math", "linear_equations", "logic", "horn_deduction", "graph_path", "reasoning_integration")
    ]
    return {"suite_count": 6, "passed_suites": 6, "success": True, "suites": suites}


class AgentRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = SQLiteStore(self.root / "origin.sqlite3")
        self.factory = AgentFactory(self.root, self.store)
        self.candidate = self.factory.create_candidate(agent_spec())
        with patch("origin.agents.factory.run_regression_suite", return_value=fake_regression()):
            tested = self.factory.validate_candidate(self.candidate.candidate_id)
        self.assertEqual(tested.status, CandidateStatus.TESTED)
        self.factory.approve_candidate(
            self.candidate.candidate_id, approved_by="reviewer", note="Runtime test approval.",
        )
        self.factory.activate_candidate(self.candidate.candidate_id, activated_by="operator")
        self.runtime = AgentRuntime(self.root, self.store, factory=self.factory)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_active_agent_executes_through_reasoning_engine_and_persists_contract_evidence(self):
        streamed = []
        result = self.runtime.execute(
            "arithmetic-helper",
            {"expression": "2+2"},
            operations(),
            bindings(),
            on_event=streamed.append,
        )
        self.assertEqual(result.status, AgentExecutionStatus.SUCCEEDED)
        self.assertEqual(result.verification_status, VerificationStatus.PASSED)
        self.assertEqual(result.output, {"numerator": 4, "denominator": 1})
        self.assertIsNotNone(result.task_id)
        self.assertGreaterEqual(len(streamed), 3)
        sequences = [item.sequence for item in streamed]
        self.assertEqual(sequences, sorted(sequences))
        self.assertEqual(streamed[0].event.event_type, "agent.execution_started")
        self.assertEqual(streamed[-1].event.event_type, "agent.execution_completed")
        self.assertEqual(streamed[0].event.payload["status"], "running")
        self.assertEqual(streamed[-1].event.payload["status"], "succeeded")
        self.assertEqual(streamed[-1].event.payload["output_sha256"], self.store.get_event(result.event_id).payload["output_sha256"])
        rendered_start = format_event(streamed[0].sequence, streamed[0].event)
        rendered_end = format_event(streamed[-1].sequence, streamed[-1].event)
        self.assertIn("[АГЕНТ]", rendered_start)
        self.assertIn("агент=arithmetic-helper@0.1.0", rendered_start)
        self.assertIn("[АГЕНТ ГОТОВ]", rendered_end)
        self.assertIn("статус=УСПЕХ", rendered_end)
        task = self.store.get_task(result.task_id)
        self.assertEqual(task.status, TaskStatus.SUCCEEDED)

        verification = self.store.get_verification(result.verification_id)
        self.assertEqual(verification.status, VerificationStatus.PASSED)
        self.assertFalse(verification.independent)
        self.assertEqual(verification.subject_type, "agent_execution")
        provenance = self.store.list_provenance(
            subject_type="agent_execution", subject_id=result.execution_id,
        )
        self.assertEqual(len(provenance), 1)
        self.assertTrue(provenance[0].parent_ids)
        event = self.store.get_event(result.event_id)
        self.assertEqual(event.event_type, "agent.execution_completed")
        self.assertEqual(event.task_id, result.task_id)
        self.assertEqual(event.payload["output_sha256"], provenance[0].details["output_sha256"])
        self.assertEqual(set(event.payload["node_id_map"]), {"sum"})
        mapped_node = event.payload["node_id_map"]["sum"]
        graph = self.store.list_task_graphs(result.task_id)[0]
        self.assertEqual(graph.nodes[0].node_id, mapped_node)
        self.assertNotEqual(mapped_node, "sum")

    def test_runtime_rechecks_operation_budget_before_reasoning_engine_dispatch(self):
        prepared_operations = [
            {
                "node_id": f"over-budget-{index}",
                "capability": "math.evaluate",
                "arguments": {"expression": "1+1"},
            }
            for index in range(5)
        ]
        prepared_request = {
            "request_id": "over-budget-request",
            "title": "Over budget",
            "operations": prepared_operations,
        }
        with patch.object(self.factory, "prepare_execution_request", return_value=prepared_request):
            with patch.object(self.runtime.engine, "execute") as engine_execute:
                with self.assertRaisesRegex(AgentExecutionError, "runtime max_operations"):
                    self.runtime.execute(
                        "arithmetic-helper", {"expression": "1+1"}, operations(), bindings(),
                    )
        engine_execute.assert_not_called()
        self.assertEqual(self.store.list_events(event_type="agent.execution_started"), ())
        self.assertEqual(self.store.list_events(event_type="task.received"), ())

    def test_identical_agent_execution_is_idempotent_and_returns_durable_snapshot(self):
        first = self.runtime.execute(
            "arithmetic-helper", {"expression": "6*7"}, operations(), bindings(),
        )
        before_events = self.store.list_events(correlation_id=first.execution_id)
        before_verifications = self.store.list_verifications(task_id=first.task_id)
        second = self.runtime.execute(
            "arithmetic-helper", {"expression": "6*7"}, operations(), bindings(),
        )
        after_events = self.store.list_events(correlation_id=first.execution_id)
        after_verifications = self.store.list_verifications(task_id=first.task_id)
        self.assertTrue(second.duplicate)
        self.assertEqual(second.output, first.output)
        self.assertEqual(after_events, before_events)
        self.assertEqual(after_verifications, before_verifications)


    def test_runtime_journal_failure_rolls_back_and_retry_recovers_from_reasoning_task(self):
        publish = self.runtime.events.publish

        def fail_terminal_event(event):
            if event.event_type in {
                "agent.execution_completed",
                "agent.execution_failed",
                "agent.output_contract_failed",
            }:
                raise OSError("agent result journal unavailable")
            return publish(event)

        with patch.object(self.runtime.events, "publish", side_effect=fail_terminal_event):
            with self.assertRaisesRegex(OSError, "agent result journal unavailable"):
                self.runtime.execute(
                    "arithmetic-helper", {"expression": "8*8"},
                    operations(), bindings(),
                )
        self.assertEqual(self.store.list_events(event_type="agent.execution_completed"), ())
        self.assertEqual(
            self.store._connection.execute(
                "SELECT COUNT(*) FROM provenance WHERE subject_type = 'agent_execution'"
            ).fetchone()[0],
            0,
        )
        self.assertEqual(
            self.store._connection.execute(
                "SELECT COUNT(*) FROM verifications WHERE subject_type = 'agent_execution'"
            ).fetchone()[0],
            0,
        )

        recovered = self.runtime.execute(
            "arithmetic-helper", {"expression": "8*8"},
            operations(), bindings(),
        )
        self.assertEqual(recovered.status, AgentExecutionStatus.SUCCEEDED)
        self.assertTrue(recovered.duplicate)
        self.assertEqual(recovered.output, {"numerator": 64, "denominator": 1})
        agent_events = self.store.list_events(event_type="agent.execution_completed")
        self.assertEqual(len(agent_events), 1)
        self.assertTrue(agent_events[0].payload["reasoning_duplicate"])



    def test_multi_node_reference_plan_is_namespaced_without_breaking_dependency_bindings(self):
        plan = [
            {
                "node_id": "first",
                "capability": "math.evaluate",
                "arguments": {"expression": "2+2"},
            },
            {
                "node_id": "second",
                "capability": "math.evaluate",
                "depends_on": ["first"],
                "arguments": {
                    "expression": {"$ref": "first", "path": ["canonical"]},
                },
            },
        ]
        output_map = {
            "numerator": {"$ref": "second", "path": ["numerator"]},
            "denominator": {"$ref": "second", "path": ["denominator"]},
        }
        # Input contract remains required even when this plan uses literal arguments.
        result = self.runtime.execute(
            "arithmetic-helper", {"expression": "unused by this plan"}, plan, output_map,
        )
        self.assertEqual(result.status, AgentExecutionStatus.SUCCEEDED)
        self.assertEqual(result.output, {"numerator": 4, "denominator": 1})
        event = self.store.get_event(result.event_id)
        node_map = event.payload["node_id_map"]
        self.assertEqual(set(node_map), {"first", "second"})
        graph = self.store.list_task_graphs(result.task_id)[0]
        by_id = {node.node_id: node for node in graph.nodes}
        self.assertEqual(by_id[node_map["second"]].dependencies, (node_map["first"],))
        self.assertEqual(
            self.store.get_task(result.task_id).status,
            TaskStatus.SUCCEEDED,
        )

    def test_execution_title_is_part_of_runtime_idempotency_identity(self):
        first = self.runtime.execute(
            "arithmetic-helper", {"expression": "3+4"},
            operations(), bindings(), title="Первый запуск",
        )
        second = self.runtime.execute(
            "arithmetic-helper", {"expression": "3+4"},
            operations(), bindings(), title="Повтор с другим заголовком",
        )
        self.assertNotEqual(first.execution_id, second.execution_id)
        self.assertNotEqual(first.task_id, second.task_id)
        self.assertFalse(second.duplicate)
        self.assertEqual(len(self.store.list_events(event_type="agent.execution_completed")), 2)


    def test_concurrent_identical_invocations_are_serialized_and_idempotent(self):
        def invoke():
            return self.runtime.execute(
                "arithmetic-helper", {"expression": "11*11"},
                operations(), bindings(),
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = list(pool.map(lambda _: invoke(), range(2)))
        self.assertEqual(first.execution_id, second.execution_id)
        self.assertEqual(first.status, AgentExecutionStatus.SUCCEEDED)
        self.assertEqual(second.status, AgentExecutionStatus.SUCCEEDED)
        self.assertEqual(sorted([first.duplicate, second.duplicate]), [False, True])
        self.assertEqual(len(self.store.list_events(event_type="agent.execution_completed")), 1)

    def test_reasoning_failure_is_recorded_without_claiming_output_verification(self):
        streamed = []
        result = self.runtime.execute(
            "arithmetic-helper", {"expression": "1/0"},
            operations(), bindings(), on_event=streamed.append,
        )
        self.assertEqual(result.status, AgentExecutionStatus.FAILED)
        self.assertEqual(result.verification_status, VerificationStatus.NOT_RUN)
        self.assertIsNone(result.output)
        self.assertEqual(self.store.get_task(result.task_id).status, TaskStatus.FAILED)
        event = self.store.get_event(result.event_id)
        self.assertEqual(event.event_type, "agent.execution_failed")
        self.assertIn("ReasoningExecutionError", event.payload["error"])
        self.assertEqual(streamed[0].event.event_type, "agent.execution_started")
        self.assertEqual(streamed[-1].event.event_type, "agent.execution_failed")
        self.assertEqual(streamed[-1].event.payload["verification_status"], "not_run")

    def test_output_binding_failure_is_durably_verified_as_failed(self):
        result = self.runtime.execute(
            "arithmetic-helper", {"expression": "2+2"},
            operations(), bindings(["does_not_exist"]),
        )
        self.assertEqual(result.status, AgentExecutionStatus.FAILED)
        self.assertEqual(result.verification_status, VerificationStatus.FAILED)
        verification = self.store.get_verification(result.verification_id)
        self.assertEqual(verification.status, VerificationStatus.FAILED)
        event = self.store.get_event(result.event_id)
        self.assertEqual(event.event_type, "agent.output_contract_failed")
        self.assertIn("cannot resolve object key", event.payload["error"])

    def test_output_contract_type_failure_is_durably_recorded(self):
        self.store.close()
        self.store = SQLiteStore(self.root / "origin.sqlite3")
        self.factory = AgentFactory(self.root, self.store)
        # Build a second version whose output contract deliberately expects strings.
        candidate = self.factory.create_candidate(agent_spec("0.2.0", output_type="string"))
        with patch("origin.agents.factory.run_regression_suite", return_value=fake_regression()):
            self.factory.validate_candidate(candidate.candidate_id)
        self.factory.approve_candidate(candidate.candidate_id, approved_by="reviewer", note="test")
        self.factory.activate_candidate(candidate.candidate_id, activated_by="operator")
        self.runtime = AgentRuntime(self.root, self.store, factory=self.factory)

        result = self.runtime.execute(
            "arithmetic-helper", {"expression": "2+2"},
            operations(), bindings(),
        )
        self.assertEqual(result.status, AgentExecutionStatus.FAILED)
        self.assertEqual(result.verification_status, VerificationStatus.FAILED)
        self.assertIn("must be a string", result.error)

    def test_unknown_output_node_is_rejected_before_reasoning_task_is_created(self):
        invalid = {
            "numerator": {"$ref": "missing", "path": ["numerator"]},
            "denominator": {"$ref": "sum", "path": ["denominator"]},
        }
        with self.assertRaisesRegex(AgentExecutionError, "unknown operation node"):
            self.runtime.execute(
                "arithmetic-helper", {"expression": "2+2"},
                operations(), invalid,
            )
        self.assertEqual(self.store.list_events(event_type="task.received"), ())

    def test_execution_refuses_active_agent_version_change_during_reasoning(self):
        original_execute = self.runtime.engine.execute

        def switch_version(request, *, on_event=None):
            result = original_execute(request, on_event=on_event)
            # Repoint the runtime to an alternate active version after computation.
            first = self.factory.get_candidate(self.candidate.candidate_id)
            newer = self.factory.create_candidate(agent_spec("0.2.0"))
            with patch("origin.agents.factory.run_regression_suite", return_value=fake_regression()):
                self.factory.validate_candidate(newer.candidate_id)
            self.factory.approve_candidate(newer.candidate_id, approved_by="reviewer", note="switch")
            self.factory.activate_candidate(newer.candidate_id, activated_by="operator")
            return result

        self.runtime.engine.execute = switch_version
        result = self.runtime.execute(
            "arithmetic-helper", {"expression": "2+2"},
            operations(), bindings(),
        )
        self.assertEqual(result.status, AgentExecutionStatus.FAILED)
        self.assertIn("version changed", result.error)
        self.assertEqual(self.factory.get_active_agent("arithmetic-helper")["pointer"]["version"], "0.2.0")


if __name__ == "__main__":
    unittest.main()
