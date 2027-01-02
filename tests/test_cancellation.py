from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from pathlib import Path
from unittest.mock import patch

from origin.agents.factory import AgentFactory, load_agent_spec
from origin.agents.planner import AgentPlanner, AgentPlanStatus
from origin.agents.coordinator import AgentWorkflowStatus
from origin.core.cancellation import CancellationToken, StopController
from origin.core.models import EventRecord, OperationStatus, TaskStatus, VerificationStatus
from origin.core.reasoning import ReasoningEngine
from origin.core.storage import SQLiteStore


ROOT = Path(__file__).resolve().parents[1]


def regression_success():
    return {
        "success": True, "suite_count": 1, "passed": 1, "failed": 0, "skipped": 0,
        "results": [{"suite_id": "stop-control-smoke", "success": True, "checks": []}],
    }


def activate_reference_agents(root: Path, store: SQLiteStore) -> tuple[AgentFactory, AgentPlanner]:
    factory = AgentFactory(root, store)
    for filename in ("math-specialist.json", "math-verifier.json"):
        spec = load_agent_spec(ROOT / "examples" / "agents" / filename)
        candidate = factory.create_candidate(spec)
        with patch("origin.agents.factory.run_regression_suite", return_value=regression_success()):
            tested = factory.validate_candidate(candidate.candidate_id)
        factory.approve_candidate(candidate.candidate_id, approved_by="test", note="Test fixture.")
        factory.activate_candidate(candidate.candidate_id, activated_by="test")
    return factory, AgentPlanner(root, store, factory=factory)


def math_request(request_id: str) -> dict:
    return {
        "request_id": request_id,
        "task_type": "math.evaluate",
        "title": "Проверка STOP",
        "inputs": {"expression": "2+2"},
        "requires_verification": True,
    }


def _prepared_agent_workflow(test_case, temporary, store, request_id):
    root = Path(temporary)
    factory, planner = activate_reference_agents(root, store)
    proposal = planner.propose(math_request(request_id))
    test_case.assertEqual(proposal.status, AgentPlanStatus.PROPOSED)
    planner.approve(proposal.proposal_id, approved_by="test")
    return planner, proposal


class CancellationTokenTests(unittest.TestCase):
    def test_token_is_thread_safe_and_checker_failure_fails_closed(self):
        token = CancellationToken()
        self.assertTrue(token.request_stop(requested_by="test", reason="stop"))
        self.assertFalse(token.request_stop(requested_by="other", reason="ignored"))
        self.assertTrue(token.is_cancelled())
        self.assertEqual(token.reason, "stop")

        guarded = CancellationToken()
        guarded.add_checker(lambda: (_ for _ in ()).throw(RuntimeError("db unavailable")))
        self.assertTrue(guarded.is_cancelled())
        self.assertEqual(guarded.requested_by, "stop_state_check")


