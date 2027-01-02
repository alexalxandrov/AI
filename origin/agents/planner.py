"""Deterministic agent routing and explicit approval for typed task recipes."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from enum import Enum
from threading import RLock
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from ..core.cancellation import CancellationToken, StopController
from ..core.events import DurableEventBus
from ..core.models import (
    EventRecord, ProvenanceRecord, ProvenanceType,
    TaskEnvelope, TaskGraph, TaskNode, TaskNodeStatus, TaskStatus,
)
from ..core.reasoning import StreamEvent
from ..core.storage import SQLiteStore
from ..core.task_runtime import TaskRuntime, TaskRuntimeError
from .coordinator import AgentCoordinator, AgentWorkflowResult, AgentWorkflowStatus
from .factory import AgentFactory, AgentFactoryError, CandidateStatus
from .recipes import (
    ReasoningRecipeError,
    compile_reasoning_recipe,
    normalize_reasoning_recipe_inputs,
)


AGENT_PLANNER_VERSION = "0.3.0"
MAX_PLAN_REQUEST_BYTES = 16_384
MAX_ACTIVE_CANDIDATES = 64
_AUTONOMY_ORDER = {"A0": 0, "A1": 1, "A2": 2, "A3": 3}


class AgentPlannerError(RuntimeError):
    """Invalid typed task request, proposal state or approval."""


class AgentPlanStatus(str, Enum):
    PROPOSED = "proposed"
    BLOCKED = "blocked"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class AgentPlanProposal:
    proposal_id: str
    request_sha256: str
    plan_sha256: str | None
    status: AgentPlanStatus
    plan: Mapping[str, Any] | None
    selections: tuple[Mapping[str, Any], ...] = ()
    missing_capabilities: tuple[str, ...] = ()
    rejections: tuple[Mapping[str, Any], ...] = ()
    rationale: str = ""
    duplicate: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "proposal_id": self.proposal_id,
            "request_sha256": self.request_sha256,
            "plan_sha256": self.plan_sha256,
            "status": self.status.value,
            "plan": _thaw(self.plan) if self.plan is not None else None,
            "selections": [_thaw(item) for item in self.selections],
            "missing_capabilities": list(self.missing_capabilities),
            "rejections": [_thaw(item) for item in self.rejections],
            "rationale": self.rationale,
            "duplicate": self.duplicate,
        }


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _stable_id(kind: str, value: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"origin-agent-planner:{kind}:{value}"))


def _thaw(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _thaw(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw(item) for item in value]
    if isinstance(value, list):
        return [_thaw(item) for item in value]
    return value


def _text(value: Any, field: str, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip() or len(value) > maximum:
        raise AgentPlannerError(f"{field} must be a non-empty trimmed string (max {maximum}).")
    return value


def _normalise_request(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        raise AgentPlannerError("Task request must be a JSON object.")
    allowed = {"request_id", "task_type", "title", "inputs", "requires_verification"}
    if set(raw) - allowed or not {"task_type", "title", "inputs"} <= set(raw):
        raise AgentPlannerError("Task request has unknown or missing fields.")
    request_id = raw.get("request_id")
    if request_id is not None:
        request_id = _text(request_id, "request_id", 64)
    task_type = _text(raw["task_type"], "task_type", 64)
    title = _text(raw["title"], "title", 160)
    inputs = raw["inputs"]
    if not isinstance(inputs, Mapping):
        raise AgentPlannerError("inputs must be an object.")
    requires_verification = raw.get("requires_verification", True)
    if not isinstance(requires_verification, bool):
        raise AgentPlannerError("requires_verification must be boolean.")
    if task_type == "math.evaluate":
        if set(inputs) != {"expression"}:
            raise AgentPlannerError("math.evaluate inputs must contain exactly one field: expression.")
        normalized_inputs = {"expression": _text(inputs["expression"], "inputs.expression", 4096)}
    else:
        # These four capabilities always run their independent audited solver
        # path. Disabling verification for a recipe would weaken its contract.
        if not requires_verification:
            raise AgentPlannerError("Independent verification cannot be disabled for a reasoning recipe.")
        try:
            compile_reasoning_recipe({
                **({"request_id": request_id} if request_id is not None else {}),
                "task_type": task_type,
                "title": title,
                "inputs": dict(inputs),
            })
        except ReasoningRecipeError as exc:
            raise AgentPlannerError(str(exc)) from exc
        normalized_inputs = dict(inputs)
    normalized = {
        "task_type": task_type,
        "title": title,
        "inputs": normalized_inputs,
        "requires_verification": requires_verification,
    }
    if request_id is not None:
        normalized["request_id"] = request_id
    if len(_canonical(normalized).encode("utf-8")) > MAX_PLAN_REQUEST_BYTES:
        raise AgentPlannerError("Task request exceeds the configured size limit.")
    return normalized


def _executor_operations() -> list[dict[str, Any]]:
    return [{
        "node_id": "calculate",
        "capability": "math.evaluate",
        "arguments": {"expression": {"$input": "expression"}},
    }]


def _executor_bindings() -> dict[str, Any]:
    return {
        "numerator": {"$ref": "calculate", "path": ["numerator"]},
        "denominator": {"$ref": "calculate", "path": ["denominator"]},
    }


def _verifier_operations() -> list[dict[str, Any]]:
    return [{
        "node_id": "verify_rational",
        "capability": "math.verify_rational",
        "arguments": {
            "expression": {"$input": "expression"},
            "numerator": {"$input": "numerator"},
            "denominator": {"$input": "denominator"},
            "output_sha256": {"$input": "output_sha256"},
        },
    }]


def _verifier_bindings() -> dict[str, Any]:
    return {
        "verdict": {"$ref": "verify_rational", "path": ["verdict"]},
        "checked_output_sha256": {"$ref": "verify_rational", "path": ["checked_output_sha256"]},
        "evidence": {"$ref": "verify_rational", "path": ["evidence"]},
        "method_id": {"$ref": "verify_rational", "path": ["method_id"]},
    }


class AgentPlanner:
    """Select active agents for a bounded typed recipe, then require explicit approval."""

    def __init__(
        self,
        root: str,
        store: SQLiteStore,
        *,
        factory: AgentFactory | None = None,
        coordinator: AgentCoordinator | None = None,
    ) -> None:
        self.root = root
        self.store = store
        self.factory = factory or AgentFactory(root, store)
        self.coordinator = coordinator or AgentCoordinator(root, store, factory=self.factory)
        self.events = DurableEventBus(store)
        self.stop_controller = StopController(store)
        self.task_runtime = TaskRuntime(store)
        self._lock = RLock()

    def _ensure_task_runtime_task(
        self, request: Mapping[str, Any], proposal_id: str,
    ) -> TaskEnvelope:
        task_id = _stable_id("planner_task", proposal_id)
        existing = self.task_runtime.get_task(task_id)
        task = TaskEnvelope(
            source_text=_canonical(request),
            request_source="user",
            task_type=request["task_type"],
            goal=request["title"],
            task_id=task_id,
            correlation_id=proposal_id,
            inputs=request["inputs"],
            acceptance_criteria=(
                "Исполнение возможно только после явного одобрения плана.",
                "Результат должен пройти независимую проверку.",
            ) if request["requires_verification"] else (
                "Исполнение возможно только после явного одобрения плана.",
            ),
            budget={"max_plan_request_bytes": MAX_PLAN_REQUEST_BYTES},
            created_at=existing.created_at if existing is not None else _now(),
        )
        if existing is not None:
            stored = existing.to_dict()
            requested = task.to_dict()
            stored.pop("status", None)
            requested.pop("status", None)
            if stored != requested:
                raise AgentPlannerError(
                    "Planner task identity is already bound to different immutable request data."
                )
        self.task_runtime.submit_task(task)
        return task

    def _save_task_runtime_graph(
        self, task: TaskEnvelope, plan: Mapping[str, Any],
    ) -> None:
        pins = plan.get("agent_pins", {})
        # Task-node IDs are globally unique in SQLite, not scoped by graph_id.
        # Planner step IDs (for example "compute") are recipe-local, so namespace
        # them by the durable task identity and remap every dependency consistently.
        node_ids = {
            step["step_id"]: _stable_id(
                "planner_task_node", f"{task.task_id}:{step['step_id']}"
            )
            for step in plan["steps"]
        }
        nodes = []
        for step in plan["steps"]:
            pin = pins.get(step["agent_id"], {})
            nodes.append(TaskNode(
                node_id=node_ids[step["step_id"]],
                node_type=f"agent_{step.get('role', 'executor')}",
                title=step["step_id"],
                objective=f"Выполнить шаг {step['step_id']} и передать результат по контракту.",
                dependencies=tuple(node_ids[item] for item in step.get("depends_on", ())),
                metadata={
                    "planner_step_id": step["step_id"],
                    "agent_id": step["agent_id"],
                    "role": step.get("role", "executor"),
                    "candidate_id": pin.get("candidate_id"),
                    "agent_version": pin.get("version"),
                    "spec_sha256": pin.get("spec_sha256"),
                    "capability_ids": list(pin.get("capability_ids", ())),
                    "requires_verification": bool(step.get("requires_verification", False)),
                    "operation_count": len(step.get("operations", ())),
                },
            ))
        graph = TaskGraph(
            task_id=task.task_id,
            graph_id=_stable_id("planner_task_graph", task.task_id),
            nodes=tuple(nodes),
            created_at=task.created_at,
        )
        self.task_runtime.save_task_graph(graph)

    def _sync_task_node_status(self, proposal_id: str, source_event: EventRecord) -> None:
        if source_event.event_type.startswith("agent.workflow_"):
            task_id = _stable_id("planner_task", proposal_id)
            try:
                self.task_runtime.link_workflow_event(task_id, source_event)
            except TaskRuntimeError as exc:
                raise AgentPlannerError(
                    f"Cannot link coordinator event {source_event.event_id!r} to task trace: {exc}"
                ) from exc
        status_by_event = {
            "agent.workflow_step_started": TaskNodeStatus.RUNNING,
            "agent.workflow_step_completed": TaskNodeStatus.SUCCEEDED,
            "agent.workflow_step_failed": TaskNodeStatus.FAILED,
            "agent.workflow_step_cancelled": TaskNodeStatus.CANCELLED,
        }
        target = status_by_event.get(source_event.event_type)
        step_id = source_event.payload.get("step_id")
        if target is None or not isinstance(step_id, str):
            return
        task_id = _stable_id("planner_task", proposal_id)
        trace = self.task_runtime.get_trace(task_id)
        node = next((
            node for graph in trace.graphs for node in graph.nodes
            if node.metadata.get("planner_step_id") == step_id
        ), None)
        if node is None:
            raise AgentPlannerError(
                f"Task graph has no node for coordinator step {step_id!r}."
            )
        try:
            self.task_runtime.record_node_status(
                task_id, node.node_id, target,
                source_event_id=source_event.event_id,
                source_event_type=source_event.event_type,
                reason=source_event.payload.get("error") or source_event.payload.get("reason"),
            )
        except TaskRuntimeError as exc:
            raise AgentPlannerError(
                f"Cannot persist task node {step_id!r} status {target.value}: {exc}"
            ) from exc

    def _reconcile_task_node_statuses(self, proposal_id: str) -> None:
        proposal = self.get_proposal(proposal_id)
        if proposal.plan is None:
            return
        workflow_id = proposal.plan["workflow_id"]
        for event in self.store.list_events(correlation_id=workflow_id):
            if event.event_type.startswith("agent.workflow_"):
                self._sync_task_node_status(proposal_id, event)

    def _transition_task_runtime(
        self, proposal_id: str, status: TaskStatus, *, reason: str,
    ) -> None:
        task_id = _stable_id("planner_task", proposal_id)
        try:
            current = self.task_runtime.get_task(task_id)
            if current is None:
                raise AgentPlannerError("Planner task intake record is missing.")
            if current.status is status:
                return
            self.task_runtime.transition_task(task_id, status, reason=reason)
        except TaskRuntimeError as exc:
            raise AgentPlannerError(
                f"Cannot reconcile Planner task lifecycle to {status.value}: {exc}"
            ) from exc

    def _publish(
        self,
        proposal_id: str,
        event_type: str,
        key: str,
        message: str,
        payload: Mapping[str, Any],
        *,
        provenance: ProvenanceRecord | None = None,
        on_event: Callable[[StreamEvent], None] | None = None,
    ) -> EventRecord:
        event_id = _stable_id(event_type, f"{proposal_id}:{key}")
        existing = next(
            (
                item for item in self.store.list_events(correlation_id=proposal_id)
                if item.event_id == event_id
            ),
            None,
        )
        if existing is not None:
            if (
                existing.event_type != event_type
                or _canonical(_thaw(existing.payload)) != _canonical(dict(payload))
            ):
                raise AgentPlannerError("A durable planner event conflicts with the immutable proposal replay.")
            return existing
        event = EventRecord(
            component="agent_planner",
            event_type=event_type,
            event_id=event_id,
            occurred_at=_now(),
            correlation_id=proposal_id,
            message=message,
            payload=dict(payload),
            provenance_ids=(provenance.provenance_id,) if provenance is not None else (),
        )
        with self.store.transaction():
            if provenance is not None:
                self.store.save_provenance(provenance)
            receipt = self.events.publish(event)
        if on_event is not None:
            try:
                on_event(StreamEvent(receipt.sequence, event))
            except Exception:
                # Planner events are durable; a presentation callback cannot block STOP.
                pass
        return event

    def _active_candidates(
        self,
        capability_id: str,
        *,
        proposal_id: str,
        request_sha256: str,
        step_id: str,
        sample_inputs: Mapping[str, Any],
        operations: list[Mapping[str, Any]],
        sample_output: Mapping[str, Any],
        on_event: Callable[[StreamEvent], None] | None = None,
    ) -> tuple[list[tuple[Any, dict[str, Any], set[str]]], list[dict[str, str]]]:
        matches: list[tuple[Any, dict[str, Any], set[str]]] = []
        rejections: list[dict[str, str]] = []
        candidates = [
            item for item in self.factory.list_candidates()
            if item.status is CandidateStatus.ACTIVE
        ]
        if len(candidates) > MAX_ACTIVE_CANDIDATES:
            raise AgentPlannerError("Active candidate registry exceeds planner v0 limit.")
        for candidate in candidates:
            capability_ids = {item.capability_id for item in candidate.spec.capabilities}
            if capability_id not in capability_ids:
                continue
            active = self.factory.get_active_agent(candidate.spec.agent_id)
            if (
                active is None
                or active["pointer"]["candidate_id"] != candidate.candidate_id
                or active["artifact"]["spec_sha256"] != candidate.spec.spec_sha256
            ):
                reason = "active pointer does not match the immutable candidate"
                rejections.append({
                    "candidate_id": candidate.candidate_id,
                    "agent_id": candidate.spec.agent_id,
                    "reason": reason,
                })
                self._publish(
                    proposal_id, "agent.plan_candidate_checked",
                    f"candidate:{step_id}:{candidate.candidate_id}",
                    f"Кандидат {candidate.spec.agent_id} отклонён: active pointer не совпадает.",
                    {
                        "proposal_id": proposal_id, "request_sha256": request_sha256,
                        "step_id": step_id, "candidate_id": candidate.candidate_id,
                        "agent_id": candidate.spec.agent_id, "capability_id": capability_id,
                        "candidate_status": "rejected", "reason": reason,
                    },
                    on_event=on_event,
                )
                continue
            try:
                self.factory.prepare_execution_request(
                    candidate.spec.agent_id, sample_inputs, operations, title="Planner contract preflight",
                )
                self.factory.validate_agent_output(candidate.spec.agent_id, sample_output)
            except AgentFactoryError as exc:
                reason = f"{type(exc).__name__}: {str(exc)[:300]}"
                rejections.append({
                    "candidate_id": candidate.candidate_id,
                    "agent_id": candidate.spec.agent_id,
                    "reason": reason,
                })
                self._publish(
                    proposal_id, "agent.plan_candidate_checked",
                    f"candidate:{step_id}:{candidate.candidate_id}",
                    f"Кандидат {candidate.spec.agent_id} не прошёл проверку контрактов.",
                    {
                        "proposal_id": proposal_id, "request_sha256": request_sha256,
                        "step_id": step_id, "candidate_id": candidate.candidate_id,
                        "agent_id": candidate.spec.agent_id, "capability_id": capability_id,
                        "candidate_status": "rejected", "reason": reason,
                    },
                    on_event=on_event,
                )
                continue
            self._publish(
                proposal_id, "agent.plan_candidate_checked",
                f"candidate:{step_id}:{candidate.candidate_id}",
                f"Кандидат {candidate.spec.agent_id} прошёл проверку capability и contracts.",
                {
                    "proposal_id": proposal_id, "request_sha256": request_sha256,
                    "step_id": step_id, "candidate_id": candidate.candidate_id,
                    "agent_id": candidate.spec.agent_id, "capability_id": capability_id,
                    "candidate_status": "accepted",
                    "autonomy_level": candidate.spec.autonomy_level,
                    "spec_sha256": candidate.spec.spec_sha256,
                },
                on_event=on_event,
            )
            matches.append((candidate, active, capability_ids))
        matches.sort(key=lambda item: (
            _AUTONOMY_ORDER.get(item[0].spec.autonomy_level, 99),
            item[0].spec.agent_id,
            item[0].candidate_id,
        ))
        return matches, rejections

    def _build_recipe_proposal(
        self, request: Mapping[str, Any], proposal_id: str, request_sha256: str,
        *, on_event: Callable[[StreamEvent], None] | None = None,
    ) -> tuple[dict[str, Any] | None, str | None, list[dict[str, Any]], list[str], list[dict[str, str]], str]:
        compiled = compile_reasoning_recipe({
            "task_type": request["task_type"],
            "title": request["title"],
            "inputs": dict(request["inputs"]),
        })
        executor_operation = dict(compiled["operations"][0])
        executor_capability = executor_operation["capability"]
        verifier_capability = {
            "equation": "math.verify_equation",
            "propositional_logic": "logic.verify_propositional",
            "horn_deduction": "logic.verify_horn",
            "graph_path": "graph.verify_shortest_path",
        }[request["task_type"]]
        typed_inputs = normalize_reasoning_recipe_inputs(request["task_type"], request["inputs"])
        verifier_input_keys = tuple(typed_inputs)
        executor_sample_output = {"result": {}}
        executors, executor_rejections = self._active_candidates(
            executor_capability,
            proposal_id=proposal_id, request_sha256=request_sha256,
            step_id="reason", sample_inputs=typed_inputs,
            operations=[executor_operation], sample_output=executor_sample_output,
            on_event=on_event,
        )
        verifier_sample_inputs = {
            **typed_inputs,
            "claimed_output": {"result": {}},
            "output_sha256": "0" * 64,
        }
        verifier_arguments = {
            key: {"$input": key} for key in verifier_input_keys
        }
        verifier_arguments.update({
            "claimed_output": {"$input": "claimed_output"},
            "output_sha256": {"$input": "output_sha256"},
        })
        verifier_operation = {
            "node_id": "verify",
            "capability": verifier_capability,
            "arguments": verifier_arguments,
        }
        verifier_sample_output = {
            "verdict": "passed",
            "checked_output_sha256": "0" * 64,
            "evidence": "independent sample verification",
            "method_id": "independent_recipe_oracle.v1",
        }
        verifiers, verifier_rejections = self._active_candidates(
            verifier_capability,
            proposal_id=proposal_id, request_sha256=request_sha256,
            step_id="verify", sample_inputs=verifier_sample_inputs,
            operations=[verifier_operation], sample_output=verifier_sample_output,
            on_event=on_event,
        )
        rejections = [*executor_rejections, *verifier_rejections]
        if not executors or not verifiers:
            missing = []
            if not executors:
                missing.append(executor_capability)
            if not verifiers:
                missing.append(verifier_capability)
            return None, None, [], missing, rejections, (
                "Не найдена полная пара активных исполнителя и независимого verifier. "
                f"Требуются capabilities {executor_capability} и {verifier_capability}. "
                "Подготовить, проверить, отдельно одобрить и активировать недостающего кандидата."
            )
        pair = next((
            (executor, verifier)
            for executor in executors
            for verifier in verifiers
            if executor[0].spec.agent_id != verifier[0].spec.agent_id
            and executor[0].candidate_id != verifier[0].candidate_id
            and executor[0].spec.spec_sha256 != verifier[0].spec.spec_sha256
            and executor[2].isdisjoint(verifier[2])
        ), None)
        if pair is None:
            return None, None, [], ["independent_verifier_pair"], rejections, (
                "Независимый verifier должен иметь отдельные agent identity, immutable candidate/spec "
                "и непересекающийся capability set. Ни одна активная пара не удовлетворяет этим условиям."
            )
        (executor, _executor_active, executor_capabilities), (
            verifier, _verifier_active, verifier_capabilities
        ) = pair
        rationale = (
            f"Для {executor_capability} выбрана минимальная совместимая autonomy-пара: "
            f"{executor.spec.agent_id} → {verifier.spec.agent_id}. "
            "Verifier повторно вычисляет результат независимым oracle и сверяет точный output SHA-256."
        )
        selections = []
        for step_id, candidate, capabilities, role in (
            ("reason", executor, executor_capabilities, "executor"),
            ("verify", verifier, verifier_capabilities, "verifier"),
        ):
            selections.append({
                "step_id": step_id, "role": role,
                "agent_id": candidate.spec.agent_id,
                "candidate_id": candidate.candidate_id,
                "version": candidate.spec.version,
                "spec_sha256": candidate.spec.spec_sha256,
                "capability_ids": sorted(capabilities),
                "autonomy_level": candidate.spec.autonomy_level,
                "rationale": rationale,
            })
        workflow_id = "workflow_" + proposal_id.removeprefix("proposal_")
        plan = {
            "workflow_id": workflow_id,
            "title": request["title"],
            "steps": [
                {
                    "step_id": "reason",
                    "agent_id": executor.spec.agent_id,
                    "role": "executor",
                    "requires_verification": True,
                    "inputs": dict(typed_inputs),
                    "operations": [executor_operation],
                    "output_bindings": {"result": {"$ref": "reason", "path": []}},
                },
                {
                    "step_id": "verify",
                    "agent_id": verifier.spec.agent_id,
                    "role": "verifier",
                    "verifies": "reason",
                    "depends_on": ["reason"],
                    "requires_verification": False,
                    "inputs": {
                        **typed_inputs,
                        "claimed_output": {"$workflow_ref": "reason", "path": []},
                        "output_sha256": {"$workflow_ref": "reason", "path": ["$meta", "output_sha256"]},
                    },
                    "operations": [verifier_operation],
                    "output_bindings": {
                        "verdict": {"$ref": "verify", "path": ["verdict"]},
                        "checked_output_sha256": {"$ref": "verify", "path": ["checked_output_sha256"]},
                        "evidence": {"$ref": "verify", "path": ["evidence"]},
                        "method_id": {"$ref": "verify", "path": ["method_id"]},
                    },
                },
            ],
            "agent_pins": {
                executor.spec.agent_id: {
                    "candidate_id": executor.candidate_id,
                    "version": executor.spec.version,
                    "spec_sha256": executor.spec.spec_sha256,
                    "capability_ids": sorted(executor_capabilities),
                },
                verifier.spec.agent_id: {
                    "candidate_id": verifier.candidate_id,
                    "version": verifier.spec.version,
                    "spec_sha256": verifier.spec.spec_sha256,
                    "capability_ids": sorted(verifier_capabilities),
                },
            },
        }
        return plan, _digest(plan), selections, [], rejections, rationale

    def _build_proposal(
        self, request: Mapping[str, Any], proposal_id: str, request_sha256: str,
        *, on_event: Callable[[StreamEvent], None] | None = None,
    ) -> tuple[dict[str, Any] | None, str | None, list[dict[str, Any]], list[str], list[dict[str, str]], str]:
        if request["task_type"] in {"equation", "propositional_logic", "horn_deduction", "graph_path"}:
            return self._build_recipe_proposal(
                request, proposal_id, request_sha256, on_event=on_event,
            )
        executor_inputs = dict(request["inputs"])
        executor_ops = _executor_operations()
        executor_sample_output = {"numerator": 0, "denominator": 1}
        executors, executor_rejections = self._active_candidates(
            "math.evaluate",
            proposal_id=proposal_id, request_sha256=request_sha256, step_id="compute",
            sample_inputs=executor_inputs,
            operations=executor_ops,
            sample_output=executor_sample_output,
            on_event=on_event,
        )
        rejections = list(executor_rejections)
        if not executors:
            return None, None, [], ["math.evaluate"], rejections, (
                "Нет активного агента с capability math.evaluate и совместимыми input/output contracts. "
                "Рекомендация: подготовить отдельного math.evaluate candidate, проверить его и запросить approval до activation."
            )

        selected: list[tuple[str, Any, dict[str, Any], set[str], str]] = []
        missing: list[str] = []
        if request["requires_verification"]:
            verifier_inputs = {
                "expression": request["inputs"]["expression"],
                "numerator": 0,
                "denominator": 1,
                "output_sha256": "0" * 64,
            }
            verifier_ops = _verifier_operations()
            verifier_sample_output = {
                "verdict": "passed",
                "checked_output_sha256": "0" * 64,
                "evidence": "sample verifier evidence",
                "method_id": "stdlib_fraction_oracle.v1",
            }
            verifiers, verifier_rejections = self._active_candidates(
                "math.verify_rational",
                proposal_id=proposal_id, request_sha256=request_sha256, step_id="verify",
                sample_inputs=verifier_inputs,
                operations=verifier_ops,
                sample_output=verifier_sample_output,
                on_event=on_event,
            )
            rejections.extend(verifier_rejections)
            pair = next(
                (
                    (executor, verifier)
                    for executor in executors
                    for verifier in verifiers
                    if executor[0].spec.agent_id != verifier[0].spec.agent_id
                    and executor[0].candidate_id != verifier[0].candidate_id
                    and executor[0].spec.spec_sha256 != verifier[0].spec.spec_sha256
                    and executor[2].isdisjoint(verifier[2])
                ),
                None,
            )
            if pair is None:
                missing.append("independent_verifier_pair")
                return None, None, [], missing, rejections, (
                    "Не найден отдельный активный verifier с непересекающейся capability. "
                    "Рекомендация: подготовить отдельного math.verify_rational candidate и запросить approval до activation."
                )
            selected.append(("compute", *pair[0], "Исполнитель: активный агент объявляет math.evaluate; контракты прошли preflight."))
            selected.append(("verify", *pair[1], "Верификатор: отдельный агент с capability math.verify_rational и независимым методом."))
        else:
            executor = executors[0]
            selected.append(("compute", *executor, "Исполнитель: минимальный autonomy level среди совместимых активных агентов."))

        workflow_id = "workflow_" + proposal_id.removeprefix("proposal_")
        steps: list[dict[str, Any]] = []
        if request["requires_verification"]:
            steps.append({
                "step_id": "verify",
                "agent_id": selected[1][1].spec.agent_id,
                "role": "verifier",
                "verifies": "compute",
                "depends_on": ["compute"],
                "inputs": {
                    "expression": request["inputs"]["expression"],
                    "numerator": {"$workflow_ref": "compute", "path": ["numerator"]},
                    "denominator": {"$workflow_ref": "compute", "path": ["denominator"]},
                    "output_sha256": {"$workflow_ref": "compute", "path": ["$meta", "output_sha256"]},
                },
                "operations": _verifier_operations(),
                "output_bindings": _verifier_bindings(),
            })
        steps.append({
            "step_id": "compute",
            "agent_id": selected[0][1].spec.agent_id,
            "requires_verification": request["requires_verification"],
            "inputs": executor_inputs,
            "operations": executor_ops,
            "output_bindings": _executor_bindings(),
        })
        agent_pins = {
            candidate.spec.agent_id: {
                "candidate_id": candidate.candidate_id,
                "version": candidate.spec.version,
                "spec_sha256": candidate.spec.spec_sha256,
                "capability_ids": sorted(capability_ids),
            }
            for _step_id, candidate, _active, capability_ids, _rationale in selected
        }
        plan = {
            "workflow_id": workflow_id, "title": request["title"],
            "steps": steps, "agent_pins": agent_pins,
        }
        selections = []
        for step_id, candidate, active, capability_ids, rationale in selected:
            selections.append({
                "step_id": step_id,
                "agent_id": candidate.spec.agent_id,
                "candidate_id": candidate.candidate_id,
                "version": candidate.spec.version,
                "spec_sha256": candidate.spec.spec_sha256,
                "capability_ids": sorted(capability_ids),
                "autonomy_level": candidate.spec.autonomy_level,
                "rationale": rationale,
            })
        rationale = (
            "План построен по типизированной recipe math.evaluate; активные версии закреплены. "
            + ("Добавлен обязательный отдельный verifier gate." if request["requires_verification"]
               else "Независимая проверка отключена по запросу.")
        )
        return plan, _digest(plan), selections, missing, rejections, rationale

    def _proposal_from_events(self, proposal_id: str, events: tuple[EventRecord, ...], *, duplicate: bool = False) -> AgentPlanProposal:
        start = next(
            (
                event for event in events
                if event.event_type in {"agent.plan_proposed", "agent.plan_blocked"}
            ),
            None,
        )
        if start is None:
            raise AgentPlannerError(f"Proposal {proposal_id!r} does not exist.")
        payload = start.payload
        status = (
            AgentPlanStatus.BLOCKED if start.event_type == "agent.plan_blocked"
            else AgentPlanStatus.PROPOSED
        )
        for event in events:
            if event.event_type == "agent.plan_approved":
                status = AgentPlanStatus.APPROVED
            elif event.event_type == "agent.plan_rejected":
                status = AgentPlanStatus.REJECTED
            elif event.event_type in {"agent.plan_cancelled", "agent.plan_execution_cancelled"}:
                status = AgentPlanStatus.CANCELLED
            elif event.event_type == "agent.plan_execution_started":
                status = AgentPlanStatus.RUNNING
            elif event.event_type == "agent.plan_completed":
                status = AgentPlanStatus.COMPLETED
            elif event.event_type == "agent.plan_failed":
                status = AgentPlanStatus.FAILED
        return AgentPlanProposal(
            proposal_id=proposal_id,
            request_sha256=payload["request_sha256"],
            plan_sha256=payload.get("plan_sha256"),
            status=status,
            plan=payload.get("plan"),
            selections=tuple(payload.get("selections", ())),
            missing_capabilities=tuple(payload.get("missing_capabilities", ())),
            rejections=tuple(payload.get("rejections", ())),
            rationale=payload.get("rationale", ""),
            duplicate=duplicate,
        )

    def get_proposal(self, proposal_id: str) -> AgentPlanProposal:
        if not isinstance(proposal_id, str) or not proposal_id.startswith("proposal_"):
            raise AgentPlannerError("Invalid proposal_id.")
        return self._proposal_from_events(
            proposal_id, self.store.list_events(correlation_id=proposal_id),
        )

    def propose(
        self,
        request: Mapping[str, Any],
        *,
        on_event: Callable[[StreamEvent], None] | None = None,
    ) -> AgentPlanProposal:
        normalized = _normalise_request(request)
        request_sha256 = _digest(normalized)
        request_key = normalized.get("request_id", request_sha256)
        proposal_id = "proposal_" + hashlib.sha256(request_key.encode("utf-8")).hexdigest()[:24]
        with self._lock:
            existing_events = self.store.list_events(correlation_id=proposal_id)
            existing_terminal = any(
                event.event_type in {"agent.plan_proposed", "agent.plan_blocked"}
                for event in existing_events
            )
            if existing_terminal:
                existing = self._proposal_from_events(proposal_id, existing_events, duplicate=True)
                if existing.request_sha256 != request_sha256:
                    raise AgentPlannerError("request_id is already bound to different immutable task content.")
                return existing
            for event in existing_events:
                prior_hash = event.payload.get("request_sha256")
                if prior_hash is not None and prior_hash != request_sha256:
                    raise AgentPlannerError("request_id is already bound to a different in-progress task.")
            task = self._ensure_task_runtime_task(normalized, proposal_id)
            task_id = task.task_id
            self._publish(
                proposal_id, "agent.plan_scan_started", "scan-start",
                "Начата проверка активных агентов, capabilities и contracts.",
                {
                    "proposal_id": proposal_id, "task_id": task_id,
                    "request_sha256": request_sha256,
                    "task_type": normalized["task_type"], "status": "scanning",
                },
                on_event=on_event,
            )
            plan, plan_sha256, selections, missing, rejections, rationale = self._build_proposal(
                normalized, proposal_id, request_sha256, on_event=on_event,
            )
            for selection in selections:
                self._publish(
                    proposal_id, "agent.plan_agent_selected",
                    f"selected:{selection['step_id']}",
                    f"Выбран агент {selection['agent_id']} v{selection['version']} для {selection['step_id']}.",
                    {
                        "proposal_id": proposal_id, "request_sha256": request_sha256,
                        "selection": selection, "status": "selected",
                    },
                    on_event=on_event,
                )
            if plan is not None:
                self._publish(
                    proposal_id, "agent.plan_dag_built", "dag-built",
                    "Построен workflow DAG; проверены зависимости и agent version pins.",
                    {
                        "proposal_id": proposal_id, "request_sha256": request_sha256,
                        "plan_sha256": plan_sha256, "step_ids": [item["step_id"] for item in plan["steps"]],
                        "agent_pins": plan["agent_pins"], "status": "built",
                    },
                    on_event=on_event,
                )
            blocked = plan is None
            if plan is not None:
                self._save_task_runtime_graph(task, plan)
            else:
                self._transition_task_runtime(
                    proposal_id, TaskStatus.BLOCKED,
                    reason="Не найдены совместимые активные агенты или независимый verifier.",
                )
            provenance = ProvenanceRecord(
                subject_type="agent_plan_proposal",
                subject_id=proposal_id,
                origin_type=ProvenanceType.USER_INPUT,
                source=f"typed_task_request:{request_sha256}",
                provenance_id=_stable_id("proposal_provenance", proposal_id),
                method="AgentPlanner.propose",
                method_version=AGENT_PLANNER_VERSION,
                artifact_sha256=plan_sha256 or request_sha256,
                details={
                    "request_sha256": request_sha256,
                    "task_type": normalized["task_type"],
                    "selected_agent_ids": [item["agent_id"] for item in selections],
                    "missing_capabilities": missing,
                },
                created_at=_now(),
            )
            event_type = "agent.plan_blocked" if blocked else "agent.plan_proposed"
            self._publish(
                proposal_id, event_type, "proposal",
                "План заблокирован: отсутствуют совместимые активные агенты."
                if blocked else "Сформировано предложение workflow; требуется явное одобрение.",
                {
                    "proposal_id": proposal_id,
                    "task_id": task_id,
                    "request_sha256": request_sha256,
                    "task_type": normalized["task_type"],
                    "title": normalized["title"],
                    "plan": plan,
                    "plan_sha256": plan_sha256,
                    "selections": selections,
                    "missing_capabilities": missing,
                    "rejections": rejections,
                    "rationale": rationale,
                    "status": "blocked" if blocked else "proposed",
                },
                provenance=provenance,
                on_event=on_event,
            )
            return self.get_proposal(proposal_id)

    def _assert_active_pins(self, plan_data: Mapping[str, Any], *, phase: str) -> None:
        for agent_id, expected_pin in plan_data.get("agent_pins", {}).items():
            active = self.factory.get_active_agent(agent_id)
            if (
                active is None
                or active["pointer"]["candidate_id"] != expected_pin["candidate_id"]
                or active["pointer"]["version"] != expected_pin["version"]
                or active["artifact"]["spec_sha256"] != expected_pin["spec_sha256"]
                or sorted(
                    item["capability_id"] for item in active["artifact"]["spec"]["capabilities"]
                ) != sorted(expected_pin["capability_ids"])
            ):
                raise AgentPlannerError(
                    f"Active agent {agent_id!r} changed after {phase}; create a new proposal."
                )

    def approve(
        self,
        proposal_id: str,
        *,
        approved_by: str,
        note: str = "Explicit user approval.",
        on_event: Callable[[StreamEvent], None] | None = None,
    ) -> AgentPlanProposal:
        actor = _text(approved_by, "approved_by", 128)
        approval_note = _text(note, "note", 500)
        with self._lock:
            proposal = self.get_proposal(proposal_id)
            if proposal.status is AgentPlanStatus.APPROVED:
                return replace(proposal, duplicate=True)
            if proposal.status is not AgentPlanStatus.PROPOSED or proposal.plan is None:
                raise AgentPlannerError(f"Proposal cannot be approved from status {proposal.status.value}.")
            plan_data = _thaw(proposal.plan)
            if _digest(plan_data) != proposal.plan_sha256:
                raise AgentPlannerError("Proposal plan hash does not match its immutable contents.")
            self._assert_active_pins(plan_data, phase="proposal")
            provenance = ProvenanceRecord(
                subject_type="agent_plan_approval",
                subject_id=proposal_id,
                origin_type=ProvenanceType.USER_INPUT,
                source=f"approved_by:{actor}",
                provenance_id=_stable_id("approval_provenance", proposal_id),
                method="AgentPlanner.approve",
                method_version=AGENT_PLANNER_VERSION,
                parent_ids=(_stable_id("proposal_provenance", proposal_id),),
                artifact_sha256=proposal.plan_sha256,
                details={"approved_by": actor, "note": approval_note, "plan_sha256": proposal.plan_sha256},
                created_at=_now(),
            )
            self._publish(
                proposal_id, "agent.plan_approved", "approval",
                f"План одобрен: {actor}. Исполнение ещё не началось.",
                {
                    "proposal_id": proposal_id, "approved_by": actor,
                    "note": approval_note, "plan_sha256": proposal.plan_sha256,
                    "status": "approved",
                },
                provenance=provenance, on_event=on_event,
            )
            return self.get_proposal(proposal_id)

    def reject(
        self,
        proposal_id: str,
        *,
        rejected_by: str,
        reason: str,
        on_event: Callable[[StreamEvent], None] | None = None,
    ) -> AgentPlanProposal:
        actor = _text(rejected_by, "rejected_by", 128)
        rejection_reason = _text(reason, "reason", 500)
        with self._lock:
            proposal = self.get_proposal(proposal_id)
            if proposal.status is AgentPlanStatus.REJECTED:
                return replace(proposal, duplicate=True)
            if proposal.status is not AgentPlanStatus.PROPOSED:
                raise AgentPlannerError(f"Proposal cannot be rejected from status {proposal.status.value}.")
            provenance = ProvenanceRecord(
                subject_type="agent_plan_rejection",
                subject_id=proposal_id,
                origin_type=ProvenanceType.USER_INPUT,
                source=f"rejected_by:{actor}",
                provenance_id=_stable_id("rejection_provenance", proposal_id),
                method="AgentPlanner.reject",
                method_version=AGENT_PLANNER_VERSION,
                parent_ids=(_stable_id("proposal_provenance", proposal_id),),
                artifact_sha256=proposal.plan_sha256 or proposal.request_sha256,
                details={"rejected_by": actor, "reason": rejection_reason},
                created_at=_now(),
            )
            self._transition_task_runtime(
                proposal_id, TaskStatus.CANCELLED,
                reason=f"Пользователь отклонил план: {rejection_reason}",
            )
            self._publish(
                proposal_id, "agent.plan_rejected", "rejection",
                f"План отклонён: {actor}.",
                {
                    "proposal_id": proposal_id, "rejected_by": actor,
                    "reason": rejection_reason, "plan_sha256": proposal.plan_sha256,
                    "status": "rejected",
                },
                provenance=provenance, on_event=on_event,
            )
            return self.get_proposal(proposal_id)

    def cancel(
        self,
        proposal_id: str,
        *,
        cancelled_by: str,
        reason: str,
        on_event: Callable[[StreamEvent], None] | None = None,
    ) -> AgentPlanProposal:
        actor = _text(cancelled_by, "cancelled_by", 128)
        cancellation_reason = _text(reason, "reason", 500)
        with self._lock:
            proposal = self.get_proposal(proposal_id)
            if proposal.status is AgentPlanStatus.CANCELLED:
                return replace(proposal, duplicate=True)
            if proposal.status is AgentPlanStatus.RUNNING:
                plan_data = _thaw(proposal.plan)
                stop_result = self.stop_controller.request_stop(
                    plan_data["workflow_id"], requested_by=actor, reason=cancellation_reason,
                )
                if not stop_result.accepted:
                    raise AgentPlannerError(
                        f"Workflow is already terminal ({stop_result.terminal_event_type}); inspect the saved plan."
                    )
                self._publish(
                    proposal_id, "agent.plan_stop_requested", "stop-requested",
                    f"Независимый STOP запрошен для running workflow: {actor}.",
                    {
                        "proposal_id": proposal_id, "workflow_id": plan_data["workflow_id"],
                        "requested_by": actor, "reason": cancellation_reason,
                        "stop_event_id": stop_result.event_id, "status": "stop_requested",
                    },
                    on_event=on_event,
                )
                return self.get_proposal(proposal_id)
            if proposal.status not in {AgentPlanStatus.PROPOSED, AgentPlanStatus.APPROVED}:
                raise AgentPlannerError(
                    f"Proposal cannot be cancelled from status {proposal.status.value}."
                )
            provenance = ProvenanceRecord(
                subject_type="agent_plan_cancellation",
                subject_id=proposal_id,
                origin_type=ProvenanceType.USER_INPUT,
                source=f"cancelled_by:{actor}",
                provenance_id=_stable_id("cancellation_provenance", proposal_id),
                method="AgentPlanner.cancel",
                method_version=AGENT_PLANNER_VERSION,
                parent_ids=(_stable_id("proposal_provenance", proposal_id),),
                artifact_sha256=proposal.plan_sha256 or proposal.request_sha256,
                details={"cancelled_by": actor, "reason": cancellation_reason},
                created_at=_now(),
            )
            self._transition_task_runtime(
                proposal_id, TaskStatus.CANCELLED,
                reason=f"Пользователь отменил план: {cancellation_reason}",
            )
            self._publish(
                proposal_id, "agent.plan_cancelled", "cancellation",
                f"План отменён до исполнения: {actor}.",
                {
                    "proposal_id": proposal_id, "cancelled_by": actor,
                    "reason": cancellation_reason, "plan_sha256": proposal.plan_sha256,
                    "status": "cancelled",
                },
                provenance=provenance, on_event=on_event,
            )
            return self.get_proposal(proposal_id)

    def execute_approved(
        self,
        proposal_id: str,
        *,
        on_event: Callable[[StreamEvent], None] | None = None,
        cancellation: CancellationToken | None = None,
    ) -> AgentWorkflowResult:
        with self._lock:
            proposal = self.get_proposal(proposal_id)
            if proposal.status not in {AgentPlanStatus.APPROVED, AgentPlanStatus.RUNNING,
                                       AgentPlanStatus.COMPLETED, AgentPlanStatus.FAILED,
                                       AgentPlanStatus.CANCELLED}:
                raise AgentPlannerError(
                    f"Execution requires explicit approval; current status is {proposal.status.value}."
                )
            if proposal.plan is None:
                raise AgentPlannerError("Approved plan is missing.")
            approval_event = next(
                (
                    event for event in self.store.list_events(correlation_id=proposal_id)
                    if event.event_type == "agent.plan_approved"
                ),
                None,
            )
            if approval_event is None or approval_event.payload.get("plan_sha256") != proposal.plan_sha256:
                raise AgentPlannerError("Approval is missing or does not match the proposed plan hash.")
            plan_data = _thaw(proposal.plan)
            if _digest(plan_data) != proposal.plan_sha256:
                raise AgentPlannerError("Approved plan hash has changed.")
            if proposal.status in {AgentPlanStatus.COMPLETED, AgentPlanStatus.FAILED}:
                def replay_callback(event: StreamEvent) -> None:
                    try:
                        self._sync_task_node_status(proposal_id, event.event)
                    finally:
                        if on_event is not None:
                            on_event(event)
                result = self.coordinator.execute(plan_data, on_event=replay_callback)
                self._reconcile_task_node_statuses(proposal_id)
                target_status = (
                    TaskStatus.SUCCEEDED if result.status is AgentWorkflowStatus.SUCCEEDED
                    else TaskStatus.CANCELLED if result.status is AgentWorkflowStatus.CANCELLED
                    else TaskStatus.FAILED
                )
                self._transition_task_runtime(
                    proposal_id, target_status,
                    reason=f"Восстановлен terminal workflow: {result.status.value}.",
                )
                return result
            if proposal.status is AgentPlanStatus.CANCELLED:
                execution_cancelled = any(
                    event.event_type == "agent.plan_execution_cancelled"
                    for event in self.store.list_events(correlation_id=proposal_id)
                )
                if execution_cancelled:
                    def cancelled_replay_callback(event: StreamEvent) -> None:
                        try:
                            self._sync_task_node_status(proposal_id, event.event)
                        finally:
                            if on_event is not None:
                                on_event(event)
                    result = self.coordinator.execute(plan_data, on_event=cancelled_replay_callback)
                    self._reconcile_task_node_statuses(proposal_id)
                    self._transition_task_runtime(
                        proposal_id, TaskStatus.CANCELLED,
                        reason="Восстановлен отменённый workflow после SQLite replay.",
                    )
                    return result
                raise AgentPlannerError("A proposal cancelled before execution cannot be executed.")
            if cancellation is not None and cancellation.is_cancelled():
                if not self.stop_controller.is_stop_requested(plan_data["workflow_id"]):
                    self.stop_controller.request_stop(
                        plan_data["workflow_id"],
                        requested_by=cancellation.requested_by,
                        reason=cancellation.reason,
                    )
            if not self.stop_controller.is_stop_requested(plan_data["workflow_id"]):
                self._assert_active_pins(plan_data, phase="approval")
            self._transition_task_runtime(
                proposal_id, TaskStatus.RUNNING,
                reason="Пользователь одобрил план; AgentCoordinator начинает workflow.",
            )
            existing = self.store.list_events(correlation_id=proposal_id)
            if not any(event.event_type == "agent.plan_execution_started" for event in existing):
                self._publish(
                    proposal_id, "agent.plan_execution_started", "execution-start",
                    "Одобренный неизменённый план передан AgentCoordinator.",
                    {"proposal_id": proposal_id, "plan_sha256": proposal.plan_sha256, "status": "running"},
                    on_event=on_event,
                )
            def coordinator_callback(event: StreamEvent) -> None:
                try:
                    self._sync_task_node_status(proposal_id, event.event)
                finally:
                    if on_event is not None:
                        on_event(event)
            try:
                result = self.coordinator.execute(
                    plan_data, on_event=coordinator_callback, cancellation=cancellation,
                )
                self._reconcile_task_node_statuses(proposal_id)
            except Exception as exc:
                self._transition_task_runtime(
                    proposal_id, TaskStatus.FAILED,
                    reason=f"AgentCoordinator завершился исключением {type(exc).__name__}.",
                )
                self._publish(
                    proposal_id, "agent.plan_failed", "execution-terminal",
                    f"Исполнение плана завершилось ошибкой: {type(exc).__name__}.",
                    {
                        "proposal_id": proposal_id, "plan_sha256": proposal.plan_sha256,
                        "status": "failed", "error_type": type(exc).__name__,
                        "error": str(exc)[:1000],
                    },
                    on_event=on_event,
                )
                raise
            target_task_status = (
                TaskStatus.SUCCEEDED if result.status is AgentWorkflowStatus.SUCCEEDED
                else TaskStatus.CANCELLED if result.status is AgentWorkflowStatus.CANCELLED
                else TaskStatus.FAILED
            )
            self._transition_task_runtime(
                proposal_id, target_task_status,
                reason=f"AgentCoordinator завершил workflow: {result.status.value}.",
            )
            event_type = (
                "agent.plan_completed" if result.status is AgentWorkflowStatus.SUCCEEDED
                else "agent.plan_execution_cancelled" if result.status is AgentWorkflowStatus.CANCELLED
                else "agent.plan_failed"
            )
            self._publish(
                proposal_id, event_type, "execution-terminal",
                "Одобренный план выполнен." if event_type == "agent.plan_completed"
                else "Одобренный план отменён через независимый STOP."
                if event_type == "agent.plan_execution_cancelled"
                else "Одобренный план завершился ошибкой.",
                {
                    "proposal_id": proposal_id, "plan_sha256": proposal.plan_sha256,
                    "workflow_id": result.workflow_id, "workflow_status": result.status.value,
                    "status": (
                        "completed" if event_type == "agent.plan_completed"
                        else "cancelled" if event_type == "agent.plan_execution_cancelled"
                        else "failed"
                    ),
                },
                on_event=on_event,
            )
            return result


__all__ = [
    "AGENT_PLANNER_VERSION", "AgentPlanProposal", "AgentPlanStatus",
    "AgentPlanner", "AgentPlannerError",
]
