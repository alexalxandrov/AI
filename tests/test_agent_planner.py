from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

from origin.agents.factory import AgentFactory, CandidateStatus
from origin.agents.planner import AgentPlanStatus, AgentPlanner, AgentPlannerError
from origin.agents.coordinator import AgentWorkflowError, AgentWorkflowStatus, _digest
from origin.core.storage import SQLiteStore
from origin.core.models import TaskEnvelope
from origin.core.hypotheses import HypothesisManager
from origin.core.task_runtime import TaskRuntime
from origin.tui.reasoning_stream import format_event


def regression_success():
    return {
        "success": True,
        "suite_count": 1,
        "passed": 1,
        "failed": 0,
        "skipped": 0,
        "results": [{"suite_id": "planner-smoke", "success": True, "checks": []}],
    }


def executor_spec(agent_id="math-specialist", version="0.1.0"):
    return {
        "format_version": "1.0.0",
        "agent_id": agent_id,
        "name": "Точный вычислитель",
        "version": version,
        "description": "Вычисляет точные рациональные выражения.",
        "purpose": "Выполнять точную арифметику.",
        "autonomy_level": "A0",
        "memory_policy": {"mode": "none", "max_bytes": 0, "retention_seconds": 0},
        "capabilities": [{
            "capability_id": "math.evaluate", "version": "0.1.0",
            "scope": ["typed_json_request"],
        }],
        "skill_refs": [],
        "input_contract": {
            "type": "object",
            "required": ["expression"],
            "properties": {"expression": {"type": "string", "maxLength": 4096}},
        },
        "output_contract": {
            "type": "object",
            "required": ["numerator", "denominator"],
            "properties": {
                "numerator": {"type": "integer"},
                "denominator": {"type": "integer", "minimum": 1},
            },
        },
        "budgets": {
            "max_operations": 2, "max_input_bytes": 8192, "max_output_bytes": 8192,
        },
    }