class StopControllerTests(unittest.TestCase):
    def test_terminal_success_commit_wins_concurrent_stop_from_second_connection(self):
        with tempfile.TemporaryDirectory() as temporary:
            database_path = Path(temporary) / "terminal-stop-race.sqlite3"
            store = SQLiteStore(database_path)
            stop_store = None
            try:
                planner, proposal = _prepared_agent_workflow(
                    self, temporary, store, "workflow-terminal-stop-cross-connection",
                )
                workflow_id = proposal.plan["workflow_id"]
                stop_store = SQLiteStore(database_path)
                controller = StopController(stop_store)
                terminal_transaction_entered = Event()
                stop_begin_attempted = Event()
                release_terminal = Event()
                stop_store._connection.set_trace_callback(
                    lambda statement: stop_begin_attempted.set()
                    if statement.strip().upper() == "BEGIN IMMEDIATE" else None
                )
                original_publish = planner.coordinator._publish

                def pause_before_terminal_publish(
                    workflow_id_arg, event_type, key, message, payload, **kwargs,
                ):
                    if event_type == "agent.workflow_completed":
                        terminal_transaction_entered.set()
                        if not stop_begin_attempted.wait(timeout=5):
                            raise TimeoutError("Concurrent STOP did not reach SQLite BEGIN IMMEDIATE.")
                        if not release_terminal.wait(timeout=5):
                            raise TimeoutError("Terminal transaction release timed out.")
                    return original_publish(
                        workflow_id_arg, event_type, key, message, payload, **kwargs,
                    )

                def request_stop():
                    return controller.request_stop(
                        workflow_id, requested_by="external_tui",
                        reason="Concurrent STOP while terminal commit holds SQLite write lock.",
                    )

                with patch.object(
                    planner.coordinator, "_publish", pause_before_terminal_publish,
                ):
                    with ThreadPoolExecutor(max_workers=2) as executor:
                        workflow_future = executor.submit(
                            planner.execute_approved, proposal.proposal_id,
                        )
                        self.assertTrue(terminal_transaction_entered.wait(timeout=10))
                        stop_future = executor.submit(request_stop)
                        try:
                            self.assertTrue(stop_begin_attempted.wait(timeout=5))
                            self.assertFalse(stop_future.done())
                        finally:
                            release_terminal.set()
                        result = workflow_future.result(timeout=15)
                        stop_result = stop_future.result(timeout=15)

                self.assertEqual(result.status, AgentWorkflowStatus.SUCCEEDED)
                self.assertFalse(stop_result.accepted)
                self.assertEqual(
                    stop_result.terminal_event_type, "agent.workflow_completed",
                )
                events = store.list_events(correlation_id=workflow_id)
                terminal_types = [
                    item.event_type for item in events
                    if item.event_type in {
                        "agent.workflow_completed", "agent.workflow_failed",
                        "agent.workflow_cancelled",
                    }
                ]
                self.assertEqual(terminal_types, ["agent.workflow_completed"])
                self.assertFalse(any(
                    item.event_type == "agent.workflow_stop_requested" for item in events
                ))
                self.assertEqual(store.integrity_check(), ("ok",))
                self.assertEqual(store.foreign_key_check(), ())
            finally:
                if stop_store is not None:
                    stop_store.close()
                store.close()
    def test_stop_from_second_connection_wins_before_terminal_success_commit(self):
        with tempfile.TemporaryDirectory() as temporary:
            database_path = Path(temporary) / "stop-before-success.sqlite3"
            store = SQLiteStore(database_path)
            stop_store = None
            try:
                planner, proposal = _prepared_agent_workflow(
                    self, temporary, store, "workflow-stop-before-success-cross-connection",
                )
                workflow_id = proposal.plan["workflow_id"]
                stop_store = SQLiteStore(database_path)
                controller = StopController(stop_store)

                def stop_after_verifier(item):
                    if (
                        item.event.event_type == "agent.workflow_step_completed"
                        and item.event.payload.get("step_id") == "verify"
                    ):
                        accepted = controller.request_stop(
                            workflow_id, requested_by="external_tui",
                            reason="Commit STOP from an independent connection before terminal success.",
                        )
                        self.assertTrue(accepted.accepted)

                result = planner.execute_approved(
                    proposal.proposal_id, on_event=stop_after_verifier,
                )
                self.assertEqual(result.status, AgentWorkflowStatus.CANCELLED)
                events = store.list_events(correlation_id=workflow_id)
                event_types = [item.event_type for item in events]
                self.assertIn("agent.workflow_stop_requested", event_types)
                self.assertEqual(event_types.count("agent.workflow_cancelled"), 1)
                self.assertNotIn("agent.workflow_completed", event_types)
                self.assertEqual(store.integrity_check(), ("ok",))
                self.assertEqual(store.foreign_key_check(), ())
            finally:
                if stop_store is not None:
                    stop_store.close()
                store.close()

    def test_concurrent_stop_requests_from_independent_sqlite_connections_are_serializable(self):
        with tempfile.TemporaryDirectory() as temporary:
            database_path = Path(temporary) / "concurrent-stop.sqlite3"
            first_store = SQLiteStore(database_path)
            second_store = SQLiteStore(database_path)
            try:
                controllers = (StopController(first_store), StopController(second_store))
                barrier = Barrier(2)

                def request(controller, actor):
                    barrier.wait(timeout=5)
                    return controller.request_stop(
                        "concurrent-stop-workflow", requested_by=actor,
                        reason="Concurrent external STOP request.",
                    )

                with ThreadPoolExecutor(max_workers=2) as executor:
                    futures = [
                        executor.submit(request, controllers[0], "operator-a"),
                        executor.submit(request, controllers[1], "operator-b"),
                    ]
                    results = [future.result(timeout=10) for future in futures]

                self.assertTrue(all(item.accepted for item in results))
                self.assertEqual(sorted(item.duplicate for item in results), [False, True])
                self.assertEqual(len({item.event_id for item in results}), 1)
                events = first_store.list_events(correlation_id="concurrent-stop-workflow")
                stop_events = [
                    item for item in events if item.event_type == "agent.workflow_stop_requested"
                ]
                self.assertEqual(len(stop_events), 1)
                self.assertEqual(len(stop_events[0].provenance_ids), 1)
                self.assertEqual(first_store.integrity_check(), ("ok",))
                self.assertEqual(first_store.foreign_key_check(), ())
            finally:
                first_store.close()
                second_store.close()
    def test_stop_request_is_durable_idempotent_and_rejected_after_terminal(self):
        from origin.core.events import DurableEventBus
        from origin.core.models import EventRecord
        from datetime import datetime, timezone
        from uuid import uuid4

        with SQLiteStore(":memory:") as store:
            controller = StopController(store)
            first = controller.request_stop(
                "workflow_stop_test", requested_by="operator", reason="Stop before start.",
            )
            second = controller.request_stop(
                "workflow_stop_test", requested_by="operator", reason="Repeat.",
            )
            self.assertTrue(first.accepted)
            self.assertFalse(first.duplicate)
            self.assertTrue(second.accepted)
            self.assertTrue(second.duplicate)
            self.assertEqual(first.event_id, second.event_id)
            self.assertTrue(controller.is_stop_requested("workflow_stop_test"))

            terminal = EventRecord(
                component="agent_coordinator", event_type="agent.workflow_completed",
                event_id=str(uuid4()), occurred_at=datetime.now(timezone.utc),
                correlation_id="workflow_already_done",
                message="done", payload={"status": "succeeded"},
            )
            DurableEventBus(store).publish(terminal)
            rejected = controller.request_stop(
                "workflow_already_done", requested_by="operator", reason="Too late.",
            )
            self.assertFalse(rejected.accepted)
            self.assertEqual(rejected.terminal_event_type, "agent.workflow_completed")

            failed_terminal = EventRecord(
                component="agent_coordinator", event_type="agent.workflow_failed",
                event_id=str(uuid4()), occurred_at=datetime.now(timezone.utc),
                correlation_id="workflow_already_failed",
                message="failed", payload={"status": "failed"},
            )
            DurableEventBus(store).publish(failed_terminal)
            rejected_after_failure = controller.request_stop(
                "workflow_already_failed", requested_by="operator", reason="Too late after failure.",
            )
            self.assertFalse(rejected_after_failure.accepted)
            self.assertEqual(
                rejected_after_failure.terminal_event_type, "agent.workflow_failed",
            )


    def test_conflicting_terminal_history_fails_closed_for_stop_requests(self):
        with SQLiteStore(":memory:") as store:
            controller = StopController(store)
            workflow_id = "workflow-conflicting-terminal-history"
            for event_type, status in (
                ("agent.workflow_completed", "succeeded"),
                ("agent.workflow_failed", "failed"),
            ):
                controller.events.publish(EventRecord(
                    component="agent_coordinator",
                    event_type=event_type,
                    event_id=str(uuid4()),
                    occurred_at=datetime.now(timezone.utc),
                    correlation_id=workflow_id,
                    message="Injected conflicting terminal history.",
                    payload={"workflow_id": workflow_id, "status": status},
                ))

            with self.assertRaisesRegex(ValueError, "Multiple terminal workflow events"):
                controller.get_terminal_event(workflow_id)
            with self.assertRaisesRegex(ValueError, "Multiple terminal workflow events"):
                controller.request_stop(
                    workflow_id, requested_by="operator", reason="Reject inconsistent history.",
                )
            self.assertFalse(controller.is_stop_requested(workflow_id))


