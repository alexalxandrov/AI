from __future__ import annotations

import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from pathlib import Path
from unittest.mock import patch

from origin.agents.coordinator import (
    AgentCoordinator,
    AgentWorkflowError,
    AgentWorkflowStatus,
)
from origin.agents.factory import AgentFactory, CandidateStatus
from origin.core.hypotheses import HypothesisManager
from origin.core.cancellation import StopController
from origin.core.task_runtime import TaskRuntime
from origin.core.storage import SQLiteStore
from origin.tui.reasoning_stream import format_event


def agent_spec():
    return {
        "format_version": "1.0.0",
        "agent_id": "arithmetic-helper",
        "name": "Агент точной арифметики",
        "version": "0.1.0",
        "description": "Тестовый агент для координации.",
        "purpose": "Вычислять выражение и возвращать точную дробь.",
        "autonomy_level": "A0",
        "memory_policy": {"mode": "none", "max_bytes": 0, "retention_seconds": 0},
        "capabilities": [{
            "capability_id": "math.evaluate", "version": "0.1.0",
            "scope": ["typed_json_request"],
        }],
        "skill_refs": [],
        "input_contract": {
            "type": "object", "required": ["expression"],
            "properties": {
                "expression": {"type": "string", "maxLength": 4096},
                "seed": {"type": "integer", "minimum": 0},
            },
        },
        "output_contract": {
            "type": "object", "required": ["numerator", "denominator"],
            "properties": {
                "numerator": {"type": "integer"},
                "denominator": {"type": "integer", "minimum": 1},
            },
        },
        "budgets": {
            "max_operations": 4, "max_input_bytes": 8192, "max_output_bytes": 8192,
        },
    }


def verifier_spec():
    return {
        "format_version": "1.0.0",
        "agent_id": "math-verifier",
        "name": "Независимый математический верификатор",
        "version": "0.1.0",
        "description": "Проверяет рациональный результат отдельным Fraction oracle.",
        "purpose": "Независимо проверить заявленный рациональный результат.",
        "autonomy_level": "A0",
        "memory_policy": {"mode": "none", "max_bytes": 0, "retention_seconds": 0},
        "capabilities": [{
            "capability_id": "math.verify_rational", "version": "0.1.0",
            "scope": ["typed_json_request"],
        }],
        "skill_refs": [],
        "input_contract": {
            "type": "object",
            "required": ["expression", "numerator", "denominator", "output_sha256"],
            "properties": {
                "expression": {"type": "string", "maxLength": 4096},
                "numerator": {"type": "integer"},
                "denominator": {"type": "integer", "minimum": 1},
                "output_sha256": {"type": "string", "maxLength": 64},
            },
        },
        "output_contract": {
            "type": "object",
            "required": ["verdict", "checked_output_sha256", "evidence", "method_id"],
            "properties": {
                "verdict": {"type": "string"},
                "checked_output_sha256": {"type": "string", "maxLength": 64},
                "evidence": {"type": "string", "maxLength": 4096},
                "method_id": {"type": "string", "maxLength": 128},
            },
        },
        "budgets": {
            "max_operations": 2, "max_input_bytes": 8192, "max_output_bytes": 8192,
        },
    }


def verifier_operations():
    return [{
        "node_id": "verify",
        "capability": "math.verify_rational",
        "arguments": {
            "expression": {"$input": "expression"},
            "numerator": {"$input": "numerator"},
            "denominator": {"$input": "denominator"},
            "output_sha256": {"$input": "output_sha256"},
        },
    }]


def verifier_output_bindings():
    return {
        "verdict": {"$ref": "verify", "path": ["verdict"]},
        "checked_output_sha256": {"$ref": "verify", "path": ["checked_output_sha256"]},
        "evidence": {"$ref": "verify", "path": ["evidence"]},
        "method_id": {"$ref": "verify", "path": ["method_id"]},
    }


def operations():
    return [{
        "node_id": "sum",
        "capability": "math.evaluate",
        "arguments": {"expression": {"$input": "expression"}},
    }]


def output_bindings():
    return {
        "numerator": {"$ref": "sum", "path": ["numerator"]},
        "denominator": {"$ref": "sum", "path": ["denominator"]},
    }