def verifier_spec():
    return {
        "format_version": "1.0.0",
        "agent_id": "math-verifier",
        "name": "Независимый математический верификатор",
        "version": "0.1.0",
        "description": "Проверяет рациональные результаты отдельным Fraction oracle.",
        "purpose": "Независимо проверить результат вычисления.",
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


class AgentPlannerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = SQLiteStore(":memory:")
        self.factory = AgentFactory(self.root, self.store)
        self._activate(executor_spec())
        self._activate(verifier_spec())
        self.planner = AgentPlanner(self.root, self.store, factory=self.factory)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def _activate(self, spec):
        candidate = self.factory.create_candidate(spec)
        with patch("origin.agents.factory.run_regression_suite", return_value=regression_success()):
            tested = self.factory.validate_candidate(candidate.candidate_id)
        self.assertEqual(tested.status, CandidateStatus.TESTED)
        self.factory.approve_candidate(
            candidate.candidate_id, approved_by="test-reviewer", note="Unit test approval.",
        )
        return self.factory.activate_candidate(candidate.candidate_id, activated_by="test-operator")

    def request(self, **overrides):
        request = {
            "request_id": "calc-request-001",
            "task_type": "math.evaluate",
            "title": "Вычислить 2+2 и проверить результат",
            "inputs": {"expression": "2+2"},
            "requires_verification": True,
        }
        request.update(overrides)
        return request

    def test_proposal_selects_distinct_agents_and_does_not_execute(self):
        streamed = []
        proposal = self.planner.propose(self.request(), on_event=streamed.append)
        self.assertEqual(proposal.status, AgentPlanStatus.PROPOSED)
        self.assertIsNotNone(proposal.plan_sha256)
        self.assertEqual(
            {item["agent_id"] for item in proposal.selections},
            {"math-specialist", "math-verifier"},
        )
        self.assertEqual(
            {item["capability_ids"][0] for item in proposal.selections},
            {"math.evaluate", "math.verify_rational"},
        )
        event_types = [item.event.event_type for item in streamed]
        self.assertEqual(event_types[0], "agent.plan_scan_started")
        self.assertEqual(event_types.count("agent.plan_candidate_checked"), 2)
        self.assertEqual(event_types.count("agent.plan_agent_selected"), 2)
        self.assertIn("agent.plan_dag_built", event_types)
        self.assertEqual(event_types[-1], "agent.plan_proposed")
        rendered = format_event(streamed[-1].sequence, streamed[-1].event)
        self.assertIn("[ПЛАН ПРЕДЛОЖЕН]", rendered)
        self.assertIn("агенты=", rendered)
        self.assertFalse(any(
            event.event_type == "agent.workflow_started"
            for event in self.store.list_events(correlation_id=proposal.plan["workflow_id"])
        ))

    def test_algorithmic_branch_evidence_reasons_are_rendered_in_russian(self):
        event = type("Event", (), {
            "event_type": "reasoning.branch_evidence_recorded",
            "occurred_at": None,
            "payload": {
                "evidence": {
                    "kind": "graph_route_decision",
                    "decision": "queued",
                    "reason": "no_finalized_route",
                },
                "evidence_id": "evidence-identifier",
            },
        })()
        rendered = format_event(1, event)
        self.assertIn("ДОБАВЛЕН В ОЧЕРЕДЬ", rendered)
        self.assertIn("подтверждённого маршрута", rendered)

        event.payload["evidence"] = {
            "kind": "horn_rule_match",
            "decision": "no_match",
            "reason": "constant_mismatch",
        }
        rendered = format_event(2, event)
        self.assertIn("НЕТ СОПОСТАВЛЕНИЯ", rendered)
        self.assertIn("не совпадает константа", rendered)

    def test_agent_selection_tie_break_is_deterministic(self):
        self._activate(executor_spec("a-math-specialist"))
        proposal = self.planner.propose(self.request(request_id="deterministic-selection-001"))
        compute = next(item for item in proposal.selections if item["step_id"] == "compute")
        self.assertEqual(compute["agent_id"], "a-math-specialist")
        self.assertEqual(compute["autonomy_level"], "A0")

    def test_execution_is_impossible_before_explicit_approval(self):
        proposal = self.planner.propose(self.request())
        with self.assertRaisesRegex(AgentPlannerError, "explicit approval"):
            self.planner.execute_approved(proposal.proposal_id)
        self.assertFalse(any(
            event.event_type == "agent.workflow_started"
            for event in self.store.list_events(correlation_id=proposal.plan["workflow_id"])
        ))

    def test_approved_immutable_plan_executes_and_completes(self):
        proposal = self.planner.propose(self.request())
        with self.assertRaises(TypeError):
            proposal.plan["title"] = "tampered"
        approved = self.planner.approve(
            proposal.proposal_id, approved_by="local_user", note="Разрешаю вычислить и проверить.",
        )
        self.assertEqual(approved.status, AgentPlanStatus.APPROVED)
        result = self.planner.execute_approved(proposal.proposal_id)
        self.assertEqual(result.status, AgentWorkflowStatus.SUCCEEDED)
        self.assertTrue(next(step for step in result.steps if step.step_id == "compute").verification_independent)
        self.assertEqual(self.planner.get_proposal(proposal.proposal_id).status, AgentPlanStatus.COMPLETED)
        events = self.store.list_events(correlation_id=proposal.proposal_id)
        self.assertTrue(any(event.event_type == "agent.plan_approved" for event in events))
        self.assertTrue(any(event.event_type == "agent.plan_completed" for event in events))

    def test_planner_intake_persists_task_runtime_record_and_agent_dag(self):
        proposal = self.planner.propose(self.request(
            request_id="task-runtime-intake-001",
        ))
        proposal_event = next(
            event for event in self.store.list_events(correlation_id=proposal.proposal_id)
            if event.event_type == "agent.plan_proposed"
        )
        task_id = proposal_event.payload["task_id"]
        trace = TaskRuntime(self.store).get_trace(task_id)

        self.assertEqual(trace.task.status.value, "queued")
        self.assertEqual(trace.task.correlation_id, proposal.proposal_id)
        self.assertEqual(trace.task.task_type, "math.evaluate")
        self.assertEqual(trace.task.inputs, {"expression": "2+2"})
        self.assertEqual(len(trace.graphs), 1)
        graph = trace.graphs[0]
        nodes = {node.metadata["planner_step_id"]: node for node in graph.nodes}
        self.assertEqual(
            {node.metadata["planner_step_id"] for node in graph.nodes},
            {"compute", "verify"},
        )
        self.assertEqual(nodes["verify"].dependencies, (nodes["compute"].node_id,))
        self.assertEqual(nodes["compute"].metadata["agent_id"], "math-specialist")
        self.assertEqual(nodes["verify"].metadata["role"], "verifier")
        task_event_types = [
            stored.event.event_type for stored in trace.events
        ]
        self.assertIn("task.received", task_event_types)
        self.assertIn("task.graph_created", task_event_types)

        # Recipe-local step names repeat across tasks; persisted node IDs must not.
        second = self.planner.propose(self.request(request_id="task-runtime-intake-002"))
        second_event = next(
            event for event in self.store.list_events(correlation_id=second.proposal_id)
            if event.event_type == "agent.plan_proposed"
        )
        second_graph = TaskRuntime(self.store).get_trace(second_event.payload["task_id"]).graphs[0]
        self.assertTrue(
            {node.node_id for node in graph.nodes}.isdisjoint(
                node.node_id for node in second_graph.nodes
            )
        )
        self.assertFalse(any(
            event.event_type == "agent.workflow_started"
            for event in self.store.list_events(correlation_id=proposal.plan["workflow_id"])
        ))

    def test_task_runtime_tracks_approved_workflow_lifecycle_and_terminal_replay(self):
        proposal = self.planner.propose(self.request(
            request_id="task-runtime-lifecycle-001",
        ))
        proposal_event = next(
            event for event in self.store.list_events(correlation_id=proposal.proposal_id)
            if event.event_type == "agent.plan_proposed"
        )
        task_id = proposal_event.payload["task_id"]
        runtime = TaskRuntime(self.store)
        self.assertEqual(runtime.get_task(task_id).status.value, "queued")

        self.planner.approve(proposal.proposal_id, approved_by="local_user")
        self.assertEqual(runtime.get_task(task_id).status.value, "queued")
        result = self.planner.execute_approved(proposal.proposal_id)
        self.assertEqual(result.status, AgentWorkflowStatus.SUCCEEDED)
        self.assertEqual(runtime.get_task(task_id).status.value, "succeeded")

        node_status_events = [
            event for event in self.store.list_events(task_id=task_id)
            if event.event_type == "task.node_status_changed"
        ]
        graph_nodes = {
            node.metadata["planner_step_id"]: node.node_id
            for node in runtime.get_trace(task_id).graphs[0].nodes
        }
        self.assertEqual(
            {(event.payload["planner_step_id"], event.payload["status"])
             for event in node_status_events},
            {
                ("compute", "running"), ("compute", "succeeded"),
                ("verify", "running"), ("verify", "succeeded"),
            },
        )
        self.assertTrue(all(
            event.payload["node_id"] == graph_nodes[event.payload["planner_step_id"]]
            for event in node_status_events
        ))
        projected = {
            node.metadata["planner_step_id"]: node.status.value
            for node in runtime.get_trace(task_id).graphs[0].nodes
        }
        self.assertEqual(projected, {"compute": "succeeded", "verify": "succeeded"})

        linked_events = [
            event for event in self.store.list_events(task_id=task_id)
            if event.event_type == "task.workflow_event_linked"
        ]
        linked_types = {event.payload["source_event_type"] for event in linked_events}
        self.assertIn("agent.workflow_step_started", linked_types)
        self.assertIn("agent.workflow_step_completed", linked_types)
        self.assertIn("agent.workflow_verification_completed", linked_types)
        self.assertTrue(all(event.payload.get("source_event_id") for event in linked_events))
        linked_ids_before_replay = tuple(event.event_id for event in linked_events)

        status_events = [
            event for event in self.store.list_events(correlation_id=proposal.proposal_id)
            if event.event_type == "task.status_changed"
        ]
        self.assertEqual(
            [event.payload["to_status"] for event in status_events],
            ["running", "succeeded"],
        )
        replay = self.planner.execute_approved(proposal.proposal_id)
        self.assertEqual(replay.status, AgentWorkflowStatus.SUCCEEDED)
        self.assertEqual(runtime.get_task(task_id).status.value, "succeeded")
        linked_ids_after_replay = tuple(
            event.event_id for event in self.store.list_events(task_id=task_id)
            if event.event_type == "task.workflow_event_linked"
        )
        self.assertEqual(linked_ids_after_replay, linked_ids_before_replay)
        self.assertEqual(
            len([
                event for event in self.store.list_events(correlation_id=proposal.proposal_id)
                if event.event_type == "task.status_changed"
            ]),
            2,
        )

    def test_reasoning_execution_failure_is_durable_and_replays_after_sqlite_restart(self):
        database_path = self.root / "reasoning-failure-replay.sqlite3"
        self.store.close()
        self.store = SQLiteStore(database_path)
        self.factory = AgentFactory(self.root, self.store)
        # The original in-memory database was closed above; rebuild its agent fixtures
        # in the new file-backed database before asking Planner to select agents.
        self._activate(executor_spec())
        self._activate(verifier_spec())
        self.planner = AgentPlanner(self.root, self.store, factory=self.factory)

        proposal = self.planner.propose(self.request(
            request_id="reasoning-execution-failure-replay-001",
            title="Ошибка вычисления с durable replay",
            inputs={"expression": "2+2"},
        ))
        self.assertEqual(proposal.status, AgentPlanStatus.PROPOSED)
        self.planner.approve(proposal.proposal_id, approved_by="local_user")
        # Keep preflight valid; inject a deterministic fault only during approved execution.
        with patch(
            "origin.core.reasoning._run_capability",
            side_effect=ZeroDivisionError("injected execution-time division by zero"),
        ):
            result = self.planner.execute_approved(proposal.proposal_id)

        self.assertEqual(result.status, AgentWorkflowStatus.FAILED)
        failed_step = next(step for step in result.steps if step.step_id == "compute")
        self.assertEqual(failed_step.status, "failed")
        self.assertIn("ReasoningExecutionError", failed_step.error or "")
        self.assertIsNotNone(failed_step.execution_id)
        self.assertIsNotNone(failed_step.task_id)

        workflow_id = proposal.plan["workflow_id"]
        execution_id = failed_step.execution_id
        task_id = failed_step.task_id
        workflow_events = self.store.list_events(correlation_id=workflow_id)
        execution_events = self.store.list_events(correlation_id=execution_id)
        task_events = self.store.list_events(task_id=task_id)
        self.assertEqual(sum(event.event_type == "agent.workflow_failed" for event in workflow_events), 1)
        self.assertFalse(any(event.event_type == "agent.workflow_completed" for event in workflow_events))
        self.assertFalse(any(
            event.event_type == "agent.workflow_step_started"
            and event.payload.get("role") == "verifier"
            for event in workflow_events
        ))
        self.assertEqual(sum(event.event_type == "agent.execution_started" for event in execution_events), 1)
        self.assertEqual(sum(event.event_type == "agent.execution_failed" for event in execution_events), 1)
        self.assertFalse(any(
            event.event_type in {"agent.execution_completed", "agent.output_contract_failed"}
            for event in execution_events
        ))
        self.assertTrue(any(event.event_type == "reasoning.operation_failed" for event in task_events))

        planner_task_id = next(
            event.payload["task_id"] for event in self.store.list_events(correlation_id=proposal.proposal_id)
            if event.event_type == "agent.plan_proposed"
        )
        planner_trace = TaskRuntime(self.store).get_trace(planner_task_id)
        self.assertEqual(planner_trace.task.status.value, "failed")
        failed_nodes = {
            node.metadata["planner_step_id"]: node.status.value
            for graph in planner_trace.graphs for node in graph.nodes
        }
        self.assertEqual(failed_nodes, {"compute": "failed", "verify": "queued"})
        linked_failure = [
            item.event for item in planner_trace.events
            if item.event.event_type == "task.workflow_event_linked"
            and item.event.payload.get("source_event_type") == "agent.workflow_step_failed"
        ]
        self.assertEqual(len(linked_failure), 1)
        self.assertEqual(linked_failure[0].payload["source_task_id"], task_id)
        linked_ids_before_restart = tuple(
            item.event.event_id for item in planner_trace.events
            if item.event.event_type == "task.workflow_event_linked"
        )

        failed_operations = self.store.list_operations(task_id=task_id)
        self.assertTrue(failed_operations)
        self.assertTrue(any(item.status.value == "failed" for item in failed_operations))
        operation_snapshot = tuple(
            (item.operation_id, item.status.value, item.result_hash)
            for item in failed_operations
        )
        workflow_event_ids = tuple(event.event_id for event in workflow_events)
        execution_event_ids = tuple(event.event_id for event in execution_events)
        self.assertEqual(self.store.integrity_check(), ("ok",))
        self.assertEqual(self.store.foreign_key_check(), ())

        self.store.close()
        self.store = SQLiteStore(database_path)
        self.factory = AgentFactory(self.root, self.store)
        self.planner = AgentPlanner(self.root, self.store, factory=self.factory)
        replayed = self.planner.execute_approved(proposal.proposal_id)
        self.assertTrue(replayed.duplicate)
        self.assertEqual(replayed.status, AgentWorkflowStatus.FAILED)
        self.assertEqual(replayed.event_id, result.event_id)
        replayed_trace = TaskRuntime(self.store).get_trace(planner_task_id)
        self.assertEqual(replayed_trace.task.status.value, "failed")
        self.assertEqual(
            tuple(item.event.event_id for item in replayed_trace.events
                  if item.event.event_type == "task.workflow_event_linked"),
            linked_ids_before_restart,
        )
        self.assertEqual(
            {node.metadata["planner_step_id"]: node.status.value
             for graph in replayed_trace.graphs for node in graph.nodes},
            {"compute": "failed", "verify": "queued"},
        )
        replayed_step = next(step for step in replayed.steps if step.step_id == "compute")
        self.assertEqual(replayed_step.status, "failed")
        self.assertEqual(replayed_step.execution_id, execution_id)
        self.assertEqual(replayed_step.task_id, task_id)
        self.assertEqual(
            tuple((item.operation_id, item.status.value, item.result_hash)
                  for item in self.store.list_operations(task_id=task_id)),
            operation_snapshot,
        )
        self.assertEqual(
            tuple(event.event_id for event in self.store.list_events(correlation_id=workflow_id)),
            workflow_event_ids,
        )
        self.assertEqual(
            tuple(event.event_id for event in self.store.list_events(correlation_id=execution_id)),
            execution_event_ids,
        )
        self.assertEqual(sum(
            event.event_type == "agent.execution_failed"
            for event in self.store.list_events(correlation_id=execution_id)
        ), 1)
        self.assertEqual(sum(
            event.event_type == "agent.workflow_failed"
            for event in self.store.list_events(correlation_id=workflow_id)
        ), 1)
        self.assertEqual(self.store.integrity_check(), ("ok",))
        self.assertEqual(self.store.foreign_key_check(), ())

    def test_active_agent_version_drift_after_approval_blocks_execution(self):
        proposal = self.planner.propose(self.request(request_id="version-drift-001"))
        self.planner.approve(proposal.proposal_id, approved_by="local_user")
        upgraded = self.factory.create_candidate(executor_spec(version="0.2.0"))
        with patch("origin.agents.factory.run_regression_suite", return_value=regression_success()):
            tested = self.factory.validate_candidate(upgraded.candidate_id)
        self.assertEqual(tested.status, CandidateStatus.TESTED)
        self.factory.approve_candidate(
            upgraded.candidate_id, approved_by="reviewer", note="Version 0.2.0 reviewed.",
        )
        self.factory.activate_candidate(upgraded.candidate_id, activated_by="operator")
        with self.assertRaisesRegex(AgentPlannerError, "changed after approval"):
            self.planner.execute_approved(proposal.proposal_id)
        workflow_events = self.store.list_events(correlation_id=proposal.plan["workflow_id"])
        proposal_events = self.store.list_events(correlation_id=proposal.proposal_id)
        self.assertFalse(any(event.event_type == "agent.workflow_started" for event in workflow_events))
        self.assertFalse(any(event.event_type == "agent.plan_execution_started" for event in proposal_events))

    def test_stale_active_version_cannot_be_approved(self):
        proposal = self.planner.propose(self.request(request_id="stale-approval-001"))
        upgraded = self.factory.create_candidate(executor_spec(version="0.2.0"))
        with patch("origin.agents.factory.run_regression_suite", return_value=regression_success()):
            tested = self.factory.validate_candidate(upgraded.candidate_id)
        self.assertEqual(tested.status, CandidateStatus.TESTED)
        self.factory.approve_candidate(
            upgraded.candidate_id, approved_by="reviewer", note="Version 0.2.0 reviewed.",
        )
        self.factory.activate_candidate(upgraded.candidate_id, activated_by="operator")
        with self.assertRaisesRegex(AgentPlannerError, "changed after proposal"):
            self.planner.approve(proposal.proposal_id, approved_by="local_user")

    def test_approval_and_execution_replay_are_idempotent(self):
        proposal = self.planner.propose(self.request())
        approved = self.planner.approve(proposal.proposal_id, approved_by="local_user")
        replayed_approval = self.planner.approve(proposal.proposal_id, approved_by="local_user")
        self.assertTrue(replayed_approval.duplicate)
        first = self.planner.execute_approved(proposal.proposal_id)
        second = self.planner.execute_approved(proposal.proposal_id)
        self.assertEqual(first.status, AgentWorkflowStatus.SUCCEEDED)
        self.assertTrue(second.duplicate)
        events = self.store.list_events(correlation_id=proposal.proposal_id)
        self.assertEqual(sum(event.event_type == "agent.plan_completed" for event in events), 1)

    def test_same_request_id_cannot_be_reused_for_changed_content(self):
        proposal = self.planner.propose(self.request())
        changed = self.request(inputs={"expression": "2+3"})
        with self.assertRaisesRegex(AgentPlannerError, "different immutable task content"):
            self.planner.propose(changed)
        self.assertEqual(self.planner.get_proposal(proposal.proposal_id).request_sha256, proposal.request_sha256)

    def test_blocked_proposal_does_not_create_or_activate_missing_verifier(self):
        isolated_root = self.root / "without-verifier"
        with SQLiteStore(":memory:") as isolated_store:
            isolated_factory = AgentFactory(isolated_root, isolated_store)
            candidate = isolated_factory.create_candidate(executor_spec("isolated-math-specialist"))
            with patch("origin.agents.factory.run_regression_suite", return_value=regression_success()):
                tested = isolated_factory.validate_candidate(candidate.candidate_id)
            self.assertEqual(tested.status, CandidateStatus.TESTED)
            isolated_factory.approve_candidate(
                candidate.candidate_id, approved_by="reviewer", note="Test only.",
            )
            isolated_factory.activate_candidate(candidate.candidate_id, activated_by="operator")
            isolated_planner = AgentPlanner(isolated_root, isolated_store, factory=isolated_factory)
            before = {item.candidate_id for item in isolated_factory.list_candidates()}
            proposal = isolated_planner.propose(self.request(request_id="missing-verifier-001"))
            after = {item.candidate_id for item in isolated_factory.list_candidates()}
            self.assertEqual(proposal.status, AgentPlanStatus.BLOCKED)
            self.assertIn("independent_verifier_pair", proposal.missing_capabilities)
            self.assertIn("math.verify_rational candidate", proposal.rationale)
            self.assertEqual(before, after)
            with self.assertRaises(AgentPlannerError):
                isolated_planner.approve(proposal.proposal_id, approved_by="local_user")

    def test_agent_with_incompatible_input_contract_is_rejected(self):
        isolated_root = self.root / "contract-mismatch"
        with SQLiteStore(":memory:") as isolated_store:
            isolated_factory = AgentFactory(isolated_root, isolated_store)
            spec = executor_spec("contract-mismatch")
            spec["input_contract"]["required"].append("mode")
            spec["input_contract"]["properties"]["mode"] = {"type": "string"}
            candidate = isolated_factory.create_candidate(spec)
            with patch("origin.agents.factory.run_regression_suite", return_value=regression_success()):
                tested = isolated_factory.validate_candidate(candidate.candidate_id)
            self.assertEqual(tested.status, CandidateStatus.TESTED)
            isolated_factory.approve_candidate(
                candidate.candidate_id, approved_by="reviewer", note="Test only.",
            )
            isolated_factory.activate_candidate(candidate.candidate_id, activated_by="operator")
            isolated_planner = AgentPlanner(isolated_root, isolated_store, factory=isolated_factory)
            proposal = isolated_planner.propose(
                self.request(request_id="contract-mismatch-001", requires_verification=False),
            )
            self.assertEqual(proposal.status, AgentPlanStatus.BLOCKED)
            self.assertIn("math.evaluate", proposal.missing_capabilities)
            self.assertTrue(any("missing required fields" in item["reason"].lower() for item in proposal.rejections))

    def test_rejected_plan_cannot_be_approved_or_executed(self):
        proposal = self.planner.propose(self.request())
        rejected = self.planner.reject(
            proposal.proposal_id, rejected_by="local_user", reason="Не запускать.",
        )
        self.assertEqual(rejected.status, AgentPlanStatus.REJECTED)
        with self.assertRaises(AgentPlannerError):
            self.planner.approve(proposal.proposal_id, approved_by="local_user")
        with self.assertRaises(AgentPlannerError):
            self.planner.execute_approved(proposal.proposal_id)

    def test_plan_can_be_cancelled_before_execution_but_not_while_running(self):
        proposal = self.planner.propose(self.request(request_id="cancel-proposal-001"))
        cancelled = self.planner.cancel(
            proposal.proposal_id, cancelled_by="local_user", reason="Не запускать сейчас.",
        )
        self.assertEqual(cancelled.status, AgentPlanStatus.CANCELLED)
        with self.assertRaises(AgentPlannerError):
            self.planner.approve(proposal.proposal_id, approved_by="local_user")
        with self.assertRaises(AgentPlannerError):
            self.planner.execute_approved(proposal.proposal_id)

        running = self.planner.propose(self.request(request_id="running-cancel-001"))
        self.planner.approve(running.proposal_id, approved_by="local_user")
        self.planner._publish(
            running.proposal_id, "agent.plan_execution_started", "execution-start",
            "test running state",
            {"proposal_id": running.proposal_id, "plan_sha256": running.plan_sha256, "status": "running"},
        )
        stop_pending = self.planner.cancel(
            running.proposal_id, cancelled_by="local_user", reason="Остановить.",
        )
        self.assertEqual(stop_pending.status, AgentPlanStatus.RUNNING)
        self.assertTrue(self.planner.stop_controller.is_stop_requested(running.plan["workflow_id"]))

    def test_interrupted_planner_scan_resumes_without_duplicate_events(self):
        request = self.request(request_id="resume-scan-001")

        with patch.object(
            self.planner, "_build_proposal",
            side_effect=RuntimeError("simulated planner interruption"),
        ):
            with self.assertRaisesRegex(RuntimeError, "simulated planner interruption"):
                self.planner.propose(request)
        proposal = self.planner.propose(request)
        events = self.store.list_events(correlation_id=proposal.proposal_id)
        self.assertEqual(proposal.status, AgentPlanStatus.PROPOSED)
        self.assertEqual(
            sum(event.event_type == "agent.plan_scan_started" for event in events), 1,
        )
        self.assertEqual(
            sum(event.event_type == "agent.plan_proposed" for event in events), 1,
        )

    def test_proposal_is_idempotent_for_same_request(self):
        request = self.request()
        first = self.planner.propose(request)
        before = self.store.list_events(correlation_id=first.proposal_id)
        second = self.planner.propose(request)
        after = self.store.list_events(correlation_id=first.proposal_id)
        self.assertEqual(first.proposal_id, second.proposal_id)
        self.assertTrue(second.duplicate)
        self.assertEqual(first.plan_sha256, second.plan_sha256)
        self.assertEqual(before, after)


def recipe_agent_spec(agent_id, capability_id, task_type, *, verifier=False):
    task_fields = {
        "equation": {
            "equation": {"type": "string", "maxLength": 2048},
            "declared_variables": {"type": "array", "maxItems": 1, "items": {"type": "string"}},
            "domain": {"type": "object", "additionalProperties": True},
        },
        "propositional_logic": {
            "formula": {"type": "string", "maxLength": 4096},
            "question": {"type": "string", "enum": ["satisfiable", "tautology", "entailment"]},
            "variables": {"type": "array", "maxItems": 128, "items": {"type": "string"}},
        },
        "horn_deduction": {
            "facts": {"type": "array", "maxItems": 4096, "items": {"type": "object", "additionalProperties": True}},
            "rules": {"type": "array", "maxItems": 256, "items": {"type": "object", "additionalProperties": True}},
            "goals": {"type": "array", "maxItems": 256, "items": {"type": "object", "additionalProperties": True}},
        },
        "graph_path": {
            "graph": {"type": "object", "additionalProperties": True},
            "source": {"type": "string", "maxLength": 128},
            "target": {"type": "string", "maxLength": 128},
            "constraints": {"type": "object", "additionalProperties": True},
        },
    }[task_type]
    input_properties = dict(task_fields)
    required = {
        "equation": ["equation"],
        "propositional_logic": ["formula"],
        "horn_deduction": ["facts", "rules"],
        "graph_path": ["graph", "source", "target"],
    }[task_type]
    output_properties = {
        "result": {"type": "object", "additionalProperties": True},
    }
    output_required = ["result"]
    if verifier:
        input_properties.update({
            "claimed_output": {"type": "object", "additionalProperties": True},
            "output_sha256": {"type": "string", "maxLength": 64},
        })
        required.extend(["claimed_output", "output_sha256"])
        output_properties = {
            "verdict": {"type": "string", "enum": ["passed", "failed", "inconclusive"]},
            "checked_output_sha256": {"type": "string", "maxLength": 64},
            "evidence": {"type": "string", "maxLength": 4096},
            "method_id": {"type": "string", "maxLength": 128},
        }
        output_required = list(output_properties)
    return {
        "format_version": "1.0.0",
        "agent_id": agent_id,
        "name": "Независимый verifier" if verifier else "Исполнитель reasoning",
        "version": "0.1.0",
        "description": "Typed reasoning workflow agent.",
        "purpose": "Выполнять строго ограниченную reasoning capability.",
        "autonomy_level": "A0",
        "memory_policy": {"mode": "none", "max_bytes": 0, "retention_seconds": 0},
        "capabilities": [{
            "capability_id": capability_id, "version": "0.1.0",
            "scope": ["typed_json_request"],
        }],
        "skill_refs": [],
        "input_contract": {
            "type": "object", "required": required, "properties": input_properties,
        },
        "output_contract": {
            "type": "object", "required": output_required, "properties": output_properties,
        },
        "budgets": {
            "max_operations": 2, "max_input_bytes": 65536, "max_output_bytes": 65536,
        },
    }


class AgentPlannerRecipeVerifierTests(unittest.TestCase):
    SCENARIOS = [
        ("equation", {"equation": "2*x+3=7"}, "math.solve_equation", "math.verify_equation"),
        ("propositional_logic", {"formula": "p -> q", "question": "tautology"}, "logic.propositional", "logic.verify_propositional"),
        ("horn_deduction", {
            "facts": [
                {"predicate": "parent", "arguments": ["ann", "bob"]},
                {"predicate": "parent", "arguments": ["carol", "dana"]},
                {"predicate": "unrelated", "arguments": ["eve"]},
            ],
            "rules": [{
                "rule_id": "r1",
                "premises": [{"predicate": "parent", "arguments": ["?x", "?y"]}],
                "conclusion": {"predicate": "known_parent", "arguments": ["?x", "?y"]},
            }],
        }, "logic.horn_deduction", "logic.verify_horn"),
        ("graph_path", {
            "graph": {
                "nodes": ["a", "b", "c", "d"],
                "edges": [
                    {"edge_id": "ab", "source": "a", "target": "b", "weight": 5},
                    {"edge_id": "ac", "source": "a", "target": "c", "weight": 1},
                    {"edge_id": "ca", "source": "c", "target": "a", "weight": 0},
                    {"edge_id": "cb", "source": "c", "target": "b", "weight": 1},
                    {"edge_id": "bd", "source": "b", "target": "d", "weight": 100},
                ],
                "directed": True,
            },
            "source": "a", "target": "d",
        }, "graph.shortest_path", "graph.verify_shortest_path"),
    ]

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = SQLiteStore(":memory:")
        self.factory = AgentFactory(self.root, self.store)
        self.planner = AgentPlanner(self.root, self.store, factory=self.factory)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def activate(self, spec):
        candidate = self.factory.create_candidate(spec)
        with patch("origin.agents.factory.run_regression_suite", return_value=regression_success()):
            tested = self.factory.validate_candidate(candidate.candidate_id)
        self.assertEqual(tested.status, CandidateStatus.TESTED)
        self.factory.approve_candidate(candidate.candidate_id, approved_by="reviewer", note="Test candidate.")
        self.factory.activate_candidate(candidate.candidate_id, activated_by="operator")

    def test_all_four_recipe_workflows_use_distinct_verifier_agents(self):
        for task_type, inputs, executor_capability, verifier_capability in self.SCENARIOS:
            with self.subTest(task_type=task_type):
                self.activate(recipe_agent_spec(
                    f"{task_type}-executor", executor_capability, task_type,
                ))
                self.activate(recipe_agent_spec(
                    f"{task_type}-verifier", verifier_capability, task_type, verifier=True,
                ))
                proposal = self.planner.propose({
                    "request_id": f"recipe-{task_type}-001",
                    "task_type": task_type,
                    "title": f"Проверка {task_type}",
                    "inputs": inputs,
                })
                self.assertEqual(proposal.status, AgentPlanStatus.PROPOSED)
                self.assertEqual([step["role"] for step in proposal.plan["steps"]], ["executor", "verifier"])
                self.assertTrue(proposal.plan["steps"][0]["requires_verification"])
                self.assertEqual(proposal.plan["steps"][1]["verifies"], "reason")
                self.assertEqual(len(proposal.plan["agent_pins"]), 2)
                self.assertEqual(
                    {item["agent_id"] for item in proposal.selections},
                    {f"{task_type}-executor", f"{task_type}-verifier"},
                )
                self.assertFalse(any(
                    event.event_type == "agent.workflow_started"
                    for event in self.store.list_events(correlation_id=proposal.plan["workflow_id"])
                ))
                self.planner.approve(proposal.proposal_id, approved_by="local_user", note="Разрешаю тест.")
                result = self.planner.execute_approved(proposal.proposal_id)
                self.assertEqual(result.status, AgentWorkflowStatus.SUCCEEDED)
                executor_result = next(step for step in result.steps if step.step_id == "reason")
                verifier_result = next(step for step in result.steps if step.step_id == "verify")
                self.assertTrue(executor_result.verification_independent)
                self.assertEqual(executor_result.verification_status, "passed")
                self.assertEqual(verifier_result.role, "verifier")
                self.assertEqual(verifier_result.status, "succeeded")
                self.assertTrue(any(
                    event.event_type == "agent.workflow_verification_completed"
                    for event in self.store.list_events(correlation_id=proposal.plan["workflow_id"])
                ))
                if task_type == "propositional_logic":
                    task_id = executor_result.task_id
                    manager = HypothesisManager(TaskRuntime(self.store))
                    branches = manager.list_branches(task_id)
                    logic_branches = [
                        item for item in branches if item.branch_id.startswith("br_logic_")
                        and not item.branch_id.startswith("br_logic_limit_")
                    ]
                    self.assertEqual(len(logic_branches), 4)
                    self.assertEqual(
                        sorted(item.status for item in logic_branches),
                        ["rejected", "supported", "supported", "supported"],
                    )
                    self.assertTrue(all(len(item.evidence_ids) == 1 for item in logic_branches))
                    evidence_events = [
                        event for event in self.store.list_events(task_id=task_id)
                        if event.event_type == "reasoning.branch_evidence_recorded"
                    ]
                    self.assertEqual(len(evidence_events), 4)
                    counterexample = next(
                        event for event in evidence_events
                        if event.payload["evidence"]["formula_value"] is False
                    )
                    self.assertEqual(
                        counterexample.payload["evidence"]["reason"],
                        "контрпример: формула ложна при данном назначении",
                    )
                    trace = TaskRuntime(self.store).get_trace(task_id)
                    self.assertTrue(any(
                        item.subject_type == "reasoning_branch_evidence"
                        for item in trace.provenance
                    ))
                elif task_type == "graph_path":
                    task_id = executor_result.task_id
                    manager = HypothesisManager(TaskRuntime(self.store))
                    graph_branches = [
                        item for item in manager.list_branches(task_id)
                        if item.branch_id.startswith("br_graph_")
                        and "_limit_" not in item.branch_id
                    ]
                    self.assertGreaterEqual(len(graph_branches), 3)
                    self.assertIn("supported", {item.status for item in graph_branches})
                    self.assertIn("pruned", {item.status for item in graph_branches})
                    evidence_events = [
                        event for event in self.store.list_events(task_id=task_id)
                        if event.event_type == "reasoning.branch_evidence_recorded"
                        and event.payload["evidence"].get("kind") == "graph_route_decision"
                    ]
                    self.assertEqual(len(evidence_events), len(graph_branches))
                    recorded_decisions = {
                        event.payload["evidence"]["trace_record"]["decision"]
                        for event in evidence_events
                    }
                    self.assertTrue({"queued", "pruned", "stale"}.issubset(recorded_decisions))
                    self.assertTrue(all(
                        event.provenance_ids for event in evidence_events
                    ))
                elif task_type == "horn_deduction":
                    task_id = executor_result.task_id
                    manager = HypothesisManager(TaskRuntime(self.store))
                    horn_branches = [
                        item for item in manager.list_branches(task_id)
                        if item.branch_id.startswith("br_horn_")
                        and "_limit_" not in item.branch_id
                    ]
                    self.assertGreater(len(horn_branches), 0)
                    self.assertIn("supported", {item.status for item in horn_branches})
                    self.assertIn("pruned", {item.status for item in horn_branches})
                    evidence_events = [
                        event for event in self.store.list_events(task_id=task_id)
                        if event.event_type == "reasoning.branch_evidence_recorded"
                        and event.payload["evidence"].get("kind") == "horn_rule_match"
                    ]
                    self.assertEqual(len(evidence_events), len(horn_branches))
                    matched_values = {
                        event.payload["evidence"]["trace_record"]["matched"]
                        for event in evidence_events
                    }
                    self.assertEqual(matched_values, {True, False})
                    self.assertTrue(all(event.provenance_ids for event in evidence_events))

    def _run_algorithmic_recipe(self, task_type, suffix):
        scenario = next(item for item in self.SCENARIOS if item[0] == task_type)
        _, inputs, executor_capability, verifier_capability = scenario
        self.activate(recipe_agent_spec(
            f"{task_type}-{suffix}-executor", executor_capability, task_type,
        ))
        self.activate(recipe_agent_spec(
            f"{task_type}-{suffix}-verifier", verifier_capability, task_type, verifier=True,
        ))
        proposal = self.planner.propose({
            "request_id": f"{suffix}-{task_type}-001",
            "task_type": task_type,
            "title": f"Fault-injection: {task_type}",
            "inputs": inputs,
        })
        self.assertEqual(proposal.status, AgentPlanStatus.PROPOSED)
        self.planner.approve(proposal.proposal_id, approved_by="local_user")
        result = self.planner.execute_approved(proposal.proposal_id)
        self.assertEqual(result.status, AgentWorkflowStatus.SUCCEEDED)
        executor = next(step for step in result.steps if step.step_id == "reason")
        return proposal.plan["workflow_id"], executor.task_id

    @staticmethod
    def _replace_event_payload(store, event, payload):
        from dataclasses import replace
        with store.transaction():
            store._connection.execute(
                "UPDATE events SET record_json = ? WHERE event_id = ?",
                (replace(event, payload=payload).to_json(), event.event_id),
            )

    @staticmethod
    def _replace_event_provenance_ids(store, event, provenance_ids):
        from dataclasses import replace
        with store.transaction():
            store._connection.execute(
                "UPDATE events SET record_json = ? WHERE event_id = ?",
                (replace(event, provenance_ids=tuple(provenance_ids)).to_json(), event.event_id),
            )

    def test_reconciliation_rejects_missing_verifier_provenance(self):
        workflow_id = "missing-verifier-provenance"
        self._publish_reconciliation_fixture(workflow_id)
        with self.assertRaisesRegex(AgentWorkflowError, "no independent verifier provenance"):
            self.planner.coordinator._reconcile_workflow_hypotheses(
                workflow_id, on_event=None,
            )

    def test_reconciliation_rejects_verifier_event_without_provenance_link(self):
        workflow_id, task_id = self._run_algorithmic_recipe(
            "graph_path", "verifier-event-provenance-link",
        )
        verification_event = next(
            event for event in self.store.list_events(correlation_id=workflow_id)
            if event.event_type == "agent.workflow_verification_completed"
        )
        self.assertTrue(verification_event.provenance_ids)
        self._replace_event_provenance_ids(self.store, verification_event, ())

        manager = HypothesisManager(TaskRuntime(self.store))
        branches_before = tuple(sorted(
            (item.branch_id, item.status) for item in manager.list_branches(task_id)
        ))
        evidence_before = tuple(sorted(
            event.payload["evidence_id"]
            for event in self.store.list_events(task_id=task_id)
            if event.event_type == "reasoning.branch_evidence_recorded"
        ))
        with self.assertRaisesRegex(
            AgentWorkflowError, "does not reference its independent verifier provenance",
        ):
            self.planner.coordinator._reconcile_workflow_hypotheses(
                workflow_id, on_event=None,
            )
        self.assertEqual(
            tuple(sorted((item.branch_id, item.status) for item in manager.list_branches(task_id))),
            branches_before,
        )
        self.assertEqual(
            tuple(sorted(
                event.payload["evidence_id"]
                for event in self.store.list_events(task_id=task_id)
                if event.event_type == "reasoning.branch_evidence_recorded"
            )),
            evidence_before,
        )

    def test_pending_algorithmic_trace_validates_all_rows_before_branch_evidence_writes(self):
        cases = (
            ("graph_path", "route_trace", "decision", "invalid-late-decision",
             "graph_route_decision", "br_graph_", "Unknown graph route decision"),
            ("horn_deduction", "rule_match_trace", "matched", "not-a-boolean",
             "horn_rule_match", "br_horn_", "matched flag is malformed"),
        )
        for task_type, trace_key, field, invalid, evidence_kind, branch_prefix, expected_error in cases:
            with self.subTest(task_type=task_type):
                workflow_id, task_id = self._run_algorithmic_recipe(
                    task_type, f"pending-malformed-late-{task_type}",
                )
                executor_event = next(
                    event for event in self.store.list_events(correlation_id=workflow_id)
                    if event.event_type == "agent.workflow_step_completed"
                    and event.payload.get("role") == "executor"
                )
                output = dict(executor_event.payload["output"])
                artifact = dict(output["result"])
                original = dict(artifact[trace_key][0])
                first = dict(original)
                first["sequence"] = 1
                first["reason"] = "late-row-preflight-regression"
                second = dict(original)
                second["sequence"] = 2
                second[field] = invalid
                artifact[trace_key] = [first, second]
                artifact[f"{trace_key}_total_count"] = 2
                artifact[f"{trace_key}_omitted_count"] = 0
                output["result"] = artifact
                payload = dict(executor_event.payload)
                payload["output"] = output
                payload["output_sha256"] = _digest(output)
                self._replace_event_payload(self.store, executor_event, payload)
                refreshed_event = next(
                    event for event in self.store.list_events(correlation_id=workflow_id)
                    if event.event_id == executor_event.event_id
                )

                evidence_before = tuple(sorted(
                    event.payload["evidence_id"]
                    for event in self.store.list_events(task_id=task_id)
                    if event.event_type == "reasoning.branch_evidence_recorded"
                    and event.payload["evidence"].get("kind") == evidence_kind
                ))
                branches_before = tuple(sorted(
                    (item.branch_id, item.status)
                    for item in HypothesisManager(TaskRuntime(self.store)).list_branches(task_id)
                    if item.branch_id.startswith(branch_prefix)
                ))
                with self.assertRaisesRegex(AgentWorkflowError, expected_error):
                    self.planner.coordinator._sync_nontruth_table_branches(
                        workflow_id, "reason", task_id, refreshed_event, artifact,
                        verdict="pending", on_event=None,
                    )
                evidence_after = tuple(sorted(
                    event.payload["evidence_id"]
                    for event in self.store.list_events(task_id=task_id)
                    if event.event_type == "reasoning.branch_evidence_recorded"
                    and event.payload["evidence"].get("kind") == evidence_kind
                ))
                branches_after = tuple(sorted(
                    (item.branch_id, item.status)
                    for item in HypothesisManager(TaskRuntime(self.store)).list_branches(task_id)
                    if item.branch_id.startswith(branch_prefix)
                ))
                self.assertEqual(evidence_after, evidence_before)
                self.assertEqual(branches_after, branches_before)

    def test_algorithmic_reconciliation_rejects_artifact_hash_and_malformed_trace(self):
        cases = (
            ("graph_path", "route_trace", "hash"),
            ("graph_path", "route_trace", "shape"),
            ("horn_deduction", "rule_match_trace", "hash"),
            ("horn_deduction", "rule_match_trace", "shape"),
        )
        for task_type, trace_key, corruption in cases:
            with self.subTest(task_type=task_type, corruption=corruption):
                workflow_id, task_id = self._run_algorithmic_recipe(
                    task_type, f"tamper-{task_type}-{corruption}",
                )
                executor_event = next(
                    event for event in self.store.list_events(correlation_id=workflow_id)
                    if event.event_type == "agent.workflow_step_completed"
                    and event.payload.get("role") == "executor"
                )
                output = dict(executor_event.payload["output"])
                artifact = dict(output["result"])
                trace = [dict(item) for item in artifact[trace_key]]
                if corruption == "hash":
                    # Keep the trace structurally valid so preflight reaches the
                    # independent executor-output hash integrity check.
                    trace[0]["reason"] = "tampered without updating the executor hash"
                    expected_error = "does not match executor output SHA-256"
                else:
                    if task_type == "graph_path":
                        trace[0]["decision"] = "not-a-graph-decision"
                        expected_error = "Unknown graph route decision"
                    else:
                        trace[0]["matched"] = "not-a-boolean"
                        expected_error = "matched flag is malformed"
                artifact[trace_key] = trace
                output["result"] = artifact
                payload = dict(executor_event.payload)
                payload["output"] = output
                if corruption == "shape":
                    output_hash = hashlib.sha256(json.dumps(
                        output, ensure_ascii=False, sort_keys=True,
                        separators=(",", ":"), allow_nan=False,
                        default=lambda value: dict(value) if hasattr(value, "items") else value,
                    ).encode("utf-8")).hexdigest()
                    payload["output_sha256"] = output_hash
                    verifier_event = next(
                        event for event in self.store.list_events(correlation_id=workflow_id)
                        if event.event_type == "agent.workflow_verification_completed"
                    )
                    verifier_payload = dict(verifier_event.payload)
                    verifier_payload["checked_output_sha256"] = output_hash
                    self._replace_event_payload(self.store, verifier_event, verifier_payload)
                self._replace_event_payload(self.store, executor_event, payload)

                manager = HypothesisManager(TaskRuntime(self.store))
                branches_before = tuple(sorted(
                    (item.branch_id, item.status)
                    for item in manager.list_branches(task_id)
                    if item.branch_id.startswith("br_graph_") or item.branch_id.startswith("br_horn_")
                ))
                evidence_before = tuple(sorted(
                    event.payload["evidence_id"]
                    for event in self.store.list_events(task_id=task_id)
                    if event.event_type == "reasoning.branch_evidence_recorded"
                    and event.payload["evidence"].get("kind") in {
                        "graph_route_decision", "horn_rule_match",
                    }
                ))
                with self.assertRaisesRegex(AgentWorkflowError, expected_error):
                    self.planner.coordinator._reconcile_workflow_hypotheses(
                        workflow_id, on_event=None,
                    )
                branches_after = tuple(sorted(
                    (item.branch_id, item.status)
                    for item in manager.list_branches(task_id)
                    if item.branch_id.startswith("br_graph_") or item.branch_id.startswith("br_horn_")
                ))
                evidence_after = tuple(sorted(
                    event.payload["evidence_id"]
                    for event in self.store.list_events(task_id=task_id)
                    if event.event_type == "reasoning.branch_evidence_recorded"
                    and event.payload["evidence"].get("kind") in {
                        "graph_route_decision", "horn_rule_match",
                    }
                ))
                self.assertEqual(branches_after, branches_before)
                self.assertEqual(evidence_after, evidence_before)
    def test_algorithmic_reconciliation_rejects_trace_record_over_byte_budget(self):
        workflow_id, _task_id = self._run_algorithmic_recipe(
            "graph_path", "oversized-trace-record",
        )
        executor_event = next(
            event for event in self.store.list_events(correlation_id=workflow_id)
            if event.event_type == "agent.workflow_step_completed"
            and event.payload.get("role") == "executor"
        )
        output = dict(executor_event.payload["output"])
        artifact = dict(output["result"])
        trace = [dict(item) for item in artifact["route_trace"]]
        trace[0]["reason"] = "x" * 5000
        artifact["route_trace"] = trace
        output["result"] = artifact
        output_hash = _digest(output)

        executor_payload = dict(executor_event.payload)
        executor_payload["output"] = output
        executor_payload["output_sha256"] = output_hash
        self._replace_event_payload(self.store, executor_event, executor_payload)

        verifier_event = next(
            event for event in self.store.list_events(correlation_id=workflow_id)
            if event.event_type == "agent.workflow_verification_completed"
        )
        verifier_payload = dict(verifier_event.payload)
        verifier_payload["checked_output_sha256"] = output_hash
        self._replace_event_payload(self.store, verifier_event, verifier_payload)

        with self.assertRaisesRegex(AgentWorkflowError, "trace record exceeds 4096 bytes"):
            self.planner.coordinator._reconcile_workflow_hypotheses(
                workflow_id, on_event=None,
            )

    def test_algorithmic_reconciliation_rejects_aggregate_trace_over_byte_budget_without_side_effects(self):
        workflow_id, task_id = self._run_algorithmic_recipe(
            "graph_path", "aggregate-trace-overflow",
        )
        executor_event = next(
            event for event in self.store.list_events(correlation_id=workflow_id)
            if event.event_type == "agent.workflow_step_completed"
            and event.payload.get("role") == "executor"
        )
        output = dict(executor_event.payload["output"])
        artifact = dict(output["result"])
        original_trace = [dict(item) for item in artifact["route_trace"]]
        self.assertTrue(original_trace)

        # Keep every individual record under 4 KiB, but make the family exceed 64 KiB.
        trace = []
        for sequence in range(1, 21):
            record = dict(original_trace[0])
            record["sequence"] = sequence
            record["reason"] = "x" * 3300
            encoded = json.dumps(
                record, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False,
            ).encode("utf-8")
            self.assertLessEqual(len(encoded), 4096)
            trace.append(record)
        aggregate_bytes = sum(len(json.dumps(
            record, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")) for record in trace)
        self.assertGreater(aggregate_bytes, 65_536)

        artifact["route_trace"] = trace
        artifact["route_trace_total_count"] = len(trace)
        artifact["route_trace_omitted_count"] = 0
        output["result"] = artifact
        output_hash = _digest(output)
        executor_payload = dict(executor_event.payload)
        executor_payload["output"] = output
        executor_payload["output_sha256"] = output_hash
        self._replace_event_payload(self.store, executor_event, executor_payload)

        verifier_event = next(
            event for event in self.store.list_events(correlation_id=workflow_id)
            if event.event_type == "agent.workflow_verification_completed"
        )
        verifier_payload = dict(verifier_event.payload)
        verifier_payload["checked_output_sha256"] = output_hash
        self._replace_event_payload(self.store, verifier_event, verifier_payload)

        evidence_before = [
            event.payload["evidence_id"] for event in self.store.list_events(task_id=task_id)
            if event.event_type == "reasoning.branch_evidence_recorded"
            and event.payload["evidence"].get("kind") == "graph_route_decision"
        ]
        branches_before = {
            item.branch_id: item.status for item in HypothesisManager(TaskRuntime(self.store)).list_branches(task_id)
            if item.branch_id.startswith("br_graph_")
        }
        with self.assertRaisesRegex(AgentWorkflowError, "trace total exceeds 65536 bytes"):
            self.planner.coordinator._reconcile_workflow_hypotheses(
                workflow_id, on_event=None,
            )
        evidence_after = [
            event.payload["evidence_id"] for event in self.store.list_events(task_id=task_id)
            if event.event_type == "reasoning.branch_evidence_recorded"
            and event.payload["evidence"].get("kind") == "graph_route_decision"
        ]
        branches_after = {
            item.branch_id: item.status for item in HypothesisManager(TaskRuntime(self.store)).list_branches(task_id)
            if item.branch_id.startswith("br_graph_")
        }
        self.assertEqual(evidence_after, evidence_before)
        self.assertEqual(branches_after, branches_before)

    def test_horn_trace_record_and_aggregate_byte_budgets_fail_closed_without_side_effects(self):
        cases = (
            ("record", "rule_match_trace", "rule_match_trace_total_count", "rule_match_trace_omitted_count", 1),
            ("aggregate", "rule_match_trace", "rule_match_trace_total_count", "rule_match_trace_omitted_count", 20),
        )
        for corruption, trace_key, total_key, omitted_key, record_count in cases:
            with self.subTest(corruption=corruption):
                workflow_id, task_id = self._run_algorithmic_recipe(
                    "horn_deduction", f"horn-{corruption}-trace-byte-overflow",
                )
                executor_event = next(
                    event for event in self.store.list_events(correlation_id=workflow_id)
                    if event.event_type == "agent.workflow_step_completed"
                    and event.payload.get("role") == "executor"
                )
                output = dict(executor_event.payload["output"])
                artifact = dict(output["result"])
                original_trace = [dict(item) for item in artifact[trace_key]]
                self.assertTrue(original_trace)
                trace = []
                for sequence in range(1, record_count + 1):
                    def thaw(value):
                        if hasattr(value, "items"):
                            return {key: thaw(item) for key, item in value.items()}
                        if isinstance(value, (list, tuple)):
                            return [thaw(item) for item in value]
                        return value

                    # Artifact records are immutable and may contain nested mappingproxy values.
                    record = thaw(original_trace[0])
                    record["sequence"] = sequence
                    record["reason"] = "x" * (5000 if corruption == "record" else 3300)
                    encoded = json.dumps(
                        record, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False,
                    ).encode("utf-8")
                    if corruption == "record":
                        self.assertGreater(len(encoded), 4096)
                    else:
                        self.assertLessEqual(len(encoded), 4096)
                    trace.append(record)
                if corruption == "aggregate":
                    aggregate_bytes = sum(len(json.dumps(
                        record, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False,
                    ).encode("utf-8")) for record in trace)
                    self.assertGreater(aggregate_bytes, 65_536)
                artifact[trace_key] = trace
                artifact[total_key] = len(trace)
                artifact[omitted_key] = 0
                output["result"] = artifact
                output_hash = _digest(output)
                executor_payload = dict(executor_event.payload)
                executor_payload["output"] = output
                executor_payload["output_sha256"] = output_hash
                self._replace_event_payload(self.store, executor_event, executor_payload)
                verifier_event = next(
                    event for event in self.store.list_events(correlation_id=workflow_id)
                    if event.event_type == "agent.workflow_verification_completed"
                )
                verifier_payload = dict(verifier_event.payload)
                verifier_payload["checked_output_sha256"] = output_hash
                self._replace_event_payload(self.store, verifier_event, verifier_payload)

                evidence_before = tuple(sorted(
                    event.payload["evidence_id"] for event in self.store.list_events(task_id=task_id)
                    if event.event_type == "reasoning.branch_evidence_recorded"
                    and event.payload["evidence"].get("kind") == "horn_rule_match"
                ))
                branches_before = tuple(sorted(
                    (item.branch_id, item.status)
                    for item in HypothesisManager(TaskRuntime(self.store)).list_branches(task_id)
                    if item.branch_id.startswith("br_horn_")
                ))
                expected_error = (
                    "horn branch trace record exceeds 4096 bytes"
                    if corruption == "record"
                    else "horn branch trace total exceeds 65536 bytes"
                )
                with self.assertRaisesRegex(AgentWorkflowError, expected_error):
                    self.planner.coordinator._reconcile_workflow_hypotheses(
                        workflow_id, on_event=None,
                    )
                evidence_after = tuple(sorted(
                    event.payload["evidence_id"] for event in self.store.list_events(task_id=task_id)
                    if event.event_type == "reasoning.branch_evidence_recorded"
                    and event.payload["evidence"].get("kind") == "horn_rule_match"
                ))
                branches_after = tuple(sorted(
                    (item.branch_id, item.status)
                    for item in HypothesisManager(TaskRuntime(self.store)).list_branches(task_id)
                    if item.branch_id.startswith("br_horn_")
                ))
                self.assertEqual(evidence_after, evidence_before)
                self.assertEqual(branches_after, branches_before)
    def test_partial_algorithmic_reconciliation_is_idempotent_after_retry(self):
        workflow_id, task_id = self._run_algorithmic_recipe("graph_path", "partial-replay")
        evidence_kind = "graph_route_decision"
        before = [
            event.payload["evidence_id"] for event in self.store.list_events(task_id=task_id)
            if event.event_type == "reasoning.branch_evidence_recorded"
            and event.payload["evidence"].get("kind") == evidence_kind
        ]
        self.assertTrue(before)
        original = HypothesisManager.record_branch_evidence
        calls = {"count": 0}

        def fail_after_first_record(manager, *args, **kwargs):
            calls["count"] += 1
            if calls["count"] == 2:
                raise RuntimeError("injected failure during partial reconciliation")
            return original(manager, *args, **kwargs)

        with patch.object(HypothesisManager, "record_branch_evidence", fail_after_first_record):
            with self.assertRaisesRegex(RuntimeError, "injected failure"):
                self.planner.coordinator._reconcile_workflow_hypotheses(
                    workflow_id, on_event=None,
                )
        self.planner.coordinator._reconcile_workflow_hypotheses(
            workflow_id, on_event=None,
        )
        after = [
            event.payload["evidence_id"] for event in self.store.list_events(task_id=task_id)
            if event.event_type == "reasoning.branch_evidence_recorded"
            and event.payload["evidence"].get("kind") == evidence_kind
        ]
        self.assertEqual(sorted(after), sorted(before))
        self.assertEqual(len(after), len(set(after)))

    def test_graph_horn_branch_evidence_survives_sqlite_reopen_and_replay(self):
        database_path = self.root / "origin-replay.sqlite3"
        self.store.close()
        self.store = SQLiteStore(database_path)
        self.factory = AgentFactory(self.root, self.store)
        self.planner = AgentPlanner(self.root, self.store, factory=self.factory)

        for task_type, inputs, executor_capability, verifier_capability in self.SCENARIOS:
            if task_type not in {"graph_path", "horn_deduction"}:
                continue
            with self.subTest(task_type=task_type):
                self.activate(recipe_agent_spec(
                    f"{task_type}-reopen-executor", executor_capability, task_type,
                ))
                self.activate(recipe_agent_spec(
                    f"{task_type}-reopen-verifier", verifier_capability, task_type, verifier=True,
                ))
                proposal = self.planner.propose({
                    "request_id": f"reopen-replay-{task_type}-001",
                    "task_type": task_type,
                    "title": f"Проверка восстановления SQLite: {task_type}",
                    "inputs": inputs,
                })
                self.assertEqual(proposal.status, AgentPlanStatus.PROPOSED)
                self.planner.approve(proposal.proposal_id, approved_by="local_user")
                result = self.planner.execute_approved(proposal.proposal_id)
                self.assertEqual(result.status, AgentWorkflowStatus.SUCCEEDED)
                executor_result = next(step for step in result.steps if step.step_id == "reason")
                task_id = executor_result.task_id
                self.assertIsNotNone(task_id)

                evidence_kind = "graph_route_decision" if task_type == "graph_path" else "horn_rule_match"
                evidence_before = [
                    event for event in self.store.list_events(task_id=task_id)
                    if event.event_type == "reasoning.branch_evidence_recorded"
                    and event.payload["evidence"].get("kind") == evidence_kind
                ]
                self.assertTrue(evidence_before)
                manager = HypothesisManager(TaskRuntime(self.store))
                prefix = "br_graph_" if task_type == "graph_path" else "br_horn_"
                branches_before = {
                    item.branch_id: item.status for item in manager.list_branches(task_id)
                    if item.branch_id.startswith(prefix)
                }
                self.assertTrue(branches_before)

                workflow_id = proposal.plan["workflow_id"]
                self.store.close()
                self.store = SQLiteStore(database_path)
                self.factory = AgentFactory(self.root, self.store)
                self.planner = AgentPlanner(self.root, self.store, factory=self.factory)
                self.assertEqual(self.store.integrity_check(), ("ok",))
                self.assertEqual(self.store.foreign_key_check(), ())
                self.planner.coordinator._reconcile_workflow_hypotheses(
                    workflow_id, on_event=None,
                )
                self.planner.coordinator._reconcile_workflow_hypotheses(
                    workflow_id, on_event=None,
                )

                evidence_after = [
                    event for event in self.store.list_events(task_id=task_id)
                    if event.event_type == "reasoning.branch_evidence_recorded"
                    and event.payload["evidence"].get("kind") == evidence_kind
                ]
                branches_after = {
                    item.branch_id: item.status
                    for item in HypothesisManager(TaskRuntime(self.store)).list_branches(task_id)
                    if item.branch_id.startswith(prefix)
                }
                self.assertEqual(
                    sorted(event.payload["evidence_id"] for event in evidence_after),
                    sorted(event.payload["evidence_id"] for event in evidence_before),
                )
                self.assertEqual(len(evidence_after), len(evidence_before))
                self.assertEqual(branches_after, branches_before)

    def test_workflow_replay_rejects_conflicting_terminal_events(self):
        task_type, inputs, executor_capability, verifier_capability = next(
            item for item in self.SCENARIOS if item[0] == "graph_path"
        )
        self.activate(recipe_agent_spec(
            "conflicting-terminal-graph-executor", executor_capability, task_type,
        ))
        self.activate(recipe_agent_spec(
            "conflicting-terminal-graph-verifier", verifier_capability, task_type, verifier=True,
        ))
        proposal = self.planner.propose({
            "request_id": "conflicting-terminal-workflow-001",
            "task_type": task_type,
            "title": "Проверка противоречивой terminal history",
            "inputs": inputs,
        })
        self.planner.approve(proposal.proposal_id, approved_by="local_user")
        result = self.planner.execute_approved(proposal.proposal_id)
        self.assertEqual(result.status, AgentWorkflowStatus.SUCCEEDED)
        workflow_id = proposal.plan["workflow_id"]
        self.planner.coordinator._publish(
            workflow_id,
            "agent.workflow_failed",
            "contradictory-terminal-workflow",
            "Injected contradictory workflow terminal event.",
            {
                "workflow_id": workflow_id,
                "plan_sha256": proposal.plan_sha256,
                "title": proposal.plan["title"],
                "status": "failed",
                "failed_step_id": "reason",
                "error": "Injected conflicting terminal history.",
            },
        )
        events_before = tuple(
            event.event_id for event in self.store.list_events(correlation_id=workflow_id)
        )
        task_id = next(step.task_id for step in result.steps if step.step_id == "reason")
        manager = HypothesisManager(TaskRuntime(self.store))
        branches_before = tuple(sorted(
            (item.branch_id, item.status) for item in manager.list_branches(task_id)
        ))
        evidence_before = tuple(sorted(
            event.payload["evidence_id"]
            for event in self.store.list_events(task_id=task_id)
            if event.event_type == "reasoning.branch_evidence_recorded"
        ))

        with self.assertRaisesRegex(AgentWorkflowError, "Multiple terminal workflow events"):
            self.planner.execute_approved(proposal.proposal_id)

        self.assertEqual(
            tuple(event.event_id for event in self.store.list_events(correlation_id=workflow_id)),
            events_before,
        )
        self.assertEqual(
            tuple(sorted((item.branch_id, item.status) for item in manager.list_branches(task_id))),
            branches_before,
        )
        self.assertEqual(
            tuple(sorted(
                event.payload["evidence_id"]
                for event in self.store.list_events(task_id=task_id)
                if event.event_type == "reasoning.branch_evidence_recorded"
            )),
            evidence_before,
        )
        self.assertEqual(self.store.integrity_check(), ("ok",))
        self.assertEqual(self.store.foreign_key_check(), ())

    def test_reconciliation_rejects_contradictory_terminal_verifier_events(self):
        workflow_id = "contradictory-terminal-verifier-history"
        self._publish_reconciliation_fixture(workflow_id)
        completed = next(
            item for item in self.store.list_events(correlation_id=workflow_id)
            if item.event_type == "agent.workflow_verification_completed"
        )
        contradictory = dict(completed.payload)
        contradictory["verdict"] = "failed"
        contradictory["verification_status"] = "failed"
        self.planner.coordinator._publish(
            workflow_id, "agent.workflow_verification_failed", "reason-contradictory",
            "contradictory verifier completion fixture", contradictory,
            task_id=completed.task_id,
        )
        with self.assertRaisesRegex(AgentWorkflowError, "Multiple terminal verifier events"):
            self.planner.coordinator._reconcile_workflow_hypotheses(
                workflow_id, on_event=None,
            )

    def test_trace_limit_omissions_create_durable_inconclusive_branches(self):
        cases = ("graph_path", "horn_deduction")
        for task_type in cases:
            with self.subTest(task_type=task_type):
                suffix = f"trace-limit-{task_type}"
                if task_type == "graph_path":
                    # 129 frontier decisions are sufficient to exercise the 128-record cap.
                    leaves = [f"n{index}" for index in range(129)]
                    inputs = {
                        "graph": {
                            "nodes": ["s", "t", *leaves],
                            "edges": [
                                {
                                    "edge_id": f"e{index}",
                                    "source": "s",
                                    "target": leaf,
                                    "weight": 1,
                                }
                                for index, leaf in enumerate(leaves)
                            ],
                            "directed": True,
                        },
                        "source": "s",
                        "target": "t",
                    }
                else:
                    # The first two premises match all nine facts (9 + 81
                    # recursive attempts); the third premise mismatches all facts
                    # for every partial binding (729 more attempts). This yields
                    # 819 real attempts without derivations or a large output.
                    inputs = {
                        "facts": [
                            {"predicate": "p", "arguments": [f"x{index}"]}
                            for index in range(9)
                        ],
                        "rules": [{
                            "rule_id": "r",
                            "premises": [
                                {"predicate": "p", "arguments": ["?x"]},
                                {"predicate": "p", "arguments": ["?y"]},
                                {"predicate": "q", "arguments": ["?x"]},
                            ],
                            "conclusion": {"predicate": "z", "arguments": ["?x"]},
                        }],
                    }

                executor_capability = (
                    "graph.shortest_path" if task_type == "graph_path"
                    else "logic.horn_deduction"
                )
                verifier_capability = (
                    "graph.verify_shortest_path" if task_type == "graph_path"
                    else "logic.verify_horn"
                )
                executor_spec = recipe_agent_spec(
                    f"{suffix}-executor", executor_capability, task_type,
                )
                verifier_spec = recipe_agent_spec(
                    f"{suffix}-verifier", verifier_capability, task_type, verifier=True,
                )
                # Keep the test within the Agent Factory's published 64 KiB per-input/output caps.
                self.activate(executor_spec)
                self.activate(verifier_spec)

                proposal = self.planner.propose({
                    "request_id": f"{suffix}-request",
                    "task_type": task_type,
                    "title": f"Проверка ограничения трассы: {task_type}",
                    "inputs": inputs,
                })
                self.assertEqual(proposal.status, AgentPlanStatus.PROPOSED)
                self.planner.approve(proposal.proposal_id, approved_by="local_user")
                result = self.planner.execute_approved(proposal.proposal_id)
                self.assertEqual(
                    result.status, AgentWorkflowStatus.SUCCEEDED,
                    f"workflow_error={result.error!r}; step_errors="
                    f"{[(step.step_id, step.error) for step in result.steps]!r}",
                )

                executor_result = next(step for step in result.steps if step.step_id == "reason")
                self.assertIsNotNone(executor_result.task_id)
                artifact = executor_result.output["result"]
                trace_key = "route_trace" if task_type == "graph_path" else "rule_match_trace"
                total_key = (
                    "route_trace_total_count" if task_type == "graph_path"
                    else "rule_match_trace_total_count"
                )
                omitted_key = (
                    "route_trace_omitted_count" if task_type == "graph_path"
                    else "rule_match_trace_omitted_count"
                )
                self.assertEqual(len(artifact[trace_key]), 128)
                self.assertEqual(artifact[total_key], len(artifact[trace_key]) + artifact[omitted_key])
                if task_type == "horn_deduction":
                    self.assertEqual(artifact["metrics"]["rule_match_attempts"], artifact[total_key])
                    self.assertGreater(artifact[total_key], 128)
                self.assertGreater(artifact[omitted_key], 0)

                manager = HypothesisManager(TaskRuntime(self.store))
                prefix = "br_graph_" if task_type == "graph_path" else "br_horn_"
                branch_records = [
                    item for item in manager.list_branches(executor_result.task_id)
                    if item.branch_id.startswith(prefix)
                ]
                detail_branches = [
                    item for item in branch_records if "_limit_" not in item.branch_id
                ]
                limit_branches = [
                    item for item in branch_records if "_limit_" in item.branch_id
                ]
                self.assertEqual(len(detail_branches), 128)
                self.assertEqual(len({item.branch_id for item in detail_branches}), 128)
                self.assertEqual(len(limit_branches), 1)
                self.assertTrue(all(
                    item.status in {"supported", "pruned"} for item in detail_branches
                ))
                self.assertEqual(limit_branches[0].status, "inconclusive")
                limit_evidence = next(
                    event.payload["evidence"]
                    for event in self.store.list_events(task_id=executor_result.task_id)
                    if event.event_type == "reasoning.branch_evidence_recorded"
                    and event.payload.get("branch_id") == limit_branches[0].branch_id
                )
                self.assertEqual(limit_evidence["omitted_decisions"], artifact[omitted_key])

    def test_independent_horn_verifier_rejection_fails_workflow_and_replays_without_supporting_branches(self):
        database_path = self.root / "horn-verifier-disagreement-replay.sqlite3"
        self.store.close()
        self.store = SQLiteStore(database_path)
        self.factory = AgentFactory(self.root, self.store)
        self.planner = AgentPlanner(self.root, self.store, factory=self.factory)

        task_type, inputs, executor_capability, verifier_capability = next(
            item for item in self.SCENARIOS if item[0] == "horn_deduction"
        )
        executor_id = "horn-disagreement-executor"
        verifier_id = "horn-disagreement-verifier"
        self.activate(recipe_agent_spec(executor_id, executor_capability, task_type))
        self.activate(recipe_agent_spec(verifier_id, verifier_capability, task_type, verifier=True))
        proposal = self.planner.propose({
            "request_id": "horn-verifier-disagreement-001",
            "task_type": task_type,
            "title": "Независимый отказ на изменённой метрике Horn-замыкания",
            "inputs": inputs,
        })
        self.assertEqual(proposal.status, AgentPlanStatus.PROPOSED)
        self.planner.approve(proposal.proposal_id, approved_by="local_user")

        # Keep the artifact structurally valid and let AgentRuntime hash the altered
        # output. The independent verifier must detect the false algorithmic metric.
        runtime = self.planner.coordinator.runtime
        original_record = runtime._record_outcome

        def corrupt_executor_output(**kwargs):
            active_agent_id = kwargs["active"]["artifact"]["spec"]["agent_id"]
            output = kwargs.get("output")
            if (
                active_agent_id == executor_id
                and kwargs["status"].value == "succeeded"
                and isinstance(output, dict)
            ):
                corrupted = dict(output)
                artifact = dict(corrupted["result"])
                metrics = dict(artifact["metrics"])
                metrics["final_fact_count"] += 1
                artifact["metrics"] = metrics
                corrupted["result"] = artifact
                kwargs["output"] = corrupted
            return original_record(**kwargs)

        with patch.object(runtime, "_record_outcome", side_effect=corrupt_executor_output):
            result = self.planner.execute_approved(proposal.proposal_id)

        self.assertEqual(result.status, AgentWorkflowStatus.FAILED)
        self.assertIn("Independent verification verdict: failed", result.error or "")
        workflow_id = proposal.plan["workflow_id"]
        events = self.store.list_events(correlation_id=workflow_id)
        failed_verdicts = [
            event for event in events
            if event.event_type == "agent.workflow_verification_failed"
        ]
        self.assertEqual(len(failed_verdicts), 1)
        self.assertEqual(failed_verdicts[0].payload["verdict"], "failed")
        self.assertFalse(any(event.event_type == "agent.workflow_completed" for event in events))
        self.assertTrue(any(event.event_type == "agent.workflow_failed" for event in events))

        executor_step = next(step for step in result.steps if step.role == "executor")
        verifier_step = next(step for step in result.steps if step.role == "verifier")
        self.assertEqual(executor_step.status, "succeeded")
        self.assertEqual(verifier_step.status, "failed")
        self.assertTrue(executor_step.task_id)
        self.assertTrue(executor_step.execution_id)
        self.assertTrue(verifier_step.task_id)
        self.assertTrue(verifier_step.execution_id)
        branches = [
            item for item in HypothesisManager(TaskRuntime(self.store)).list_branches(executor_step.task_id)
            if item.branch_id.startswith("br_horn_")
        ]
        self.assertTrue(branches)
        self.assertEqual({item.status for item in branches}, {"inconclusive"})
        evidence_ids = [
            event.payload["evidence_id"] for event in self.store.list_events(task_id=executor_step.task_id)
            if event.event_type == "reasoning.branch_evidence_recorded"
            and event.payload["evidence"].get("kind") == "horn_rule_match"
        ]
        self.assertTrue(evidence_ids)
        self.assertEqual(len(evidence_ids), len(set(evidence_ids)))

        execution_ids = (executor_step.execution_id, verifier_step.execution_id)
        task_ids = (executor_step.task_id, verifier_step.task_id)
        operation_snapshots = {
            task_id: tuple(
                (item.operation_id, item.status.value, item.result_hash)
                for item in self.store.list_operations(task_id=task_id)
            )
            for task_id in task_ids
        }
        self.assertTrue(all(operation_snapshots.values()))
        event_snapshots = {
            execution_id: tuple(
                event.event_id for event in self.store.list_events(correlation_id=execution_id)
            )
            for execution_id in execution_ids
        }
        workflow_event_ids = tuple(event.event_id for event in events)
        evidence_snapshot = tuple(sorted(evidence_ids))
        branch_snapshot = tuple(sorted((item.branch_id, item.status) for item in branches))
        self.assertEqual(self.store.integrity_check(), ("ok",))
        self.assertEqual(self.store.foreign_key_check(), ())

        self.store.close()
        self.store = SQLiteStore(database_path)
        self.factory = AgentFactory(self.root, self.store)
        self.planner = AgentPlanner(self.root, self.store, factory=self.factory)
        replayed = self.planner.execute_approved(proposal.proposal_id)
        self.assertTrue(replayed.duplicate)
        self.assertEqual(replayed.status, AgentWorkflowStatus.FAILED)
        self.assertEqual(replayed.event_id, result.event_id)
        replay_events = self.store.list_events(correlation_id=workflow_id)
        self.assertEqual(tuple(event.event_id for event in replay_events), workflow_event_ids)
        self.assertEqual(sum(event.event_type == "agent.workflow_verification_failed" for event in replay_events), 1)
        self.assertEqual(
            {task_id: tuple(
                (item.operation_id, item.status.value, item.result_hash)
                for item in self.store.list_operations(task_id=task_id)
            ) for task_id in task_ids},
            operation_snapshots,
        )
        self.assertEqual(
            {execution_id: tuple(
                event.event_id for event in self.store.list_events(correlation_id=execution_id)
            ) for execution_id in execution_ids},
            event_snapshots,
        )
        replay_branches = [
            item for item in HypothesisManager(TaskRuntime(self.store)).list_branches(executor_step.task_id)
            if item.branch_id.startswith("br_horn_")
        ]
        self.assertEqual(tuple(sorted((item.branch_id, item.status) for item in replay_branches)), branch_snapshot)
        replay_evidence_ids = [
            event.payload["evidence_id"] for event in self.store.list_events(task_id=executor_step.task_id)
            if event.event_type == "reasoning.branch_evidence_recorded"
            and event.payload["evidence"].get("kind") == "horn_rule_match"
        ]
        self.assertEqual(tuple(sorted(replay_evidence_ids)), evidence_snapshot)
        self.assertEqual(self.store.integrity_check(), ("ok",))
        self.assertEqual(self.store.foreign_key_check(), ())

    def test_independent_graph_verifier_rejection_fails_workflow_without_supporting_branches(self):
        database_path = self.root / "verifier-disagreement-replay.sqlite3"
        self.store.close()
        self.store = SQLiteStore(database_path)
        self.factory = AgentFactory(self.root, self.store)
        self.planner = AgentPlanner(self.root, self.store, factory=self.factory)

        task_type, inputs, executor_capability, verifier_capability = next(
            item for item in self.SCENARIOS if item[0] == "graph_path"
        )
        executor_id = "graph-disagreement-executor"
        verifier_id = "graph-disagreement-verifier"
        self.activate(recipe_agent_spec(executor_id, executor_capability, task_type))
        self.activate(recipe_agent_spec(verifier_id, verifier_capability, task_type, verifier=True))
        proposal = self.planner.propose({
            "request_id": "graph-verifier-disagreement-001",
            "task_type": task_type,
            "title": "Независимый отказ на изменённой стоимости маршрута",
            "inputs": inputs,
        })
        self.assertEqual(proposal.status, AgentPlanStatus.PROPOSED)
        self.planner.approve(proposal.proposal_id, approved_by="local_user")

        # Inject a structurally valid but mathematically false executor artifact before
        # AgentRuntime records it. Its output hash/provenance remain internally consistent.
        runtime = self.planner.coordinator.runtime
        original_record = runtime._record_outcome

        def corrupt_executor_output(**kwargs):
            active_agent_id = kwargs["active"]["artifact"]["spec"]["agent_id"]
            output = kwargs.get("output")
            if (
                active_agent_id == executor_id
                and kwargs["status"].value == "succeeded"
                and isinstance(output, dict)
            ):
                corrupted = dict(output)
                artifact = dict(corrupted["result"])
                self.assertIsInstance(artifact.get("total_cost"), int)
                artifact["total_cost"] += 1
                corrupted["result"] = artifact
                kwargs["output"] = corrupted
            return original_record(**kwargs)

        with patch.object(runtime, "_record_outcome", side_effect=corrupt_executor_output):
            result = self.planner.execute_approved(proposal.proposal_id)

        self.assertEqual(result.status, AgentWorkflowStatus.FAILED)
        self.assertIn("Independent verification verdict: failed", result.error or "")
        workflow_id = proposal.plan["workflow_id"]
        events = self.store.list_events(correlation_id=workflow_id)
        failed_verdicts = [
            event for event in events
            if event.event_type == "agent.workflow_verification_failed"
        ]
        self.assertEqual(len(failed_verdicts), 1)
        self.assertEqual(failed_verdicts[0].payload["verdict"], "failed")
        executor_event = next(
            event for event in events
            if event.event_type == "agent.workflow_step_completed"
            and event.payload.get("role") == "executor"
        )
        self.assertEqual(
            failed_verdicts[0].payload["checked_output_sha256"],
            executor_event.payload["output_sha256"],
        )
        self.assertFalse(any(
            event.event_type == "agent.workflow_completed" for event in events
        ))

        self.assertTrue(any(
            event.event_type == "agent.workflow_failed" for event in events
        ))

        task_id = executor_event.payload["task_id"]
        branches = [
            item for item in HypothesisManager(TaskRuntime(self.store)).list_branches(task_id)
            if item.branch_id.startswith("br_graph_")
        ]
        self.assertTrue(branches)
        self.assertEqual({item.status for item in branches}, {"inconclusive"})
        evidence_ids = [
            event.payload["evidence_id"] for event in self.store.list_events(task_id=task_id)
            if event.event_type == "reasoning.branch_evidence_recorded"
            and event.payload["evidence"].get("kind") == "graph_route_decision"
        ]
        self.assertTrue(evidence_ids)
        self.assertEqual(len(evidence_ids), len(set(evidence_ids)))
        # Preserve the independent verifier's FAILED verdict across process restart.
        executor_step = next(step for step in result.steps if step.role == "executor")
        verifier_step = next(step for step in result.steps if step.role == "verifier")
        self.assertEqual(executor_step.status, "succeeded")
        # Coordinator correctly records the verifier workflow step as failed
        # when the independent verdict rejects the executor's mathematically false output.
        self.assertEqual(verifier_step.status, "failed")
        self.assertIn("Independent verification verdict: failed", verifier_step.error or "")
        execution_ids = (executor_step.execution_id, verifier_step.execution_id)
        task_ids = (executor_step.task_id, verifier_step.task_id)
        self.assertTrue(all(execution_ids))
        self.assertTrue(all(task_ids))
        operation_snapshots = {
            task_id: tuple(
                (item.operation_id, item.status.value, item.result_hash)
                for item in self.store.list_operations(task_id=task_id)
            )
            for task_id in task_ids
        }
        self.assertTrue(all(operation_snapshots.values()))
        event_snapshots = {
            execution_id: tuple(
                event.event_id for event in self.store.list_events(correlation_id=execution_id)
            )
            for execution_id in execution_ids
        }
        workflow_event_ids = tuple(event.event_id for event in events)
        evidence_snapshot = tuple(sorted(evidence_ids))
        branch_snapshot = tuple(sorted(
            (item.branch_id, item.status) for item in branches
        ))
        self.assertEqual(self.store.integrity_check(), ("ok",))
        self.assertEqual(self.store.foreign_key_check(), ())

        self.store.close()
        self.store = SQLiteStore(database_path)
        self.factory = AgentFactory(self.root, self.store)
        self.planner = AgentPlanner(self.root, self.store, factory=self.factory)
        replayed = self.planner.execute_approved(proposal.proposal_id)
        self.assertTrue(replayed.duplicate)
        self.assertEqual(replayed.status, AgentWorkflowStatus.FAILED)
        self.assertEqual(replayed.event_id, result.event_id)
        replayed_executor = next(step for step in replayed.steps if step.role == "executor")
        replayed_verifier = next(step for step in replayed.steps if step.role == "verifier")
        self.assertEqual(replayed_executor.execution_id, executor_step.execution_id)
        self.assertEqual(replayed_verifier.execution_id, verifier_step.execution_id)

        self.assertEqual(
            tuple(event.event_id for event in self.store.list_events(correlation_id=workflow_id)),
            workflow_event_ids,
        )
        for task_id in task_ids:
            self.assertEqual(
                tuple(
                    (item.operation_id, item.status.value, item.result_hash)
                    for item in self.store.list_operations(task_id=task_id)
                ),
                operation_snapshots[task_id],
            )
        for execution_id in execution_ids:
            self.assertEqual(
                tuple(event.event_id for event in self.store.list_events(correlation_id=execution_id)),
                event_snapshots[execution_id],
            )
        replayed_evidence = tuple(sorted(
            event.payload["evidence_id"]
            for event in self.store.list_events(task_id=executor_step.task_id)
            if event.event_type == "reasoning.branch_evidence_recorded"
            and event.payload["evidence"].get("kind") == "graph_route_decision"
        ))
        self.assertEqual(replayed_evidence, evidence_snapshot)
        replayed_branches = tuple(sorted(
            (item.branch_id, item.status)
            for item in HypothesisManager(TaskRuntime(self.store)).list_branches(executor_step.task_id)
            if item.branch_id.startswith("br_graph_")
        ))
        self.assertEqual(replayed_branches, branch_snapshot)
        replayed_events = self.store.list_events(correlation_id=workflow_id)
        self.assertEqual(sum(
            event.event_type == "agent.workflow_verification_failed" for event in replayed_events
        ), 1)
        self.assertEqual(self.store.integrity_check(), ("ok",))
        self.assertEqual(self.store.foreign_key_check(), ())

    def test_executor_output_budget_exhaustion_fails_workflow_before_verifier(self):
        database_path = self.root / "output-budget-failure-replay.sqlite3"
        self.store.close()
        self.store = SQLiteStore(database_path)
        self.factory = AgentFactory(self.root, self.store)
        self.planner = AgentPlanner(self.root, self.store, factory=self.factory)

        task_type, inputs, executor_capability, verifier_capability = next(
            item for item in self.SCENARIOS if item[0] == "graph_path"
        )
        executor_spec = recipe_agent_spec(
            "graph-output-budget-executor", executor_capability, task_type,
        )
        # The small preflight sample fits; the real bounded trace-rich output does not.
        executor_spec["budgets"]["max_output_bytes"] = 256
        self.activate(executor_spec)
        self.activate(recipe_agent_spec(
            "graph-output-budget-verifier", verifier_capability, task_type, verifier=True,
        ))
        proposal = self.planner.propose({
            "request_id": "graph-output-budget-exhausted-001",
            "task_type": task_type,
            "title": "Отказ при исчерпании output budget",
            "inputs": inputs,
        })
        self.assertEqual(proposal.status, AgentPlanStatus.PROPOSED)
        self.planner.approve(proposal.proposal_id, approved_by="local_user")
        result = self.planner.execute_approved(proposal.proposal_id)
        self.assertEqual(result.status, AgentWorkflowStatus.FAILED)
        self.assertTrue(result.steps)
        executor_failure = result.steps[-1]
        self.assertEqual(executor_failure.step_id, "reason")
        self.assertEqual(executor_failure.status, "failed")
        self.assertIn("max_output_bytes", executor_failure.error or "")

        events = self.store.list_events(correlation_id=proposal.plan["workflow_id"])
        self.assertTrue(any(
            event.event_type == "agent.workflow_step_failed"
            and event.payload.get("step_id") == "reason"
            for event in events
        ))
        self.assertFalse(any(
            event.event_type == "agent.workflow_step_started"
            and event.payload.get("role") == "verifier"
            for event in events
        ))
        self.assertFalse(any(
            event.event_type in {
                "agent.workflow_verification_completed",
                "agent.workflow_verification_failed",
                "agent.workflow_verification_inconclusive",
            }
            for event in events
        ))
        self.assertTrue(any(
            event.event_type == "agent.workflow_failed" for event in events
        ))
        self.assertFalse(any(
            event.event_type == "agent.workflow_completed" for event in events
        ))
        self.assertIsNotNone(executor_failure.execution_id)
        self.assertIsNotNone(executor_failure.task_id)

        # Reasoning completed and committed its operations; only the Agent Spec
        # output-byte contract rejected the aggregate result.
        committed_operations = self.store.list_operations(task_id=executor_failure.task_id)
        self.assertTrue(committed_operations)
        self.assertTrue(all(item.status.value == "succeeded" for item in committed_operations))
        operation_snapshot = tuple(
            (item.operation_id, item.status.value, item.result_hash)
            for item in committed_operations
        )
        workflow_id = proposal.plan["workflow_id"]
        execution_id = executor_failure.execution_id
        workflow_event_ids = tuple(
            event.event_id for event in self.store.list_events(correlation_id=workflow_id)
        )
        execution_events = self.store.list_events(correlation_id=execution_id)
        execution_event_ids = tuple(event.event_id for event in execution_events)
        self.assertEqual(sum(
            event.event_type == "agent.execution_started" for event in execution_events
        ), 1)
        self.assertEqual(sum(
            event.event_type == "agent.output_contract_failed" for event in execution_events
        ), 1)
        self.assertEqual(self.store.integrity_check(), ("ok",))
        self.assertEqual(self.store.foreign_key_check(), ())

        # A new process must restore the FAILED terminal result without redispatch.
        self.store.close()
        self.store = SQLiteStore(database_path)
        self.factory = AgentFactory(self.root, self.store)
        self.planner = AgentPlanner(self.root, self.store, factory=self.factory)
        replayed = self.planner.execute_approved(proposal.proposal_id)
        self.assertTrue(replayed.duplicate)
        self.assertEqual(replayed.status, AgentWorkflowStatus.FAILED)
        self.assertEqual(replayed.event_id, result.event_id)
        replayed_failure = next(step for step in replayed.steps if step.step_id == "reason")
        self.assertEqual(replayed_failure.execution_id, execution_id)
        self.assertEqual(replayed_failure.task_id, executor_failure.task_id)

        replayed_operations = self.store.list_operations(task_id=executor_failure.task_id)
        self.assertEqual(
            tuple((item.operation_id, item.status.value, item.result_hash) for item in replayed_operations),
            operation_snapshot,
        )
        self.assertEqual(
            tuple(event.event_id for event in self.store.list_events(correlation_id=workflow_id)),
            workflow_event_ids,
        )
        self.assertEqual(
            tuple(event.event_id for event in self.store.list_events(correlation_id=execution_id)),
            execution_event_ids,
        )
        self.assertEqual(self.store.integrity_check(), ("ok",))
        self.assertEqual(self.store.foreign_key_check(), ())

    def test_stop_inside_agent_runtime_preserves_committed_operation_and_replays_after_restart(self):
        database_path = self.root / "runtime-stop-replay.sqlite3"
        self.store.close()
        self.store = SQLiteStore(database_path)
        self.factory = AgentFactory(self.root, self.store)
        self.planner = AgentPlanner(self.root, self.store, factory=self.factory)

        task_type, inputs, executor_capability, verifier_capability = next(
            item for item in self.SCENARIOS if item[0] == "graph_path"
        )
        self.activate(recipe_agent_spec(
            "graph-runtime-stop-executor", executor_capability, task_type,
        ))
        self.activate(recipe_agent_spec(
            "graph-runtime-stop-verifier", verifier_capability, task_type, verifier=True,
        ))
        proposal = self.planner.propose({
            "request_id": "graph-runtime-stop-mid-execution-001",
            "task_type": task_type,
            "title": "STOP внутри AgentRuntime после durable operation",
            "inputs": inputs,
        })
        self.assertEqual(proposal.status, AgentPlanStatus.PROPOSED)
        self.planner.approve(proposal.proposal_id, approved_by="local_user")
        workflow_id = proposal.plan["workflow_id"]
        stopped = {"requested": False}

        def stop_after_durable_operation(stream_event):
            event = stream_event.event
            if (
                not stopped["requested"]
                and event.payload.get("operation_status") == "succeeded"
            ):
                self.planner.stop_controller.request_stop(
                    workflow_id, requested_by="test",
                    reason="STOP after operation commit, before agent/workflow completion.",
                )
                stopped["requested"] = True

        result = self.planner.execute_approved(
            proposal.proposal_id, on_event=stop_after_durable_operation,
        )
        self.assertTrue(stopped["requested"])
        self.assertEqual(result.status, AgentWorkflowStatus.CANCELLED)
        cancelled_step = next(step for step in result.steps if step.step_id == "reason")
        self.assertEqual(cancelled_step.status, "cancelled")
        self.assertIsNotNone(cancelled_step.task_id)

        planner_task_id = next(
            event.payload["task_id"] for event in self.store.list_events(correlation_id=proposal.proposal_id)
            if event.event_type == "agent.plan_proposed"
        )
        planner_trace = TaskRuntime(self.store).get_trace(planner_task_id)
        self.assertEqual(planner_trace.task.status.value, "cancelled")
        self.assertEqual(
            {node.metadata["planner_step_id"]: node.status.value
             for graph in planner_trace.graphs for node in graph.nodes},
            {"reason": "cancelled", "verify": "cancelled"},
        )
        linked_cancelled = [
            item.event for item in planner_trace.events
            if item.event.event_type == "task.workflow_event_linked"
            and item.event.payload.get("source_event_type") == "agent.workflow_step_cancelled"
        ]
        self.assertEqual(len(linked_cancelled), 2)
        self.assertTrue(all(
            item.payload["source_task_id"] in {None, cancelled_step.task_id}
            for item in linked_cancelled
        ))
        linked_ids_before_restart = tuple(
            item.event.event_id for item in planner_trace.events
            if item.event.event_type == "task.workflow_event_linked"
        )

        committed = self.store.list_operations(task_id=cancelled_step.task_id)
        self.assertTrue(committed)
        self.assertTrue(any(item.status.value == "succeeded" for item in committed))
        committed_snapshot = [
            (item.operation_id, item.status.value, item.result_hash) for item in committed
        ]
        workflow_events = self.store.list_events(correlation_id=workflow_id)
        self.assertTrue(any(event.event_type == "agent.workflow_cancelled" for event in workflow_events))
        self.assertFalse(any(
            event.event_type == "agent.workflow_step_started"
            and event.payload.get("role") == "verifier"
            for event in workflow_events
        ))
        self.assertFalse(any(
            event.event_type == "agent.workflow_completed" for event in workflow_events
        ))

        # Reopen the same SQLite database. A terminal cancelled workflow must replay
        # without rerunning or mutating its already-committed reasoning operation.
        self.store.close()
        self.store = SQLiteStore(database_path)
        self.factory = AgentFactory(self.root, self.store)
        self.planner = AgentPlanner(self.root, self.store, factory=self.factory)
        self.assertEqual(self.store.integrity_check(), ("ok",))
        self.assertEqual(self.store.foreign_key_check(), ())
        replayed = self.planner.execute_approved(proposal.proposal_id)
        self.assertTrue(replayed.duplicate)
        self.assertEqual(replayed.status, AgentWorkflowStatus.CANCELLED)
        replayed_trace = TaskRuntime(self.store).get_trace(planner_task_id)
        self.assertEqual(replayed_trace.task.status.value, "cancelled")
        self.assertEqual(
            tuple(item.event.event_id for item in replayed_trace.events
                  if item.event.event_type == "task.workflow_event_linked"),
            linked_ids_before_restart,
        )
        self.assertEqual(
            {node.metadata["planner_step_id"]: node.status.value
             for graph in replayed_trace.graphs for node in graph.nodes},
            {"reason": "cancelled", "verify": "cancelled"},
        )
        replayed_operations = self.store.list_operations(task_id=cancelled_step.task_id)
        self.assertEqual(
            [(item.operation_id, item.status.value, item.result_hash) for item in replayed_operations],
            committed_snapshot,
        )
        replayed_events = self.store.list_events(correlation_id=workflow_id)
        self.assertEqual(
            sum(event.event_type == "agent.workflow_cancelled" for event in replayed_events), 1,
        )
        self.assertEqual(
            sum(event.event_type == "agent.workflow_step_completed" for event in replayed_events), 0,
        )

    def test_process_crash_at_graph_horn_handoffs_and_partial_evidence_recovers_after_sqlite_restart(self):
        database_path = self.root / "process-interruption-recovery.sqlite3"
        self.store.close()
        self.store = SQLiteStore(database_path)
        self.factory = AgentFactory(self.root, self.store)
        self.planner = AgentPlanner(self.root, self.store, factory=self.factory)

        for task_type, inputs, executor_capability, verifier_capability in self.SCENARIOS:
            if task_type not in {"graph_path", "horn_deduction"}:
                continue
            with self.subTest(task_type=task_type):
                suffix = "process-crash"
                self.activate(recipe_agent_spec(
                    f"{task_type}-{suffix}-executor", executor_capability, task_type,
                ))
                self.activate(recipe_agent_spec(
                    f"{task_type}-{suffix}-verifier", verifier_capability, task_type, verifier=True,
                ))
                proposal = self.planner.propose({
                    "request_id": f"process-crash-{task_type}-001",
                    "task_type": task_type,
                    "title": f"Восстановление после прерывания процесса: {task_type}",
                    "inputs": inputs,
                })
                self.assertEqual(proposal.status, AgentPlanStatus.PROPOSED)
                self.planner.approve(proposal.proposal_id, approved_by="local_user")
                workflow_id = proposal.plan["workflow_id"]

                # Crash after the executor completion event is durable, before the
                # coordinator has created the verification hypothesis or started verifier.
                with patch.object(
                    self.planner.coordinator,
                    "_ensure_verification_hypothesis",
                    side_effect=SystemExit("simulated process loss at executor/verifier handoff"),
                ):
                    with self.assertRaisesRegex(SystemExit, "executor/verifier handoff"):
                        self.planner.execute_approved(proposal.proposal_id)

                workflow_events = self.store.list_events(correlation_id=workflow_id)
                executor_events = [
                    event for event in workflow_events
                    if event.event_type == "agent.workflow_step_completed"
                    and event.payload.get("role") == "executor"
                ]
                self.assertEqual(len(executor_events), 1)
                self.assertFalse(any(
                    event.event_type == "agent.workflow_step_started"
                    and event.payload.get("role") == "verifier"
                    for event in workflow_events
                ))
                self.assertFalse(any(event.event_type in {
                    "agent.workflow_completed", "agent.workflow_failed", "agent.workflow_cancelled",
                } for event in workflow_events))
                task_id = executor_events[0].payload["task_id"]
                self.assertTrue(task_id)

                # Restart from the same durable database with entirely new service objects.
                self.store.close()
                self.store = SQLiteStore(database_path)
                self.factory = AgentFactory(self.root, self.store)
                self.planner = AgentPlanner(self.root, self.store, factory=self.factory)
                self.assertEqual(self.store.integrity_check(), ("ok",))
                self.assertEqual(self.store.foreign_key_check(), ())

                # Crash again after one evidence write commits, but before the rest of
                # the Graph/Horn frontier is reconciled.
                original_record = HypothesisManager.record_branch_evidence
                writes = {"count": 0}

                def interrupt_after_first_evidence(manager, *args, **kwargs):
                    result = original_record(manager, *args, **kwargs)
                    writes["count"] += 1
                    if writes["count"] == 1:
                        raise SystemExit("simulated process loss during branch evidence reconciliation")
                    return result

                with patch.object(
                    HypothesisManager, "record_branch_evidence", interrupt_after_first_evidence,
                ):
                    with self.assertRaisesRegex(SystemExit, "branch evidence reconciliation"):
                        self.planner.execute_approved(proposal.proposal_id)

                workflow_events = self.store.list_events(correlation_id=workflow_id)
                verification_events = [
                    event for event in workflow_events
                    if event.event_type == "agent.workflow_verification_completed"
                ]
                self.assertEqual(len(verification_events), 1)
                evidence_kind = (
                    "graph_route_decision" if task_type == "graph_path" else "horn_rule_match"
                )
                partial_evidence = [
                    event for event in self.store.list_events(task_id=task_id)
                    if event.event_type == "reasoning.branch_evidence_recorded"
                    and event.payload["evidence"].get("kind") == evidence_kind
                ]
                self.assertEqual(len(partial_evidence), 1)
                self.assertFalse(any(
                    event.event_type == "agent.workflow_step_completed"
                    and event.payload.get("role") == "verifier"
                    for event in workflow_events
                ))

                # Re-open SQLite once more. The durable verifier event and first evidence
                # must be replayed idempotently; the remaining branch records must finish.
                self.store.close()
                self.store = SQLiteStore(database_path)
                self.factory = AgentFactory(self.root, self.store)
                self.planner = AgentPlanner(self.root, self.store, factory=self.factory)
                self.assertEqual(self.store.integrity_check(), ("ok",))
                self.assertEqual(self.store.foreign_key_check(), ())
                result = self.planner.execute_approved(proposal.proposal_id)
                self.assertEqual(result.status, AgentWorkflowStatus.SUCCEEDED)
                self.assertFalse(result.duplicate)

                workflow_events = self.store.list_events(correlation_id=workflow_id)
                executor_events = [
                    event for event in workflow_events
                    if event.event_type == "agent.workflow_step_completed"
                    and event.payload.get("role") == "executor"
                ]
                verifier_steps = [
                    event for event in workflow_events
                    if event.event_type == "agent.workflow_step_completed"
                    and event.payload.get("role") == "verifier"
                ]
                verification_events = [
                    event for event in workflow_events
                    if event.event_type == "agent.workflow_verification_completed"
                ]
                self.assertEqual(len(executor_events), 1)
                self.assertEqual(len(verifier_steps), 1)
                self.assertEqual(len(verification_events), 1)

                artifact = executor_events[0].payload["output"]["result"]
                trace_key = "route_trace" if task_type == "graph_path" else "rule_match_trace"
                total_key = "route_trace_total_count" if task_type == "graph_path" else "rule_match_trace_total_count"
                trace = artifact[trace_key]
                self.assertEqual(len(trace), artifact[total_key])
                self.assertTrue(trace)

                evidence_events = [
                    event for event in self.store.list_events(task_id=task_id)
                    if event.event_type == "reasoning.branch_evidence_recorded"
                    and event.payload["evidence"].get("kind") == evidence_kind
                ]
                evidence_ids = [event.payload["evidence_id"] for event in evidence_events]
                self.assertEqual(len(evidence_events), len(trace))
                self.assertEqual(len(evidence_ids), len(set(evidence_ids)))
                self.assertTrue(all(event.provenance_ids for event in evidence_events))

                prefix = "br_graph_" if task_type == "graph_path" else "br_horn_"
                manager = HypothesisManager(TaskRuntime(self.store))
                branch_statuses = {
                    item.branch_id: item.status for item in manager.list_branches(task_id)
                    if item.branch_id.startswith(prefix) and "_limit_" not in item.branch_id
                }
                self.assertEqual(len(branch_statuses), len(trace))
                for event in evidence_events:
                    decision = event.payload["evidence"]["decision"]
                    if task_type == "graph_path":
                        expected = "supported" if decision == "queued" else "pruned"
                    else:
                        expected = "supported" if decision == "matched" else "pruned"
                    self.assertEqual(branch_statuses[event.payload["branch_id"]], expected)

                # A second explicit reconciliation and terminal replay must not duplicate
                # evidence IDs, branch states, executor work, or verifier outcomes.
                self.planner.coordinator._reconcile_workflow_hypotheses(
                    workflow_id, on_event=None,
                )
                self.planner.coordinator._reconcile_workflow_hypotheses(
                    workflow_id, on_event=None,
                )
                evidence_after = [
                    event.payload["evidence_id"] for event in self.store.list_events(task_id=task_id)
                    if event.event_type == "reasoning.branch_evidence_recorded"
                    and event.payload["evidence"].get("kind") == evidence_kind
                ]
                self.assertEqual(sorted(evidence_after), sorted(evidence_ids))
                self.assertEqual(len(evidence_after), len(set(evidence_after)))
                self.assertEqual(
                    {item.branch_id: item.status for item in manager.list_branches(task_id)
                     if item.branch_id.startswith(prefix) and "_limit_" not in item.branch_id},
                    branch_statuses,
                )
                duplicate = self.planner.execute_approved(proposal.proposal_id)
                self.assertTrue(duplicate.duplicate)
                self.assertEqual(duplicate.status, AgentWorkflowStatus.SUCCEEDED)

    def test_stop_during_partial_graph_horn_reconciliation_recovers_after_sqlite_restart(self):
        database_path = self.root / "stop-during-reconciliation.sqlite3"
        self.store.close()
        self.store = SQLiteStore(database_path)
        self.factory = AgentFactory(self.root, self.store)
        self.planner = AgentPlanner(self.root, self.store, factory=self.factory)

        for task_type, inputs, executor_capability, verifier_capability in self.SCENARIOS:
            if task_type not in {"graph_path", "horn_deduction"}:
                continue
            with self.subTest(task_type=task_type):
                suffix = "stop-reconcile"
                self.activate(recipe_agent_spec(
                    f"{task_type}-{suffix}-executor", executor_capability, task_type,
                ))
                self.activate(recipe_agent_spec(
                    f"{task_type}-{suffix}-verifier", verifier_capability, task_type, verifier=True,
                ))
                proposal = self.planner.propose({
                    "request_id": f"stop-reconcile-{task_type}-001",
                    "task_type": task_type,
                    "title": f"STOP во время reconciliation: {task_type}",
                    "inputs": inputs,
                })
                self.assertEqual(proposal.status, AgentPlanStatus.PROPOSED)
                self.planner.approve(proposal.proposal_id, approved_by="local_user")
                workflow_id = proposal.plan["workflow_id"]
                original_record = HypothesisManager.record_branch_evidence
                writes = {"count": 0}

                def stop_after_first_evidence(manager, *args, **kwargs):
                    result = original_record(manager, *args, **kwargs)
                    # Executor completion records algorithmic evidence with a pending verdict.
                    # Interrupt only when the durable independent verifier verdict exists and
                    # reconciliation is replaying the first evidence row against that verdict.
                    verifier_is_durable = any(
                        event.event_type in {
                            "agent.workflow_verification_completed",
                            "agent.workflow_verification_failed",
                            "agent.workflow_verification_inconclusive",
                        } and event.payload.get("target_step_id") == "reason"
                        for event in self.store.list_events(correlation_id=workflow_id)
                    )
                    if verifier_is_durable:
                        writes["count"] += 1
                    if verifier_is_durable and writes["count"] == 1:
                        accepted = self.planner.stop_controller.request_stop(
                            workflow_id, requested_by="test",
                            reason="STOP after durable verifier verdict and first evidence reconciliation.",
                        )
                        self.assertTrue(accepted.accepted)
                        raise SystemExit("simulated process loss after STOP during reconciliation")
                    return result

                with patch.object(
                    HypothesisManager, "record_branch_evidence", stop_after_first_evidence,
                ):
                    with self.assertRaisesRegex(SystemExit, "after STOP during reconciliation"):
                        self.planner.execute_approved(proposal.proposal_id)

                workflow_events = self.store.list_events(correlation_id=workflow_id)
                verifier_events = [
                    event for event in workflow_events
                    if event.event_type == "agent.workflow_verification_completed"
                ]
                self.assertEqual(len(verifier_events), 1)
                self.assertEqual(sum(
                    event.event_type == "agent.workflow_stop_requested" for event in workflow_events
                ), 1)
                self.assertFalse(any(event.event_type in {
                    "agent.workflow_completed", "agent.workflow_failed", "agent.workflow_cancelled",
                } for event in workflow_events))
                executor_event = next(
                    event for event in workflow_events
                    if event.event_type == "agent.workflow_step_completed"
                    and event.payload.get("role") == "executor"
                )
                task_id = executor_event.payload["task_id"]
                evidence_kind = (
                    "graph_route_decision" if task_type == "graph_path" else "horn_rule_match"
                )
                partial = [
                    event for event in self.store.list_events(task_id=task_id)
                    if event.event_type == "reasoning.branch_evidence_recorded"
                    and event.payload["evidence"].get("kind") == evidence_kind
                ]
                artifact = executor_event.payload["output"]["result"]
                trace_key = "route_trace" if task_type == "graph_path" else "rule_match_trace"
                total_key = (
                    "route_trace_total_count" if task_type == "graph_path"
                    else "rule_match_trace_total_count"
                )
                self.assertEqual(len(partial), artifact[total_key])
                self.assertEqual(len(partial), len(artifact[trace_key]))
                # Pending reconciliation already persisted every algorithmic evidence row.
                # Fault injection interrupts immediately after the first evidence append but
                # before its branch lifecycle transition. Every branch must therefore remain
                # running; restart must replay the evidence idempotently and finish reconciliation.
                prefix = "br_graph_" if task_type == "graph_path" else "br_horn_"
                partial_branches = [
                    item for item in HypothesisManager(TaskRuntime(self.store)).list_branches(task_id)
                    if item.branch_id.startswith(prefix) and "_limit_" not in item.branch_id
                ]
                terminal_branches = [
                    item for item in partial_branches
                    if item.status in {"supported", "pruned"}
                ]
                self.assertEqual(terminal_branches, [])
                self.assertEqual(
                    sum(item.status == "running" for item in partial_branches),
                    len(partial_branches),
                )

                # Reopen the same durable database. The persisted STOP must win before
                # workflow success, while reconciliation safely completes verified evidence.
                self.store.close()
                self.store = SQLiteStore(database_path)
                self.factory = AgentFactory(self.root, self.store)
                self.planner = AgentPlanner(self.root, self.store, factory=self.factory)
                self.assertEqual(self.store.integrity_check(), ("ok",))
                self.assertEqual(self.store.foreign_key_check(), ())
                cancelled = self.planner.execute_approved(proposal.proposal_id)
                self.assertEqual(cancelled.status, AgentWorkflowStatus.CANCELLED)

                workflow_events = self.store.list_events(correlation_id=workflow_id)
                self.assertEqual(sum(
                    event.event_type == "agent.workflow_verification_completed"
                    for event in workflow_events
                ), 1)
                self.assertEqual(sum(
                    event.event_type == "agent.workflow_step_completed"
                    and event.payload.get("role") == "executor"
                    for event in workflow_events
                ), 1)
                self.assertEqual(sum(
                    event.event_type == "agent.workflow_cancelled" for event in workflow_events
                ), 1)
                self.assertFalse(any(
                    event.event_type == "agent.workflow_completed" for event in workflow_events
                ))
                artifact = executor_event.payload["output"]["result"]
                trace_key = "route_trace" if task_type == "graph_path" else "rule_match_trace"
                total_key = (
                    "route_trace_total_count" if task_type == "graph_path"
                    else "rule_match_trace_total_count"
                )
                trace = artifact[trace_key]
                evidence = [
                    event for event in self.store.list_events(task_id=task_id)
                    if event.event_type == "reasoning.branch_evidence_recorded"
                    and event.payload["evidence"].get("kind") == evidence_kind
                ]
                evidence_ids = [event.payload["evidence_id"] for event in evidence]
                self.assertEqual(len(evidence), artifact[total_key])
                self.assertEqual(len(evidence), len(trace))
                self.assertEqual(len(evidence_ids), len(set(evidence_ids)))
                prefix = "br_graph_" if task_type == "graph_path" else "br_horn_"
                branches = {
                    item.branch_id: item.status
                    for item in HypothesisManager(TaskRuntime(self.store)).list_branches(task_id)
                    if item.branch_id.startswith(prefix) and "_limit_" not in item.branch_id
                }
                self.assertEqual(len(branches), len(trace))
                for item in evidence:
                    decision = item.payload["evidence"]["decision"]
                    expected = (
                        "supported" if decision == "queued" else "pruned"
                        if task_type == "graph_path"
                        else "supported" if decision == "matched" else "pruned"
                    )
                    self.assertEqual(branches[item.payload["branch_id"]], expected)
                replay = self.planner.execute_approved(proposal.proposal_id)
                self.assertTrue(replay.duplicate)
                self.assertEqual(replay.status, AgentWorkflowStatus.CANCELLED)
                self.assertEqual(self.store.integrity_check(), ("ok",))
                self.assertEqual(self.store.foreign_key_check(), ())

    def test_stop_after_executor_completion_leaves_graph_and_horn_branches_inconclusive_and_replayable(self):
        database_path = self.root / "stop-replay.sqlite3"
        self.store.close()
        self.store = SQLiteStore(database_path)
        self.factory = AgentFactory(self.root, self.store)
        self.planner = AgentPlanner(self.root, self.store, factory=self.factory)
        for task_type, inputs, executor_capability, verifier_capability in self.SCENARIOS:
            if task_type not in {"graph_path", "horn_deduction"}:
                continue
            with self.subTest(task_type=task_type):
                self.activate(recipe_agent_spec(
                    f"{task_type}-stop-executor", executor_capability, task_type,
                ))
                self.activate(recipe_agent_spec(
                    f"{task_type}-stop-verifier", verifier_capability, task_type, verifier=True,
                ))
                proposal = self.planner.propose({
                    "request_id": f"stop-after-executor-{task_type}-001",
                    "task_type": task_type,
                    "title": f"STOP после исполнителя: {task_type}",
                    "inputs": inputs,
                })
                self.assertEqual(proposal.status, AgentPlanStatus.PROPOSED)
                self.planner.approve(proposal.proposal_id, approved_by="local_user")
                workflow_id = proposal.plan["workflow_id"]
                stopped = {"requested": False}

                def stop_after_executor(stream_event):
                    event = stream_event.event
                    if (
                        not stopped["requested"]
                        and event.event_type == "agent.workflow_step_completed"
                        and event.payload.get("role") == "executor"
                    ):
                        self.planner.stop_controller.request_stop(
                            workflow_id, requested_by="test",
                            reason="STOP at executor/verifier handoff.",
                        )
                        stopped["requested"] = True

                result = self.planner.execute_approved(
                    proposal.proposal_id, on_event=stop_after_executor,
                )
                self.assertTrue(stopped["requested"])
                self.assertEqual(result.status, AgentWorkflowStatus.CANCELLED)
                workflow_events = self.store.list_events(correlation_id=workflow_id)
                self.assertFalse(any(
                    event.event_type == "agent.workflow_step_started"
                    and event.payload.get("role") == "verifier"
                    for event in workflow_events
                ))
                executor_result = next(step for step in result.steps if step.step_id == "reason")
                self.assertIsNotNone(executor_result.task_id)
                manager = HypothesisManager(TaskRuntime(self.store))
                prefix = "br_graph_" if task_type == "graph_path" else "br_horn_"
                branches = [
                    item for item in manager.list_branches(executor_result.task_id)
                    if item.branch_id.startswith(prefix) and "_limit_" not in item.branch_id
                ]
                self.assertTrue(branches)
                self.assertEqual({item.status for item in branches}, {"inconclusive"})
                evidence_type = "graph_route_decision" if task_type == "graph_path" else "horn_rule_match"
                evidence_before = [
                    event.payload["evidence_id"]
                    for event in self.store.list_events(task_id=executor_result.task_id)
                    if event.event_type == "reasoning.branch_evidence_recorded"
                    and event.payload["evidence"].get("kind") == evidence_type
                ]

                # Simulate process restart, not merely a second reconciliation in memory.
                self.store.close()
                self.store = SQLiteStore(database_path)
                self.factory = AgentFactory(self.root, self.store)
                self.planner = AgentPlanner(self.root, self.store, factory=self.factory)
                replayed = self.planner.execute_approved(proposal.proposal_id)
                self.assertTrue(replayed.duplicate)
                self.assertEqual(replayed.status, AgentWorkflowStatus.CANCELLED)

                manager = HypothesisManager(TaskRuntime(self.store))
                self.planner.coordinator._reconcile_workflow_hypotheses(
                    workflow_id, on_event=None,
                )
                self.planner.coordinator._reconcile_workflow_hypotheses(
                    workflow_id, on_event=None,
                )
                evidence_after = [
                    event.payload["evidence_id"]
                    for event in self.store.list_events(task_id=executor_result.task_id)
                    if event.event_type == "reasoning.branch_evidence_recorded"
                    and event.payload["evidence"].get("kind") == evidence_type
                ]
                self.assertEqual(sorted(evidence_after), sorted(evidence_before))
                self.assertEqual(len(evidence_after), len(set(evidence_after)))
                self.assertEqual(
                    {item.status for item in manager.list_branches(executor_result.task_id)
                     if item.branch_id.startswith(prefix) and "_limit_" not in item.branch_id},
                    {"inconclusive"},
                )

    def test_verification_reconciliation_rejects_malformed_executor_hash(self):
        task_id = "task-malformed-reconciliation"
        TaskRuntime(self.store).submit_task(TaskEnvelope(
            source_text="malformed reconciliation fixture",
            task_id=task_id,
            correlation_id="corr-malformed-reconciliation",
            task_type="unit",
            goal="Exercise fail-closed reconciliation.",
        ))
        workflow_id = "malformed-reconciliation-workflow"
        self.planner.coordinator._publish(
            workflow_id, "agent.workflow_step_completed", "executor",
            "malformed executor completion",
            {
                "workflow_id": workflow_id, "step_id": "reason", "role": "executor",
                "requires_verification": True, "task_id": task_id,
                "execution_id": "execution-present", "output_sha256": "not-a-sha256",
            },
            task_id=task_id,
        )
        with self.assertRaisesRegex(AgentWorkflowError, "malformed task/execution identity or output SHA-256"):
            self.planner.coordinator._reconcile_workflow_hypotheses(
                workflow_id, on_event=None,
            )

    def _publish_reconciliation_fixture(self, workflow_id, *, include_executor=True,
                                         target_execution_id="execution-present"):
        task_id = f"task-{workflow_id}"
        TaskRuntime(self.store).submit_task(TaskEnvelope(
            source_text="reconciliation identity fixture",
            task_id=task_id,
            correlation_id=f"corr-{workflow_id}",
            task_type="unit",
            goal="Exercise durable verifier identity checks.",
        ))
        plan_sha256 = "a" * 64
        output_sha256 = "b" * 64
        if include_executor:
            self.planner.coordinator._publish(
                workflow_id, "agent.workflow_step_completed", "reason",
                "executor completion fixture",
                {
                    "workflow_id": workflow_id, "plan_sha256": plan_sha256,
                    "step_id": "reason", "role": "executor", "requires_verification": True,
                    "agent_id": "math-specialist", "task_id": task_id, "execution_id": "execution-present",
                    "output_sha256": output_sha256,
                },
                task_id=task_id,
            )
        self.planner.coordinator._publish(
            workflow_id, "agent.workflow_verification_completed", "reason",
            "verifier completion fixture",
            {
                "workflow_id": workflow_id, "plan_sha256": plan_sha256,
                "target_step_id": "reason", "target_execution_id": target_execution_id,
                "verifier_step_id": "verify", "verifier_agent_id": "math-verifier",
                "verifier_agent_version": "0.1.0", "verifier_execution_id": "verifier-execution",
                "verification_id": "verification-fixture", "verdict": "passed",
                "verification_status": "passed", "independent": True,
                "hypothesis_id": self.planner.coordinator._hypothesis_ids(workflow_id, "reason")[0],
                "branch_id": self.planner.coordinator._hypothesis_ids(workflow_id, "reason")[1],
                "checked_output_sha256": output_sha256,
                "verifier_output_sha256": "c" * 64,
                "method_id": "fixture.method", "evidence": "fixture evidence",
            },
            task_id=task_id,
        )

    def test_reconciliation_rejects_verifier_event_without_executor_target(self):
        workflow_id = "orphan-verifier-history"
        self._publish_reconciliation_fixture(workflow_id, include_executor=False)
        with self.assertRaisesRegex(AgentWorkflowError, "no matching completed executor target"):
            self.planner.coordinator._reconcile_workflow_hypotheses(
                workflow_id, on_event=None,
            )

    def test_reconciliation_rejects_verifier_for_different_executor_execution(self):
        workflow_id = "mismatched-verifier-execution"
        self._publish_reconciliation_fixture(
            workflow_id, target_execution_id="different-execution",
        )
        with self.assertRaisesRegex(AgentWorkflowError, "mismatched workflow, plan, target execution"):
            self.planner.coordinator._reconcile_workflow_hypotheses(
                workflow_id, on_event=None,
            )

    def test_reconciliation_rejects_verifier_status_or_branch_identity_drift(self):
        workflow_id = "verifier-status-identity-drift"
        self._publish_reconciliation_fixture(workflow_id)
        event = next(
            item for item in self.store.list_events(correlation_id=workflow_id)
            if item.event_type == "agent.workflow_verification_completed"
        )
        tampered = dict(event.payload)
        tampered["verification_status"] = "failed"
        from dataclasses import replace
        with self.store.transaction():
            self.store._connection.execute(
                "UPDATE events SET record_json = ? WHERE event_id = ?",
                (replace(event, payload=tampered).to_json(), event.event_id),
            )
        with self.assertRaisesRegex(AgentWorkflowError, "verdict status"):
            self.planner.coordinator._reconcile_workflow_hypotheses(workflow_id, on_event=None)

    def test_reconciliation_rejects_verifier_reusing_executor_identity(self):
        workflow_id = "verifier-agent-identity-reuse"
        self._publish_reconciliation_fixture(workflow_id)
        event = next(
            item for item in self.store.list_events(correlation_id=workflow_id)
            if item.event_type == "agent.workflow_verification_completed"
        )
        tampered = dict(event.payload)
        tampered["verifier_agent_id"] = "math-specialist"
        from dataclasses import replace
        with self.store.transaction():
            self.store._connection.execute(
                "UPDATE events SET record_json = ? WHERE event_id = ?",
                (replace(event, payload=tampered).to_json(), event.event_id),
            )
        with self.assertRaisesRegex(AgentWorkflowError, "non-independent agent identity"):
            self.planner.coordinator._reconcile_workflow_hypotheses(workflow_id, on_event=None)

    def test_recipe_proposal_is_blocked_when_verifier_is_missing(self):
        task_type, inputs, executor_capability, verifier_capability = self.SCENARIOS[0]
        self.activate(recipe_agent_spec("equation-only-executor", executor_capability, task_type))
        proposal = self.planner.propose({
            "request_id": "recipe-no-verifier-001",
            "task_type": task_type,
            "title": "Уравнение без verifier",
            "inputs": inputs,
        })
        self.assertEqual(proposal.status, AgentPlanStatus.BLOCKED)
        self.assertIn(verifier_capability, proposal.missing_capabilities)
        self.assertIsNone(proposal.plan)


    def test_graph_expansion_and_horn_match_budget_exhaustion_fail_closed_before_verifier(self):
        from origin.math.deduction import DeductionLimits
        from origin.math.graph import GraphSearchLimits
        import origin.core.reasoning as reasoning

        for task_type in ("graph_path", "horn_deduction"):
            with self.subTest(task_type=task_type):
                database_path = self.root / f"{task_type}-algorithm-budget-replay.sqlite3"
                self.store.close()
                self.store = SQLiteStore(database_path)
                self.factory = AgentFactory(self.root, self.store)
                self.planner = AgentPlanner(self.root, self.store, factory=self.factory)

                scenario = next(item for item in self.SCENARIOS if item[0] == task_type)
                _, inputs, executor_capability, verifier_capability = scenario
                executor_id = f"{task_type}-budget-executor"
                verifier_id = f"{task_type}-budget-verifier"
                self.activate(recipe_agent_spec(executor_id, executor_capability, task_type))
                self.activate(recipe_agent_spec(verifier_id, verifier_capability, task_type, verifier=True))
                proposal = self.planner.propose({
                    "request_id": f"{task_type}-algorithm-budget-001",
                    "task_type": task_type,
                    "title": f"Проверка исчерпания лимита: {task_type}",
                    "inputs": inputs,
                })
                self.assertEqual(proposal.status, AgentPlanStatus.PROPOSED)
                self.planner.approve(proposal.proposal_id, approved_by="local_user")
                workflow_id = proposal.plan["workflow_id"]

                if task_type == "graph_path":
                    original = reasoning.search_path_audited
                    def exhaust_graph(*args, **kwargs):
                        kwargs["limits"] = GraphSearchLimits(max_expansions=1)
                        return original(*args, **kwargs)
                    patcher = patch.object(reasoning, "search_path_audited", side_effect=exhaust_graph)
                    expected_error = "node expansions exceed limit 1"
                else:
                    original = reasoning.deduce_audited
                    def exhaust_horn(*args, **kwargs):
                        kwargs["limits"] = DeductionLimits(max_rule_matches=1)
                        return original(*args, **kwargs)
                    patcher = patch.object(reasoning, "deduce_audited", side_effect=exhaust_horn)
                    expected_error = "rule match attempts exceed limit 1"

                with patcher:
                    result = self.planner.execute_approved(proposal.proposal_id)

                self.assertEqual(result.status, AgentWorkflowStatus.FAILED)
                failed_step = next(step for step in result.steps if step.step_id == "reason")
                self.assertIsNotNone(failed_step.task_id)
                self.assertIsNotNone(failed_step.execution_id)
                task_events = self.store.list_events(task_id=failed_step.task_id)
                operation_failures = [
                    event for event in task_events
                    if event.event_type == "reasoning.operation_failed"
                ]
                self.assertTrue(operation_failures)
                self.assertTrue(any(
                    expected_error in event.payload.get("error", "")
                    for event in operation_failures
                ))
                events = self.store.list_events(correlation_id=workflow_id)
                self.assertEqual(sum(event.event_type == "agent.workflow_failed" for event in events), 1)
                self.assertFalse(any(event.event_type in {
                    "agent.workflow_verification_completed",
                    "agent.workflow_verification_failed",
                    "agent.workflow_verification_inconclusive",
                } for event in events))
                self.assertFalse(any(
                    event.event_type == "agent.workflow_step_started"
                    and event.payload.get("role") == "verifier"
                    for event in events
                ))
                executor_failures = [
                    event for event in events
                    if event.event_type == "agent.workflow_step_failed"
                    and event.payload.get("agent_id") == executor_id
                    and event.payload.get("role") == "executor"
                ]
                self.assertEqual(len(executor_failures), 1)
                self.assertFalse(any(event.event_type == "agent.workflow_completed" for event in events))

                execution_id = failed_step.execution_id
                task_id = failed_step.task_id
                workflow_event_ids = tuple(event.event_id for event in events)
                execution_event_ids = tuple(
                    event.event_id for event in self.store.list_events(correlation_id=execution_id)
                )
                task_event_ids = tuple(event.event_id for event in task_events)
                operation_snapshot = tuple(
                    (item.operation_id, item.status.value, item.result_hash)
                    for item in self.store.list_operations(task_id=task_id)
                )
                self.assertTrue(operation_snapshot)
                self.assertEqual(self.store.integrity_check(), ("ok",))
                self.assertEqual(self.store.foreign_key_check(), ())

                # A new SQLite connection must replay the same FAILED terminal state
                # without re-running the exhausted algorithm or duplicating durable records.
                self.store.close()
                self.store = SQLiteStore(database_path)
                self.factory = AgentFactory(self.root, self.store)
                self.planner = AgentPlanner(self.root, self.store, factory=self.factory)
                replayed = self.planner.execute_approved(proposal.proposal_id)
                self.assertTrue(replayed.duplicate)
                self.assertEqual(replayed.status, AgentWorkflowStatus.FAILED)
                self.assertEqual(replayed.event_id, result.event_id)
                replayed_step = next(step for step in replayed.steps if step.step_id == "reason")
                self.assertEqual(replayed_step.task_id, task_id)
                self.assertEqual(replayed_step.execution_id, execution_id)
                self.assertEqual(
                    tuple(event.event_id for event in self.store.list_events(correlation_id=workflow_id)),
                    workflow_event_ids,
                )
                self.assertEqual(
                    tuple(event.event_id for event in self.store.list_events(correlation_id=execution_id)),
                    execution_event_ids,
                )
                self.assertEqual(
                    tuple(event.event_id for event in self.store.list_events(task_id=task_id)),
                    task_event_ids,
                )
                self.assertEqual(
                    tuple((item.operation_id, item.status.value, item.result_hash)
                          for item in self.store.list_operations(task_id=task_id)),
                    operation_snapshot,
                )
                replayed_events = self.store.list_events(correlation_id=workflow_id)
                self.assertEqual(sum(
                    event.event_type == "agent.workflow_failed" for event in replayed_events
                ), 1)
                self.assertFalse(any(
                    event.event_type == "agent.workflow_step_started"
                    and event.payload.get("role") == "verifier"
                    for event in replayed_events
                ))
                self.assertEqual(self.store.integrity_check(), ("ok",))
                self.assertEqual(self.store.foreign_key_check(), ())


if __name__ == "__main__":
    unittest.main()