class ReasoningCancellationTests(unittest.TestCase):
    def test_stop_between_operations_preserves_completed_output_and_cancels_pending_node(self):
        with SQLiteStore(":memory:") as store:
            engine = ReasoningEngine(store)
            token = CancellationToken()

            def request_stop_after_first(item):
                if (
                    item.event.payload.get("node_id") == "first"
                    and item.event.payload.get("operation_status") == "succeeded"
                ):
                    token.request_stop(requested_by="test", reason="Остановить после первого шага.")

            result = engine.execute({
                "request_id": "reasoning-stop-between-ops",
                "title": "Проверка остановки между операциями",
                "operations": [
                    {"node_id": "first", "capability": "math.evaluate", "arguments": {"expression": "1+1"}},
                    {"node_id": "second", "capability": "math.evaluate", "arguments": {"expression": "2+2"}},
                ],
            }, on_event=request_stop_after_first, cancellation=token)
            self.assertEqual(result.status, TaskStatus.CANCELLED)
            self.assertIn("first", result.outputs)
            self.assertNotIn("second", result.outputs)
            by_node = {item.node_id: item for item in result.operations}
            self.assertEqual(by_node["first"].status, OperationStatus.SUCCEEDED)
            self.assertEqual(by_node["second"].status, OperationStatus.CANCELLED)
            verification = {item.subject_id: item for item in result.verifications}
            self.assertEqual(verification[by_node["second"].operation_id].status, VerificationStatus.NOT_RUN)

    def test_pre_requested_stop_cancels_before_any_operation_and_callback_failure_is_nonfatal(self):
        with SQLiteStore(":memory:") as store:
            engine = ReasoningEngine(store)
            token = CancellationToken()
            token.request_stop(requested_by="test", reason="Stop before start.")

            def broken_callback(_item):
                raise RuntimeError("renderer unavailable")

            result = engine.execute({
                "request_id": "reasoning-stop-before-op",
                "title": "Остановка до операции",
                "operations": [
                    {"node_id": "only", "capability": "math.evaluate", "arguments": {"expression": "9+9"}},
                ],
            }, on_event=broken_callback, cancellation=token)
            self.assertEqual(result.status, TaskStatus.CANCELLED)
            self.assertEqual(len(result.operations), 1)
            self.assertEqual(result.operations[0].status, OperationStatus.CANCELLED)


