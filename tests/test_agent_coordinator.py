from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from origin.agents.runtime import AgentExecutionResult, AgentExecutionStatus
from origin.core.models import VerificationStatus

from origin.agents.coordinator import (
    AgentCoordinator,
    AgentWorkflowError,
    AgentWorkflowStatus,
)
from origin.agents.factory import AgentFactory, CandidateStatus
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

    def _activate_verifier_agent(self, agent_id="independent-verifier"):
        spec = deepcopy(agent_spec())
        spec["agent_id"] = agent_id
        spec["name"] = "Независимый проверяющий"
        spec["capabilities"] = [{
            "capability_id": "logic.propositional", "version": "0.1.0",
            "scope": ["typed_json_request"],
        }]
        spec["input_contract"] = {"type": "object"}
        spec["output_contract"] = {
            "type": "object",
            "required": ["verdict", "checked_output_sha256", "evidence", "method_id"],
            "properties": {
                "verdict": {"type": "string"},
                "checked_output_sha256": {"type": "string"},
                "evidence": {"type": "string"},
                "method_id": {"type": "string"},
            },
        }
        candidate = self.factory.create_candidate(spec)
        with patch("origin.agents.factory.run_regression_suite", return_value=passed_regression()):
            tested = self.factory.validate_candidate(candidate.candidate_id)
        self.assertEqual(tested.status, CandidateStatus.TESTED)
        self.factory.approve_candidate(
            candidate.candidate_id, approved_by="reviewer", note="Independent verifier test.",
        )
        self.factory.activate_candidate(candidate.candidate_id, activated_by="operator")
        return self.factory.get_active_agent(agent_id)

    @staticmethod
    def _fake_execution(active, output, suffix):
        return AgentExecutionResult(
            execution_id=f"execution-{suffix}",
            agent_id=active["artifact"]["spec"]["agent_id"],
            agent_version=active["pointer"]["version"],
            candidate_id=active["pointer"]["candidate_id"],
            task_id=f"task-{suffix}",
            request_id=f"request-{suffix}",
            status=AgentExecutionStatus.SUCCEEDED,
            output=output,
            verification_id=None,
            verification_status=VerificationStatus.PASSED,
            event_id=f"event-{suffix}",
            event_sequence=None,
        )

    def _verified_plan(self, verdict="passed", verifier_agent_id="independent-verifier"):
        target_output = {"numerator": 4, "denominator": 1}
        target_hash = hashlib.sha256(
            json.dumps(target_output, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        verifier_output = {
            "verdict": verdict,
            "checked_output_sha256": target_hash,
            "evidence": "independent test oracle checked exact output",
            "method_id": "test.independent-oracle.v1",
        }
        return {
            "workflow_id": f"verified-{verdict}",
            "title": "Workflow with independent verification",
            "steps": [
                {
                    "step_id": "followup",
                    "agent_id": "arithmetic-helper",
                    "depends_on": ["verify"],
                    "inputs": {"expression": "5+6"},
                    "operations": operations(),
                    "output_bindings": output_bindings(),
                },
                {
                    "step_id": "verify",
                    "agent_id": verifier_agent_id,
                    "role": "verifier",
                    "verifies": "compute",
                    "depends_on": ["compute"],
                    "inputs": {
                        "artifact": {"$workflow_ref": "compute", "path": []},
                        "artifact_sha256": {
                            "$workflow_ref": "compute", "path": ["$meta", "output_sha256"],
                        },
                    },
                    "operations": operations(),
                    "output_bindings": output_bindings(),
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
        }, target_output, verifier_output

    def test_independent_verifier_is_executed_and_passed_gate_unlocks_dependents(self):
        verifier = self._activate_verifier_agent()
        plan, target_output, verifier_output = self._verified_plan()
        executor = self.factory.get_active_agent("arithmetic-helper")
        calls = [
            self._fake_execution(executor, target_output, "compute"),
            self._fake_execution(verifier, verifier_output, "verify"),
            self._fake_execution(executor, {"numerator": 11, "denominator": 1}, "followup"),
        ]
        with patch.object(self.coordinator.runtime, "execute", side_effect=calls) as execute:
            result = self.coordinator.execute(plan)
        self.assertEqual(result.status, AgentWorkflowStatus.SUCCEEDED)
        target = next(step for step in result.steps if step.step_id == "compute")
        self.assertEqual(target.verification_status, "passed")
        self.assertTrue(target.verification_independent)
        self.assertEqual(execute.call_count, 3)
        events = self.store.list_events(correlation_id=plan["workflow_id"])
        self.assertTrue(any(
            event.event_type == "agent.workflow_verification_completed"
            and event.payload["checked_output_sha256"] == target.output_sha256
            for event in events
        ))
        self.assertTrue(any(
            event.event_type == "agent.workflow_step_started"
            and event.payload["step_id"] == "followup"
            for event in events
        ))

    def test_failed_or_inconclusive_verification_blocks_downstream_and_hides_target_output(self):
        for verdict in ("failed", "inconclusive"):
            with self.subTest(verdict=verdict):
                verifier_id = f"independent-verifier-{verdict}"
                verifier = self._activate_verifier_agent(verifier_id)
                plan, target_output, verifier_output = self._verified_plan(verdict, verifier_id)
                plan["workflow_id"] += "-case"
                executor = self.factory.get_active_agent("arithmetic-helper")
                calls = [
                    self._fake_execution(executor, target_output, f"compute-{verdict}"),
                    self._fake_execution(verifier, verifier_output, f"verify-{verdict}"),
                ]
                with patch.object(self.coordinator.runtime, "execute", side_effect=calls) as execute:
                    result = self.coordinator.execute(plan)
                self.assertEqual(result.status, AgentWorkflowStatus.FAILED)
                target = next(step for step in result.steps if step.step_id == "compute")
                self.assertEqual(target.status, "failed")
                self.assertEqual(target.verification_status, verdict)
                self.assertIsNone(target.output)
                self.assertNotIn("compute", result.outputs)
                self.assertEqual(execute.call_count, 2)
                events = self.store.list_events(correlation_id=plan["workflow_id"])
                self.assertFalse(any(
                    event.event_type == "agent.workflow_step_started"
                    and event.payload["step_id"] == "followup"
                    for event in events
                ))


if __name__ == "__main__":
    unittest.main()