def passed_regression():
    names = ("exact_math", "linear_equations", "logic", "horn_deduction", "graph_path", "reasoning_integration")
    suites = [
        {"suite_id": name, "passed": 1, "total": 1, "deterministic": 1, "success": True}
        for name in names
    ]
    return {"suite_count": len(suites), "passed_suites": len(suites), "success": True, "suites": suites}


class AgentCoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = SQLiteStore(self.root / "origin.sqlite3")
        self.factory = AgentFactory(self.root, self.store)
        candidate = self.factory.create_candidate(agent_spec())
        with patch("origin.agents.factory.run_regression_suite", return_value=passed_regression()):
            tested = self.factory.validate_candidate(candidate.candidate_id)
        self.assertEqual(tested.status, CandidateStatus.TESTED)
        self.factory.approve_candidate(candidate.candidate_id, approved_by="reviewer", note="Coordinator test.")
        self.factory.activate_candidate(candidate.candidate_id, activated_by="operator")
        verifier_candidate = self.factory.create_candidate(verifier_spec())
        with patch("origin.agents.factory.run_regression_suite", return_value=passed_regression()):
            verifier_tested = self.factory.validate_candidate(verifier_candidate.candidate_id)
        self.assertEqual(verifier_tested.status, CandidateStatus.TESTED)
        self.factory.approve_candidate(
            verifier_candidate.candidate_id, approved_by="reviewer", note="Independent verifier test."
        )
        self.factory.activate_candidate(verifier_candidate.candidate_id, activated_by="operator")
        self.coordinator = AgentCoordinator(self.root, self.store, factory=self.factory)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def plan(self):
        # Deliberately list the dependent step first: the coordinator must topologically order it.
        return {
            "workflow_id": "two-agent-steps",
            "title": "Проверка передачи результата между агентами",
            "steps": [
                {
                    "step_id": "followup",
                    "agent_id": "arithmetic-helper",
                    "depends_on": ["compute"],
                    "inputs": {
                        "expression": "3+4",
                        "seed": {"$workflow_ref": "compute", "path": ["numerator"]},
                    },
                    "operations": operations(),
                    "output_bindings": output_bindings(),
                },
                {
                    "step_id": "compute",
                    "agent_id": "arithmetic-helper",
                    "inputs": {"expression": "2+2"},
                    "operations": operations(),
                    "output_bindings": output_bindings(),
                },
            ],
        }

    def verified_plan(self, *, numerator_override=None, expression="2+2", workflow_id="verified-workflow"):
        verifier_numerator = (
            {"$workflow_ref": "compute", "path": ["numerator"]}
            if numerator_override is None else numerator_override
        )
        return {
            "workflow_id": workflow_id,
            "title": "Вычислить и независимо проверить результат",
            "steps": [
                {
                    "step_id": "followup",
                    "agent_id": "arithmetic-helper",
                    "depends_on": ["compute", "verify"],
                    "inputs": {
                        "expression": "3+4",
                        "seed": {"$workflow_ref": "compute", "path": ["numerator"]},
                    },
                    "operations": operations(),
                    "output_bindings": output_bindings(),
                },
                {
                    "step_id": "verify",
                    "agent_id": "math-verifier",
                    "role": "verifier",
                    "verifies": "compute",
                    "depends_on": ["compute"],
                    "inputs": {
                        "expression": expression,
                        "numerator": verifier_numerator,
                        "denominator": {"$workflow_ref": "compute", "path": ["denominator"]},
                        "output_sha256": {
                            "$workflow_ref": "compute",
                            "path": ["$meta", "output_sha256"],
                        },
                    },
                    "operations": verifier_operations(),
                    "output_bindings": verifier_output_bindings(),
                },
                {
                    "step_id": "compute",
                    "agent_id": "arithmetic-helper",
                    "requires_verification": True,
                    "inputs": {"expression": "2+2"},
                    "operations": operations(),
                    "output_bindings": output_bindings(),
                },
            ],
        }

    def test_independent_verifier_gates_downstream_and_records_evidence(self):
        streamed = []
        result = self.coordinator.execute(self.verified_plan(), on_event=streamed.append)
        self.assertEqual(result.status, AgentWorkflowStatus.SUCCEEDED)
        self.assertEqual([item.step_id for item in result.steps], ["compute", "verify", "followup"])
        compute = result.steps[0]
        self.assertTrue(compute.verification_independent)
        hypotheses = HypothesisManager(TaskRuntime(self.store)).list_hypotheses(compute.task_id)
        branches = HypothesisManager(TaskRuntime(self.store)).list_branches(compute.task_id)
        self.assertEqual(len(hypotheses), 1)
        self.assertEqual(hypotheses[0].status, "supported")
        self.assertEqual(len(branches), 1)
        self.assertEqual(branches[0].status, "supported")
        execution_provenance = self.store.list_provenance(
            subject_type="agent_execution", subject_id=compute.execution_id,
        )
        created_hypothesis_provenance = self.store.get_provenance(hypotheses[0].provenance_ids[0])
        self.assertTrue(execution_provenance)
        self.assertIn(execution_provenance[-1].provenance_id, created_hypothesis_provenance.parent_ids)
        self.assertEqual(compute.verification_status, "passed")
        self.assertEqual(result.outputs["verify"]["verdict"], "passed")
        events = self.store.list_events(correlation_id="verified-workflow")
        verification_event = next(
            event for event in events
            if event.event_type == "agent.workflow_verification_completed"
        )
        self.assertTrue(verification_event.payload["independent"])
        self.assertEqual(verification_event.payload["checked_output_sha256"], compute.output_sha256)
        rendered_verification = format_event(
            next(item.sequence for item in streamed
                 if item.event.event_type == "agent.workflow_verification_completed"),
            next(item.event for item in streamed
                 if item.event.event_type == "agent.workflow_verification_completed"),
        )
        self.assertIn("[ПРОВЕРКА ПРОЙДЕНА]", rendered_verification)
        self.assertIn("верификатор=math-verifier", rendered_verification)
        self.assertIn("вердикт=ПРОВЕРЕНО", rendered_verification)
        record = self.store.get_verification(verification_event.payload["verification_id"])
        self.assertTrue(record.independent)
        self.assertEqual(record.status.value, "passed")
        self.assertEqual(record.verifier, "math-verifier@0.1.0")
        followup_started = next(
            item.sequence for item in streamed
            if item.event.event_type == "agent.workflow_step_started"
            and item.event.payload.get("step_id") == "followup"
        )
        self.assertIsNotNone(verification_event.payload["verifier_execution_id"])
        verification_sequence = next(
            item.sequence for item in streamed
            if item.event.event_type == "agent.workflow_verification_completed"
        )
        self.assertLess(verification_sequence, followup_started)
        provenance_count = self.store._connection.execute(
            "SELECT COUNT(*) FROM provenance WHERE subject_type = 'agent_workflow_verification'"
        ).fetchone()[0]
        self.assertEqual(provenance_count, 1)

    def test_independently_verified_workflow_is_idempotent_and_restores_verdict(self):
        plan = self.verified_plan(workflow_id="verified-idempotent")
        first = self.coordinator.execute(plan)
        before = self.store.list_events(correlation_id="verified-idempotent")
        second = self.coordinator.execute(plan)
        after = self.store.list_events(correlation_id="verified-idempotent")
        self.assertFalse(first.duplicate)
        self.assertTrue(second.duplicate)
        self.assertEqual(second.status, AgentWorkflowStatus.SUCCEEDED)
        restored_compute = next(item for item in second.steps if item.step_id == "compute")
        self.assertTrue(restored_compute.verification_independent)
        self.assertEqual(restored_compute.verification_status, "passed")
        self.assertEqual(after, before)

    def test_failed_independent_verification_blocks_downstream_and_success(self):
        result = self.coordinator.execute(
            self.verified_plan(numerator_override=5, workflow_id="failed-verification"),
        )
        self.assertEqual(result.status, AgentWorkflowStatus.FAILED)
        compute = next(item for item in result.steps if item.step_id == "compute")
        self.assertTrue(compute.verification_independent)
        self.assertEqual(compute.verification_status, "failed")
        events = self.store.list_events(correlation_id="failed-verification")
        self.assertTrue(any(
            event.event_type == "agent.workflow_verification_failed" for event in events
        ))
        self.assertFalse(any(
            event.event_type == "agent.workflow_step_started"
            and event.payload.get("step_id") == "followup"
            for event in events
        ))
        compute = next(item for item in result.steps if item.step_id == "compute")
        manager = HypothesisManager(TaskRuntime(self.store))
        self.assertEqual(manager.list_hypotheses(compute.task_id)[0].status, "rejected")
        self.assertEqual(manager.list_branches(compute.task_id)[0].status, "rejected")

    def test_verifier_must_echo_exact_target_output_hash(self):
        plan = self.verified_plan(workflow_id="wrong-output-hash")
        verifier = next(step for step in plan["steps"] if step["step_id"] == "verify")
        verifier["inputs"]["output_sha256"] = "f" * 64
        result = self.coordinator.execute(plan)
        self.assertEqual(result.status, AgentWorkflowStatus.FAILED)
        events = self.store.list_events(correlation_id="wrong-output-hash")
        self.assertFalse(any(
            event.event_type == "agent.workflow_verification_completed" for event in events
        ))
        self.assertTrue(any(
            event.event_type == "agent.workflow_step_failed"
            and event.payload.get("step_id") == "verify"
            for event in events
        ))
        compute = next(item for item in result.steps if item.step_id == "compute")
        manager = HypothesisManager(TaskRuntime(self.store))
        self.assertEqual(manager.list_hypotheses(compute.task_id)[0].status, "inconclusive")
        self.assertEqual(manager.list_branches(compute.task_id)[0].status, "inconclusive")

    def test_inconclusive_verification_is_not_accepted(self):
        result = self.coordinator.execute(
            self.verified_plan(expression="2+(", workflow_id="inconclusive-verification"),
        )
        self.assertEqual(result.status, AgentWorkflowStatus.FAILED)
        compute = next(item for item in result.steps if item.step_id == "compute")
        self.assertTrue(compute.verification_independent)
        self.assertEqual(compute.verification_status, "inconclusive")
        self.assertTrue(any(
            event.event_type == "agent.workflow_verification_inconclusive"
            for event in self.store.list_events(correlation_id="inconclusive-verification")
        ))
        manager = HypothesisManager(TaskRuntime(self.store))
        self.assertEqual(manager.list_hypotheses(compute.task_id)[0].status, "inconclusive")
        self.assertEqual(manager.list_branches(compute.task_id)[0].status, "inconclusive")

    def test_required_executor_cannot_run_without_verifier_or_downstream_gate(self):
        plan = self.verified_plan(workflow_id="missing-verifier")
        plan["steps"] = [step for step in plan["steps"] if step["step_id"] != "verify"]
        next(step for step in plan["steps"] if step["step_id"] == "followup")["depends_on"] = ["compute"]
        with self.assertRaisesRegex(AgentWorkflowError, "requires an independent verifier"):
            self.coordinator.execute(plan)
        self.assertEqual(self.store.list_events(correlation_id="missing-verifier"), ())

        plan = self.verified_plan(workflow_id="missing-gate")
        next(step for step in plan["steps"] if step["step_id"] == "followup")["depends_on"] = ["compute"]
        with self.assertRaisesRegex(AgentWorkflowError, "must also depend on verifier"):
            self.coordinator.execute(plan)
        self.assertEqual(self.store.list_events(correlation_id="missing-gate"), ())

    def test_verifier_must_be_a_distinct_agent_with_disjoint_capabilities(self):
        plan = self.verified_plan(workflow_id="self-verification")
        next(step for step in plan["steps"] if step["step_id"] == "verify")["agent_id"] = "arithmetic-helper"
        with self.assertRaisesRegex(AgentWorkflowError, "distinct agent and disjoint capability"):
            self.coordinator.execute(plan)
        self.assertEqual(self.store.list_events(correlation_id="self-verification"), ())

    def test_executes_sequential_dag_and_streams_real_agent_handoffs_in_russian(self):
        streamed = []
        result = self.coordinator.execute(self.plan(), on_event=streamed.append)
        self.assertEqual(result.status, AgentWorkflowStatus.SUCCEEDED)
        self.assertEqual([item.step_id for item in result.steps], ["compute", "followup"])
        self.assertEqual(result.outputs["compute"], {"numerator": 4, "denominator": 1})
        self.assertEqual(result.outputs["followup"], {"numerator": 7, "denominator": 1})
        event_types = [item.event.event_type for item in streamed]
        self.assertEqual(event_types[0], "agent.workflow_started")
        self.assertEqual(event_types[-1], "agent.workflow_completed")
        rendered_workflow = format_event(streamed[0].sequence, streamed[0].event)
        rendered_step = format_event(
            next(item.sequence for item in streamed if item.event.event_type == "agent.workflow_step_started"),
            next(item.event for item in streamed if item.event.event_type == "agent.workflow_step_started"),
        )
        self.assertIn("[СЦЕНАРИЙ]", rendered_workflow)
        self.assertIn("[НАЗНАЧЕНИЕ]", rendered_step)
        self.assertIn("подзадача=compute", rendered_step)
        self.assertIn("agent.workflow_step_started", event_types)
        self.assertIn("agent.execution_started", event_types)
        self.assertIn("agent.execution_completed", event_types)
        self.assertIn("agent.workflow_step_completed", event_types)
        sequences = [item.sequence for item in streamed]
        self.assertEqual(sequences, sorted(sequences))
        events = self.store.list_events(correlation_id="two-agent-steps")
        completed = [event for event in events if event.event_type == "agent.workflow_step_completed"]
        self.assertEqual([event.payload["step_id"] for event in completed], ["compute", "followup"])
        self.assertEqual(completed[1].payload["depends_on"], ("compute",))
        self.assertFalse(completed[0].payload["verification_independent"])
        self.assertFalse(completed[1].payload["verification_independent"])
        provenance_count = self.store._connection.execute(
            "SELECT COUNT(*) FROM provenance WHERE subject_type = 'agent_workflow_step'"
        ).fetchone()[0]
        self.assertEqual(provenance_count, 2)

    def test_completed_workflow_is_idempotent_and_replayed_from_durable_events(self):
        first = self.coordinator.execute(self.plan())
        before = self.store.list_events(correlation_id="two-agent-steps")
        second = self.coordinator.execute(self.plan())
        after = self.store.list_events(correlation_id="two-agent-steps")
        self.assertFalse(first.duplicate)
        self.assertTrue(second.duplicate)
        self.assertEqual(second.status, AgentWorkflowStatus.SUCCEEDED)
        self.assertEqual(second.outputs, first.outputs)
        self.assertEqual(after, before)

    def test_step_operation_budget_is_rejected_before_workflow_start(self):
        plan = self.plan()
        plan["workflow_id"] = "step-operation-budget"
        step = plan["steps"][0]
        step_operations = [
            {
                "node_id": f"too-many-{index}",
                "capability": "math.evaluate",
                "arguments": {"expression": "1+1"},
            }
            for index in range(5)
        ]
        step["operations"] = step_operations
        step["output_bindings"] = {
            "numerator": {"$ref": step_operations[0]["node_id"], "path": ["numerator"]},
            "denominator": {"$ref": step_operations[0]["node_id"], "path": ["denominator"]},
        }
        with self.assertRaisesRegex(AgentWorkflowError, "active agent .* allows at most 4"):
            self.coordinator.execute(plan)
        self.assertEqual(self.store.list_events(correlation_id="step-operation-budget"), ())

    def test_workflow_aggregate_operation_budget_is_rejected_before_any_side_effect(self):
        steps = []
        for step_index in range(13):
            step_operations = [
                {
                    "node_id": f"op-{step_index}-{operation_index}",
                    "capability": "math.evaluate",
                    "arguments": {"expression": "1+1"},
                }
                for operation_index in range(5)
            ]
            first_node = step_operations[0]["node_id"]
            steps.append({
                "step_id": f"step-{step_index}",
                "agent_id": "arithmetic-helper",
                "inputs": {"expression": "1+1"},
                "operations": step_operations,
                "output_bindings": {
                    "numerator": {"$ref": first_node, "path": ["numerator"]},
                    "denominator": {"$ref": first_node, "path": ["denominator"]},
                },
            })
        plan = {
            "workflow_id": "aggregate-operation-budget",
            "title": "Проверка суммарного лимита операций",
            "steps": steps,
        }
        with self.assertRaisesRegex(AgentWorkflowError, "maximum is 64"):
            self.coordinator.execute(plan)
        self.assertEqual(self.store.list_events(correlation_id="aggregate-operation-budget"), ())

    def test_invalid_step_input_stops_workflow_and_downstream_steps_never_start(self):
        plan = self.plan()
        plan["workflow_id"] = "failed-workflow"
        plan["steps"] = [
            {
                "step_id": "compute", "agent_id": "arithmetic-helper",
                "inputs": {"expression": "2+2"}, "operations": operations(),
                "output_bindings": output_bindings(),
            },
            {
                "step_id": "bad", "agent_id": "arithmetic-helper", "depends_on": ["compute"],
                "inputs": {"expression": 123}, "operations": operations(),
                "output_bindings": output_bindings(),
            },
            {
                "step_id": "never-run", "agent_id": "arithmetic-helper", "depends_on": ["bad"],
                "inputs": {"expression": "5+6"}, "operations": operations(),
                "output_bindings": output_bindings(),
            },
        ]
        result = self.coordinator.execute(plan)
        self.assertEqual(result.status, AgentWorkflowStatus.FAILED)
        self.assertEqual(result.steps[-1].step_id, "bad")
        self.assertNotIn("never-run", [item.step_id for item in result.steps])
        events = self.store.list_events(correlation_id="failed-workflow")
        self.assertTrue(any(event.event_type == "agent.workflow_failed" for event in events))
        self.assertFalse(any(
            event.event_type == "agent.workflow_step_started"
            and event.payload.get("step_id") == "never-run"
            for event in events
        ))

    def test_stop_wins_after_durable_step_failure_before_workflow_failed_commit(self):
        workflow_id = "stop-before-failed-terminal"
        plan = {
            "workflow_id": workflow_id,
            "title": "STOP между ошибкой шага и terminal failure",
            "steps": [
                {
                    "step_id": "bad", "agent_id": "arithmetic-helper",
                    "inputs": {"expression": 123}, "operations": operations(),
                    "output_bindings": output_bindings(),
                },
            ],
        }
        controller = StopController(self.store)

        def stop_after_durable_step_failure(item):
            if item.event.event_type == "agent.workflow_step_failed":
                accepted = controller.request_stop(
                    workflow_id, requested_by="external_tui",
                    reason="Остановить до фиксации terminal failure.",
                )
                self.assertTrue(accepted.accepted)

        result = self.coordinator.execute(plan, on_event=stop_after_durable_step_failure)
        self.assertEqual(result.status, AgentWorkflowStatus.CANCELLED)
        events = self.store.list_events(correlation_id=workflow_id)
        event_types = [event.event_type for event in events]
        self.assertIn("agent.workflow_step_failed", event_types)
        self.assertIn("agent.workflow_cancelled", event_types)
        self.assertNotIn("agent.workflow_failed", event_types)
        self.assertEqual(event_types.count("agent.workflow_cancelled"), 1)
        self.assertEqual(event_types.count("agent.workflow_failed"), 0)
        self.assertTrue(controller.is_stop_requested(workflow_id))
    def test_stop_from_second_connection_wins_before_terminal_failure_commit(self):
        workflow_id = "stop-wins-terminal-failure-cross-connection"
        plan = {
            "workflow_id": workflow_id,
            "title": "STOP из второго соединения до terminal failure",
            "steps": [
                {
                    "step_id": "bad", "agent_id": "arithmetic-helper",
                    "inputs": {"expression": 123}, "operations": operations(),
                    "output_bindings": output_bindings(),
                },
            ],
        }
        stop_store = SQLiteStore(self.root / "origin.sqlite3")
        controller = StopController(stop_store)

        def stop_after_durable_step_failure(item):
            if item.event.event_type == "agent.workflow_step_failed":
                accepted = controller.request_stop(
                    workflow_id, requested_by="external_tui",
                    reason="Commit STOP from an independent SQLite connection before terminal failure.",
                )
                self.assertTrue(accepted.accepted)

        try:
            result = self.coordinator.execute(plan, on_event=stop_after_durable_step_failure)
            self.assertEqual(result.status, AgentWorkflowStatus.CANCELLED)
            events = self.store.list_events(correlation_id=workflow_id)
            event_types = [item.event_type for item in events]
            self.assertIn("agent.workflow_step_failed", event_types)
            self.assertIn("agent.workflow_stop_requested", event_types)
            self.assertEqual(event_types.count("agent.workflow_cancelled"), 1)
            self.assertNotIn("agent.workflow_failed", event_types)
            self.assertEqual(self.store.integrity_check(), ("ok",))
            self.assertEqual(self.store.foreign_key_check(), ())
        finally:
            stop_store.close()

    def test_terminal_failure_commit_wins_concurrent_stop_from_second_connection(self):
        workflow_id = "terminal-failure-stop-cross-connection"
        plan = {
            "workflow_id": workflow_id,
            "title": "Terminal failure против позднего STOP",
            "steps": [
                {
                    "step_id": "bad", "agent_id": "arithmetic-helper",
                    "inputs": {"expression": 123}, "operations": operations(),
                    "output_bindings": output_bindings(),
                },
            ],
        }
        stop_store = SQLiteStore(self.root / "origin.sqlite3")
        controller = StopController(stop_store)
        terminal_transaction_entered = Event()
        stop_begin_attempted = Event()
        release_terminal = Event()
        stop_store._connection.set_trace_callback(
            lambda statement: stop_begin_attempted.set()
            if statement.strip().upper() == "BEGIN IMMEDIATE" else None
        )
        original_publish = self.coordinator._publish

        def pause_before_terminal_publish(
            workflow_id_arg, event_type, key, message, payload, **kwargs,
        ):
            if event_type == "agent.workflow_failed":
                terminal_transaction_entered.set()
                if not stop_begin_attempted.wait(timeout=5):
                    raise TimeoutError("Concurrent STOP did not reach SQLite BEGIN IMMEDIATE.")
                if not release_terminal.wait(timeout=5):
                    raise TimeoutError("Terminal failure transaction release timed out.")
            return original_publish(
                workflow_id_arg, event_type, key, message, payload, **kwargs,
            )

        def request_stop():
            return controller.request_stop(
                workflow_id, requested_by="external_tui",
                reason="Concurrent STOP while terminal failure commit holds SQLite write lock.",
            )

        try:
            with patch.object(self.coordinator, "_publish", pause_before_terminal_publish):
                with ThreadPoolExecutor(max_workers=2) as executor:
                    workflow_future = executor.submit(self.coordinator.execute, plan)
                    self.assertTrue(terminal_transaction_entered.wait(timeout=10))
                    stop_future = executor.submit(request_stop)
                    try:
                        self.assertTrue(stop_begin_attempted.wait(timeout=5))
                        self.assertFalse(stop_future.done())
                    finally:
                        release_terminal.set()
                    result = workflow_future.result(timeout=15)
                    stop_result = stop_future.result(timeout=15)

            self.assertEqual(result.status, AgentWorkflowStatus.FAILED)
            self.assertFalse(stop_result.accepted)
            self.assertEqual(stop_result.terminal_event_type, "agent.workflow_failed")
            events = self.store.list_events(correlation_id=workflow_id)
            terminal_types = [
                item.event_type for item in events
                if item.event_type in {
                    "agent.workflow_completed", "agent.workflow_failed",
                    "agent.workflow_cancelled",
                }
            ]
            self.assertEqual(terminal_types, ["agent.workflow_failed"])
            self.assertFalse(any(
                item.event_type == "agent.workflow_stop_requested" for item in events
            ))
            self.assertEqual(self.store.integrity_check(), ("ok",))
            self.assertEqual(self.store.foreign_key_check(), ())
        finally:
            stop_store.close()

    def test_cycle_and_undeclared_reference_are_rejected_before_any_side_effect(self):
        plan = self.plan()
        plan["workflow_id"] = "cycle-workflow"
        plan["steps"][0]["depends_on"] = ["compute"]
        plan["steps"][1]["depends_on"] = ["followup"]
        with self.assertRaisesRegex(AgentWorkflowError, "cycle"):
            self.coordinator.execute(plan)
        self.assertEqual(self.store.list_events(correlation_id="cycle-workflow"), ())

        plan = self.plan()
        plan["workflow_id"] = "undeclared-ref"
        plan["steps"][0]["depends_on"] = []
        with self.assertRaisesRegex(AgentWorkflowError, "without declaring"):
            self.coordinator.execute(plan)
        self.assertEqual(self.store.list_events(correlation_id="undeclared-ref"), ())

    def test_workflow_id_is_bound_to_immutable_plan_hash(self):
        first = self.coordinator.execute(self.plan())
        altered = self.plan()
        altered["title"] = "Другой сценарий"
        with self.assertRaisesRegex(AgentWorkflowError, "different immutable plan"):
            self.coordinator.execute(altered)
        self.assertEqual(first.status, AgentWorkflowStatus.SUCCEEDED)


if __name__ == "__main__":
    unittest.main()