class AgentWorkflowStopTests(unittest.TestCase):
    def _prepared(self, temporary, store, request_id):
        return _prepared_agent_workflow(self, temporary, store, request_id)

    def test_external_stop_before_workflow_start_prevents_all_agent_steps(self):
        with tempfile.TemporaryDirectory() as temporary, SQLiteStore(":memory:") as store:
            planner, proposal = self._prepared(temporary, store, "workflow-stop-before-start")
            workflow_id = proposal.plan["workflow_id"]
            accepted = StopController(store).request_stop(
                workflow_id, requested_by="external_tui", reason="Не запускать.",
            )
            self.assertTrue(accepted.accepted)
            result = planner.execute_approved(proposal.proposal_id)
            self.assertEqual(result.status, AgentWorkflowStatus.CANCELLED)
            self.assertEqual([item.status for item in result.steps], ["cancelled", "cancelled"])
            events = store.list_events(correlation_id=workflow_id)
            self.assertFalse(any(item.event_type == "agent.workflow_started" for item in events))
            self.assertTrue(any(item.event_type == "agent.workflow_cancelled" for item in events))
            self.assertFalse(any(item.event_type == "agent.execution_started" for item in store.list_events()))
            self.assertEqual(planner.get_proposal(proposal.proposal_id).status, AgentPlanStatus.CANCELLED)
            replay = planner.execute_approved(proposal.proposal_id)
            self.assertEqual(replay.status, AgentWorkflowStatus.CANCELLED)
            self.assertTrue(replay.duplicate)

    def test_stop_between_executor_and_verifier_survives_callback_exception(self):
        with tempfile.TemporaryDirectory() as temporary, SQLiteStore(":memory:") as store:
            planner, proposal = self._prepared(temporary, store, "workflow-stop-between-agents")
            workflow_id = proposal.plan["workflow_id"]
            controller = StopController(store)

            def stop_after_executor(item):
                if (
                    item.event.event_type == "agent.workflow_step_completed"
                    and item.event.payload.get("step_id") == "compute"
                ):
                    controller.request_stop(
                        workflow_id, requested_by="external_tui", reason="Остановить после compute.",
                    )
                    raise RuntimeError("stream renderer failed")

            result = planner.execute_approved(proposal.proposal_id, on_event=stop_after_executor)
            self.assertEqual(result.status, AgentWorkflowStatus.CANCELLED)
            self.assertEqual(result.steps[0].status, "succeeded")
            self.assertEqual(result.steps[1].status, "cancelled")
            events = store.list_events(correlation_id=workflow_id)
            self.assertFalse(any(
                item.event_type == "agent.execution_started"
                and item.payload.get("agent_id") == "math-verifier"
                for item in store.list_events()
            ))
            self.assertTrue(any(item.event_type == "agent.workflow_cancelled" for item in events))

    def test_stop_wins_race_with_final_workflow_success_commit(self):
        with tempfile.TemporaryDirectory() as temporary, SQLiteStore(":memory:") as store:
            planner, proposal = self._prepared(temporary, store, "workflow-stop-before-terminal")
            workflow_id = proposal.plan["workflow_id"]
            controller = StopController(store)

            def stop_after_verifier(item):
                if (
                    item.event.event_type == "agent.workflow_step_completed"
                    and item.event.payload.get("step_id") == "verify"
                ):
                    controller.request_stop(
                        workflow_id, requested_by="external_tui", reason="STOP перед terminal commit.",
                    )

            result = planner.execute_approved(proposal.proposal_id, on_event=stop_after_verifier)
            self.assertEqual(result.status, AgentWorkflowStatus.CANCELLED)
            events = store.list_events(correlation_id=workflow_id)
            self.assertFalse(any(item.event_type == "agent.workflow_completed" for item in events))
            self.assertTrue(any(item.event_type == "agent.workflow_cancelled" for item in events))
            self.assertEqual([item.status for item in result.steps], ["succeeded", "succeeded"])


if __name__ == "__main__":
    unittest.main()
