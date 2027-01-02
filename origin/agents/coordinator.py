"""Deterministic, sequential orchestration of active ORIGIN agents.

Workflow plans are bounded declarative JSON. They never contain executable code;
each step is delegated to AgentRuntime and the existing ReasoningEngine.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from enum import Enum
from threading import RLock
from pathlib import Path
from typing import Any, Callable
from uuid import NAMESPACE_URL, uuid5

from ..core.cancellation import CancellationToken, StopController
from ..core.events import DurableEventBus
from ..core.hypotheses import HypothesisManager
from ..core.task_runtime import TaskRuntime
from ..core.models import (
    EventRecord, ProvenanceRecord, ProvenanceType, VerificationRecord, VerificationStatus,
)
from ..core.reasoning import StreamEvent
from ..core.storage import SQLiteStore
from .factory import AgentFactory, AgentFactoryError
from .runtime import (
    AgentExecutionError,
    AgentExecutionStatus,
    AgentRuntime,
)


AGENT_COORDINATOR_VERSION = "0.1.0"
MAX_WORKFLOW_PLAN_BYTES = 65_536
MAX_WORKFLOW_STEPS = 16
MAX_WORKFLOW_OPERATIONS = 64
MAX_REFERENCE_DEPTH = 16
MAX_WORKFLOW_OUTPUT_BYTES = 262_144
MAX_ALGORITHMIC_TRACE_RECORD_BYTES = 4_096
MAX_ALGORITHMIC_TRACE_TOTAL_BYTES = 65_536
_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class AgentWorkflowError(RuntimeError):
    """Invalid workflow plan or durable orchestration failure."""


class AgentWorkflowStatus(str, Enum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class AgentWorkflowStepResult:
    step_id: str
    agent_id: str
    status: str
    execution_id: str | None
    task_id: str | None
    output: Mapping[str, Any] | None
    output_sha256: str | None
    verification_status: str | None
    verification_independent: bool | None = None
    role: str = "executor"
    verifies: str | None = None
    depends_on: tuple[str, ...] = ()
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "agent_id": self.agent_id,
            "status": self.status,
            "execution_id": self.execution_id,
            "task_id": self.task_id,
            "output": dict(self.output) if self.output is not None else None,
            "output_sha256": self.output_sha256,
            "verification_status": self.verification_status,
            "verification_independent": self.verification_independent,
            "role": self.role,
            "verifies": self.verifies,
            "depends_on": list(self.depends_on),
            "error": self.error,
        }


@dataclass(frozen=True, slots=True)
class AgentWorkflowResult:
    workflow_id: str
    plan_sha256: str
    status: AgentWorkflowStatus
    steps: tuple[AgentWorkflowStepResult, ...]
    outputs: Mapping[str, Mapping[str, Any]]
    event_id: str
    duplicate: bool = False
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "workflow_id": self.workflow_id,
            "plan_sha256": self.plan_sha256,
            "status": self.status.value,
            "steps": [step.to_dict() for step in self.steps],
            "outputs": {key: dict(value) for key, value in self.outputs.items()},
            "event_id": self.event_id,
            "duplicate": self.duplicate,
            "error": self.error,
        }


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stable_id(kind: str, value: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"origin:agent-coordinator:{kind}:{value}"))


def _clone_json(value: Any, *, depth: int = 0, budget: list[int] | None = None) -> Any:
    if budget is None:
        budget = [0]
    budget[0] += 1
    if budget[0] > 16_384 or depth > 32:
        raise AgentWorkflowError("Workflow JSON exceeds structural limits.")
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise AgentWorkflowError("Workflow JSON numbers must be finite.")
        return value
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise AgentWorkflowError("Workflow JSON object keys must be strings.")
            result[key] = _clone_json(item, depth=depth + 1, budget=budget)
        return result
    if isinstance(value, (list, tuple)):
        return [_clone_json(item, depth=depth + 1, budget=budget) for item in value]
    raise AgentWorkflowError(f"Unsupported workflow JSON value: {type(value).__name__}.")


def _canonical(value: Any) -> str:
    return json.dumps(_clone_json(value), ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _identifier(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER_RE.fullmatch(value):
        raise AgentWorkflowError(f"{field} must be a 1–64 character identifier.")
    return value


def _validate_references(value: Any, *, step_id: str, dependencies: set[str]) -> None:
    if isinstance(value, Mapping):
        if "$workflow_ref" in value:
            if set(value) != {"$workflow_ref", "path"}:
                raise AgentWorkflowError(
                    f"Step {step_id!r} workflow references must contain exactly $workflow_ref and path."
                )
            reference = _identifier(value["$workflow_ref"], f"steps.{step_id}.$workflow_ref")
            if reference not in dependencies:
                raise AgentWorkflowError(
                    f"Step {step_id!r} references {reference!r} without declaring it in depends_on."
                )
            path = value["path"]
            if not isinstance(path, list) or len(path) > MAX_REFERENCE_DEPTH:
                raise AgentWorkflowError(
                    f"Step {step_id!r} reference path must be a list of at most {MAX_REFERENCE_DEPTH} items."
                )
            for part in path:
                if not isinstance(part, str) and (
                    isinstance(part, bool) or not isinstance(part, int) or part < 0
                ):
                    raise AgentWorkflowError("Workflow reference path items must be object keys or non-negative indexes.")
            if path and path[0] == "$meta":
                allowed_meta = {
                    "output_sha256", "agent_id", "agent_version", "candidate_id",
                    "spec_sha256", "execution_id", "task_id", "capability_ids",
                }
                if len(path) != 2 or path[1] not in allowed_meta:
                    raise AgentWorkflowError("Workflow $meta references require one supported metadata key.")
            return
        for item in value.values():
            _validate_references(item, step_id=step_id, dependencies=dependencies)
    elif isinstance(value, list):
        for item in value:
            _validate_references(item, step_id=step_id, dependencies=dependencies)


def _resolve_references(
    value: Any,
    outputs: Mapping[str, Mapping[str, Any]],
    metadata: Mapping[str, Mapping[str, Any]],
) -> Any:
    if isinstance(value, Mapping):
        if "$workflow_ref" in value:
            reference = value["$workflow_ref"]
            if reference not in outputs:
                raise AgentWorkflowError(
                    f"Workflow dependency {reference!r} has no completed output to pass downstream."
                )
            path = value["path"]
            if path and path[0] == "$meta":
                if reference not in metadata:
                    raise AgentWorkflowError(f"Workflow metadata for dependency {reference!r} is unavailable.")
                current: Any = metadata[reference]
                path = path[1:]
            else:
                current = outputs[reference]
            for part in path:
                if isinstance(current, Mapping) and isinstance(part, str) and part in current:
                    current = current[part]
                elif isinstance(current, (list, tuple)) and isinstance(part, int) and not isinstance(part, bool) and 0 <= part < len(current):
                    current = current[part]
                else:
                    raise AgentWorkflowError(
                        f"Cannot resolve workflow reference {reference!r} at path {value['path']!r}."
                    )
            return _clone_json(current)
        return {key: _resolve_references(item, outputs, metadata) for key, item in value.items()}
    if isinstance(value, list):
        return [_resolve_references(item, outputs, metadata) for item in value]
    return value


def _validate_expected_agent_pins(
    expected: Mapping[str, Mapping[str, Any]],
    actual: Mapping[str, Mapping[str, Any]],
) -> None:
    if not expected:
        return
    if set(expected) != set(actual):
        raise AgentWorkflowError("Active agent set differs from the immutable approved agent pins.")
    for agent_id, expected_pin in expected.items():
        actual_pin = actual[agent_id]
        for field in ("candidate_id", "version", "spec_sha256"):
            if actual_pin.get(field) != expected_pin.get(field):
                raise AgentWorkflowError(
                    f"Active {agent_id!r} {field} differs from the approved plan pin."
                )
        if sorted(actual_pin.get("capability_ids", ())) != sorted(expected_pin.get("capability_ids", ())):
            raise AgentWorkflowError(
                f"Active {agent_id!r} capability set differs from the approved plan pin."
            )


def _normalise_plan(raw: Any) -> tuple[dict[str, Any], tuple[dict[str, Any], ...], str]:
    if not isinstance(raw, Mapping):
        raise AgentWorkflowError("Workflow plan must be a JSON object.")
    plan = _clone_json(raw)
    if set(plan) - {"workflow_id", "title", "steps", "agent_pins"} or not {
        "workflow_id", "title", "steps"
    }.issubset(plan):
        raise AgentWorkflowError("Workflow plan requires workflow_id, title and steps; only agent_pins is optional.")
    workflow_id = _identifier(plan["workflow_id"], "workflow_id")
    title = plan["title"]
    if not isinstance(title, str) or not title.strip() or title != title.strip() or len(title) > 200:
        raise AgentWorkflowError("Workflow title must be a trimmed string of at most 200 characters.")
    raw_steps = plan["steps"]
    if not isinstance(raw_steps, list) or not 1 <= len(raw_steps) <= MAX_WORKFLOW_STEPS:
        raise AgentWorkflowError(f"Workflow must contain 1–{MAX_WORKFLOW_STEPS} steps.")
    steps: list[dict[str, Any]] = []
    seen: set[str] = set()
    total_operations = 0
    for index, raw_step in enumerate(raw_steps):
        if not isinstance(raw_step, Mapping):
            raise AgentWorkflowError(f"steps[{index}] must be an object.")
        if set(raw_step) - {
            "step_id", "agent_id", "inputs", "operations", "output_bindings",
            "depends_on", "role", "verifies", "requires_verification",
        }:
            raise AgentWorkflowError(f"steps[{index}] contains unsupported fields.")
        required = {"step_id", "agent_id", "inputs", "operations", "output_bindings"}
        if not required.issubset(raw_step):
            raise AgentWorkflowError(f"steps[{index}] is missing required fields.")
        step = dict(raw_step)
        step_id = _identifier(step["step_id"], f"steps[{index}].step_id")
        agent_id = _identifier(step["agent_id"], f"steps[{index}].agent_id")
        if step_id in seen:
            raise AgentWorkflowError(f"Duplicate workflow step_id {step_id!r}.")
        seen.add(step_id)
        if not isinstance(step["inputs"], Mapping):
            raise AgentWorkflowError(f"Step {step_id!r} inputs must be an object.")
        if not isinstance(step["operations"], list) or not step["operations"]:
            raise AgentWorkflowError(f"Step {step_id!r} operations must be a non-empty list.")
        total_operations += len(step["operations"])
        if total_operations > MAX_WORKFLOW_OPERATIONS:
            raise AgentWorkflowError(
                f"Workflow declares {total_operations} operations; maximum is {MAX_WORKFLOW_OPERATIONS}."
            )
        if not isinstance(step["output_bindings"], Mapping):
            raise AgentWorkflowError(f"Step {step_id!r} output_bindings must be an object.")
        dependencies = step.get("depends_on", [])
        if not isinstance(dependencies, list) or any(not isinstance(item, str) for item in dependencies):
            raise AgentWorkflowError(f"Step {step_id!r} depends_on must be a list of step IDs.")
        dependencies = [_identifier(item, f"steps.{step_id}.depends_on") for item in dependencies]
        if len(set(dependencies)) != len(dependencies) or step_id in dependencies:
            raise AgentWorkflowError(f"Step {step_id!r} has duplicate or self dependencies.")
        role = step.get("role", "executor")
        if not isinstance(role, str) or role not in {"executor", "verifier"}:
            raise AgentWorkflowError(f"Step {step_id!r} role must be executor or verifier.")
        requires_verification = step.get("requires_verification", False)
        if not isinstance(requires_verification, bool):
            raise AgentWorkflowError(f"Step {step_id!r} requires_verification must be boolean.")
        verifies = step.get("verifies")
        if role == "verifier":
            verifies = _identifier(verifies, f"steps.{step_id}.verifies")
            if requires_verification:
                raise AgentWorkflowError("Verifier steps cannot require verification of their own output.")
        elif verifies is not None:
            raise AgentWorkflowError(f"Executor step {step_id!r} cannot set verifies.")
        step["step_id"] = step_id
        step["agent_id"] = agent_id
        step["role"] = role
        step["verifies"] = verifies
        step["requires_verification"] = requires_verification
        step["depends_on"] = dependencies
        step["inputs"] = _clone_json(step["inputs"])
        step["operations"] = _clone_json(step["operations"])
        step["output_bindings"] = _clone_json(step["output_bindings"])
        _validate_references(step["inputs"], step_id=step_id, dependencies=set(dependencies))
        steps.append(step)
    known = {step["step_id"] for step in steps}
    for step in steps:
        unknown = set(step["depends_on"]) - known
        if unknown:
            raise AgentWorkflowError(
                f"Step {step['step_id']!r} depends on unknown steps: {', '.join(sorted(unknown))}."
            )
    by_id = {step["step_id"]: step for step in steps}
    verifier_for: dict[str, str] = {}
    for step in steps:
        if step["role"] != "verifier":
            continue
        target_id = step["verifies"]
        target = by_id.get(target_id)
        if target is None or target["role"] != "executor":
            raise AgentWorkflowError(f"Verifier {step['step_id']!r} must verify an existing executor step.")
        if target_id not in step["depends_on"]:
            raise AgentWorkflowError(f"Verifier {step['step_id']!r} must depend on its target step.")
        if not target["requires_verification"]:
            raise AgentWorkflowError(f"Target step {target_id!r} must set requires_verification=true.")
        if target_id in verifier_for:
            raise AgentWorkflowError(f"Executor step {target_id!r} has more than one verifier.")
        verifier_for[target_id] = step["step_id"]
    for step in steps:
        if step["role"] == "executor" and step["requires_verification"] and step["step_id"] not in verifier_for:
            raise AgentWorkflowError(
                f"Executor step {step['step_id']!r} requires an independent verifier step."
            )
        if step["role"] != "verifier":
            for dependency in step["depends_on"]:
                verifier_id = verifier_for.get(dependency)
                if verifier_id is not None and verifier_id not in step["depends_on"]:
                    raise AgentWorkflowError(
                        f"Step {step['step_id']!r} must also depend on verifier {verifier_id!r}."
                    )

    remaining = {step["step_id"]: step for step in steps}
    ordered: list[dict[str, Any]] = []
    completed: set[str] = set()
    while remaining:
        ready = [step for step in steps if step["step_id"] in remaining
                 and set(step["depends_on"]).issubset(completed)]
        if not ready:
            raise AgentWorkflowError("Workflow dependencies contain a cycle.")
        for step in ready:
            ordered.append(step)
            completed.add(step["step_id"])
            del remaining[step["step_id"]]
    raw_pins = plan.get("agent_pins", {})
    if not isinstance(raw_pins, Mapping):
        raise AgentWorkflowError("agent_pins must be an object keyed by agent_id.")
    used_agent_ids = {step["agent_id"] for step in steps}
    normalized_pins: dict[str, dict[str, Any]] = {}
    for raw_agent_id, raw_pin in raw_pins.items():
        agent_id = _identifier(raw_agent_id, "agent_pins.agent_id")
        if agent_id in normalized_pins or not isinstance(raw_pin, Mapping):
            raise AgentWorkflowError("agent_pins contains a duplicate or invalid pin.")
        if set(raw_pin) != {"candidate_id", "version", "spec_sha256", "capability_ids"}:
            raise AgentWorkflowError(f"agent_pins[{agent_id!r}] has unsupported or missing fields.")
        candidate_id = _identifier(raw_pin["candidate_id"], f"agent_pins.{agent_id}.candidate_id")
        version = _identifier(raw_pin["version"], f"agent_pins.{agent_id}.version")
        spec_sha256 = raw_pin["spec_sha256"]
        if (
            not isinstance(spec_sha256, str) or len(spec_sha256) != 64
            or any(char not in "0123456789abcdef" for char in spec_sha256)
        ):
            raise AgentWorkflowError(f"agent_pins[{agent_id!r}].spec_sha256 must be lowercase SHA-256.")
        capability_ids = raw_pin["capability_ids"]
        if (
            not isinstance(capability_ids, list) or not capability_ids
            or any(not isinstance(item, str) or not item.strip() for item in capability_ids)
            or len(set(capability_ids)) != len(capability_ids)
        ):
            raise AgentWorkflowError(f"agent_pins[{agent_id!r}].capability_ids must be a non-empty unique string list.")
        normalized_pins[agent_id] = {
            "candidate_id": candidate_id,
            "version": version,
            "spec_sha256": spec_sha256,
            "capability_ids": sorted(
                _identifier(item, f"agent_pins.{agent_id}.capability_id")
                for item in capability_ids
            ),
        }
    if normalized_pins and set(normalized_pins) != used_agent_ids:
        raise AgentWorkflowError("agent_pins must cover exactly the agents used by workflow steps.")
    if normalized_pins:
        plan["agent_pins"] = normalized_pins
    canonical = _canonical(plan)
    if len(canonical.encode("utf-8")) > MAX_WORKFLOW_PLAN_BYTES:
        raise AgentWorkflowError(f"Workflow plan exceeds {MAX_WORKFLOW_PLAN_BYTES} bytes.")
    return plan, tuple(ordered), hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class AgentCoordinator:
    """Run a bounded DAG of active agents sequentially with durable handoffs."""

    def __init__(
        self,
        root: str | Path,
        store: SQLiteStore,
        *,
        factory: AgentFactory | None = None,
        runtime: AgentRuntime | None = None,
    ) -> None:
        if not isinstance(store, SQLiteStore):
            raise TypeError("store must be a SQLiteStore.")
        self.store = store
        self.factory = factory or AgentFactory(root, store)
        if self.factory.store is not store:
            raise TypeError("factory must use the same SQLiteStore.")
        self.runtime = runtime or AgentRuntime(root, store, factory=self.factory)
        if self.runtime.store is not store:
            raise TypeError("runtime must use the same SQLiteStore.")
        self.events = DurableEventBus(store)
        self.stop_controller = StopController(store)
        self._lock = RLock()

    def _publish(
        self,
        workflow_id: str,
        event_type: str,
        key: str,
        message: str,
        payload: Mapping[str, Any],
        *,
        task_id: str | None = None,
        provenance: ProvenanceRecord | None = None,
        verification: VerificationRecord | None = None,
        on_event: Callable[[StreamEvent], None] | None = None,
    ) -> EventRecord:
        event = EventRecord(
            component="agent_coordinator",
            event_type=event_type,
            event_id=_stable_id(event_type, f"{workflow_id}:{key}"),
            occurred_at=_now(),
            task_id=task_id,
            correlation_id=workflow_id,
            message=message,
            payload=payload,
            provenance_ids=(provenance.provenance_id,) if provenance else (),
        )
        with self.store.transaction():
            if provenance is not None:
                self.store.save_provenance(provenance)
            if verification is not None:
                self.store.save_verification(verification)
            receipt = self.events.publish(event)
        if on_event is not None:
            try:
                on_event(StreamEvent(receipt.sequence, event))
            except Exception:
                # UI/stream failures must never disable the independent STOP path.
                pass
        return event

    @staticmethod
    def _hypothesis_ids(workflow_id: str, step_id: str) -> tuple[str, str]:
        key = f"{workflow_id}:{step_id}"
        return (
            "hyp_" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:32],
            "br_" + hashlib.sha256(("verification:" + key).encode("utf-8")).hexdigest()[:32],
        )

    def _ensure_verification_hypothesis(
        self,
        workflow_id: str,
        step_id: str,
        task_id: str | None,
        execution_id: str | None,
        output_sha256: str | None,
        *,
        on_event: Callable[[StreamEvent], None] | None,
    ) -> tuple[str, str]:
        if not task_id or not execution_id or not output_sha256:
            raise AgentWorkflowError(
                "A verification hypothesis requires the executor task, execution and output hash."
            )
        manager = HypothesisManager(TaskRuntime(self.store), on_event=on_event)
        hypothesis_id, branch_id = self._hypothesis_ids(workflow_id, step_id)
        hypothesis = next(
            (item for item in manager.list_hypotheses(task_id)
             if item.hypothesis_id == hypothesis_id),
            None,
        )
        if hypothesis is None:
            parents = [
                item.provenance_id for item in self.store.list_provenance(
                    subject_type="agent_execution", subject_id=execution_id,
                )
            ]
            for operation in self.store.list_operations(task_id=task_id):
                parents.extend(operation.provenance_ids)
            manager.propose(
                task_id,
                f"Результат шага «{step_id}» соответствует исходной задаче.",
                rationale=(
                    f"Шаг {step_id} завершён агентом {execution_id}; результат {output_sha256} "
                    "ожидает независимой проверки. До verdict гипотеза не считается подтверждённой."
                ),
                hypothesis_id=hypothesis_id,
                parent_provenance_ids=tuple(dict.fromkeys(parents)),
            )
            hypothesis = next(
                item for item in manager.list_hypotheses(task_id)
                if item.hypothesis_id == hypothesis_id
            )
        if hypothesis.status == "proposed":
            hypothesis = manager.transition_hypothesis(
                task_id, hypothesis_id, "testing",
                reason="Результат исполнителя получен; ожидается независимый verifier.",
            )
        branches = manager.list_branches(task_id)
        branch = next((item for item in branches if item.branch_id == branch_id), None)
        if branch is None:
            branch = manager.fork_branch(
                task_id, hypothesis_id,
                title=f"Независимая проверка шага {step_id}",
                condition=(
                    f"Verifier должен проверить результат {output_sha256} "
                    "отдельным методом и подтвердить точное совпадение артефакта."
                ),
                branch_id=branch_id,
            )
        if branch.status == "open":
            manager.transition_branch(
                task_id, branch_id, "running",
                reason="Независимый verifier назначен координатором.",
            )
        link_event_exists = any(
            event.event_type == "agent.workflow_hypothesis_linked"
            and event.payload.get("step_id") == step_id
            for event in self.store.list_events(correlation_id=workflow_id)
        )
        if not link_event_exists:
            self._publish(
                workflow_id, "agent.workflow_hypothesis_linked", f"hypothesis-linked:{step_id}",
                f"Для шага {step_id} создана проверяемая гипотеза и ветвь независимой проверки.",
                {
                    "workflow_id": workflow_id, "step_id": step_id, "task_id": task_id,
                    "execution_id": execution_id, "output_sha256": output_sha256,
                    "hypothesis_id": hypothesis_id, "branch_id": branch_id,
                    "status": hypothesis.status,
                },
                task_id=task_id, on_event=on_event,
            )
        return hypothesis_id, branch_id


    def _sync_nontruth_table_branches(
        self,
        workflow_id: str,
        step_id: str,
        task_id: str,
        step_event: EventRecord,
        artifact: Mapping[str, Any],
        *,
        verdict: str,
        on_event: Callable[[StreamEvent], None] | None,
    ) -> None:
        """Persist only real bounded graph-frontier and Horn matcher decisions."""
        trace_specs = (
            ("route_trace", "route_trace_total_count", "route_trace_omitted_count",
             "graph", "br_graph_", "graph_route_decision"),
            ("rule_match_trace", "rule_match_trace_total_count", "rule_match_trace_omitted_count",
             "horn", "br_horn_", "horn_rule_match"),
        )
        active = [spec for spec in trace_specs if spec[0] in artifact]
        if not active:
            return
        if len(active) != 1:
            raise AgentWorkflowError("Algorithmic artifact contains multiple incompatible branch traces.")
        trace_key, total_key, omitted_key, family, prefix, evidence_kind = active[0]
        rows = artifact.get(trace_key)
        total = artifact.get(total_key)
        omitted = artifact.get(omitted_key)
        if (
            not isinstance(rows, (list, tuple))
            or isinstance(total, bool) or not isinstance(total, int) or total < 0
            or isinstance(omitted, bool) or not isinstance(omitted, int) or omitted < 0
            or len(rows) > 128
            or total != len(rows) + omitted
        ):
            raise AgentWorkflowError(
                f"{family} branch trace is malformed or exceeds its bounded contract; workflow stopped fail-closed."
            )

        # Validate the complete persisted trace before creating any branches or evidence.
        # This makes aggregate-byte rejection atomic from the perspective of branch state.
        validated_rows: list[dict[str, Any]] = []
        trace_total_bytes = 0
        for index, row in enumerate(rows, start=1):
            if not isinstance(row, Mapping):
                raise AgentWorkflowError(f"{family} trace row is not an object; workflow stopped fail-closed.")
            record = _clone_json(row)
            encoded_record = json.dumps(
                record, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False,
            ).encode("utf-8")
            record_bytes = len(encoded_record)
            if record_bytes > MAX_ALGORITHMIC_TRACE_RECORD_BYTES:
                raise AgentWorkflowError(
                    f"{family} branch trace record exceeds {MAX_ALGORITHMIC_TRACE_RECORD_BYTES} bytes; "
                    "workflow stopped fail-closed."
                )
            if trace_total_bytes + record_bytes > MAX_ALGORITHMIC_TRACE_TOTAL_BYTES:
                raise AgentWorkflowError(
                    f"{family} branch trace total exceeds {MAX_ALGORITHMIC_TRACE_TOTAL_BYTES} bytes; "
                    "workflow stopped fail-closed."
                )
            trace_total_bytes += record_bytes
            sequence = record.get("sequence")
            if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence != index:
                raise AgentWorkflowError(f"{family} trace sequence is not a contiguous prefix; workflow stopped fail-closed.")
            # Validate every row's semantic discriminator before the first durable
            # branch/evidence write. This also protects the pending-verdict path,
            # where no verifier replay preflight has run yet.
            if family == "graph" and record.get("decision") not in {"queued", "pruned", "stale"}:
                raise AgentWorkflowError("Unknown graph route decision; workflow stopped fail-closed.")
            if family == "horn" and not isinstance(record.get("matched"), bool):
                raise AgentWorkflowError("Horn trace matched flag is malformed; workflow stopped fail-closed.")
            validated_rows.append(record)
        rows = validated_rows

        hypothesis_id, root_branch_id = self._hypothesis_ids(workflow_id, step_id)
        manager = HypothesisManager(TaskRuntime(self.store), on_event=on_event)
        hypothesis = next((
            item for item in manager.list_hypotheses(task_id)
            if item.hypothesis_id == hypothesis_id
        ), None)
        root_branch = next((
            item for item in manager.list_branches(task_id)
            if item.branch_id == root_branch_id
        ), None)
        if hypothesis is None or root_branch is None:
            raise AgentWorkflowError(f"{family} trace requires the durable verification hypothesis.")

        execution_id = step_event.payload.get("execution_id")
        artifact_hash = step_event.payload.get("output_sha256")
        if (
            not isinstance(execution_id, str) or not execution_id
            or not isinstance(artifact_hash, str)
            or not re.fullmatch(r"[0-9a-f]{64}", artifact_hash)
        ):
            raise AgentWorkflowError(f"{family} branch evidence is missing executor identity or output hash.")
        output = step_event.payload.get("output")
        if not isinstance(output, Mapping) or _digest(output) != artifact_hash:
            raise AgentWorkflowError(
                f"{family} branch evidence artifact does not match executor output SHA-256; "
                "workflow stopped fail-closed."
            )
        execution_parents = [
            item.provenance_id for item in self.store.list_provenance(
                subject_type="agent_execution", subject_id=execution_id,
            )
        ]
        if not execution_parents:
            raise AgentWorkflowError(f"{family} branch evidence has no executor provenance; workflow stopped fail-closed.")
        parents = list(execution_parents)
        for operation in self.store.list_operations(task_id=task_id):
            parents.extend(operation.provenance_ids)
        parents = list(dict.fromkeys(parents))[-32:]
        verifier_parents: list[str] = []
        if verdict in {"passed", "failed", "inconclusive"}:
            verification_subject_id = _stable_id(
                "verification_subject", f"{workflow_id}:{step_id}",
            )
            verifier_parents = [
                item.provenance_id for item in self.store.list_provenance(
                    subject_type="agent_workflow_verification",
                    subject_id=verification_subject_id,
                )
            ]
        verification_event_exists = any(
            event.event_type in {
                "agent.workflow_verification_completed",
                "agent.workflow_verification_failed",
                "agent.workflow_verification_inconclusive",
            }
            and event.payload.get("target_step_id") == step_id
            for event in self.store.list_events(correlation_id=workflow_id)
        )
        if (
            (verdict in {"passed", "failed"} or verification_event_exists)
            and not verifier_parents
        ):
            raise AgentWorkflowError(
                f"{family} branch evidence has no independent verifier provenance; workflow stopped fail-closed."
            )
        status_parents = tuple(dict.fromkeys((*parents, *verifier_parents)))[-32:]
        branches = {item.branch_id: item for item in manager.list_branches(task_id)}
        for index, record in enumerate(rows, start=1):
            # The preflight loop validated a contiguous 1-based prefix; use this
            # row's sequence rather than the final sequence left by preflight.
            sequence = index
            if family == "graph":
                decision = record.get("decision")
                if decision == "queued":
                    branch_target = "supported"
                elif decision in {"pruned", "stale"}:
                    branch_target = "pruned"
                else:
                    raise AgentWorkflowError("Unknown graph route decision; workflow stopped fail-closed.")
                from_node = record.get("from_node")
                to_node = record.get("to_node")
                condition = f"Кандидат маршрута {from_node or 'фронтир'} → {to_node}; cost={record.get('candidate_cost')}."
                title = f"Графовый поиск · решение #{sequence}"
                evidence_decision = str(decision)
            else:
                matched = record.get("matched")
                if not isinstance(matched, bool):
                    raise AgentWorkflowError("Horn trace matched flag is malformed; workflow stopped fail-closed.")
                branch_target = "supported" if matched else "pruned"
                rule_id = record.get("rule_id")
                premise_index = record.get("premise_index")
                fact_id = record.get("candidate_fact_id")
                condition = f"Правило {rule_id}, посылка #{premise_index}, факт {str(fact_id)[:24]}."
                title = f"Horn · сопоставление #{sequence}"
                evidence_decision = "matched" if matched else "no_match"

            branch_id = prefix + hashlib.sha256(
                f"{workflow_id}:{step_id}:{trace_key}:{sequence}".encode("utf-8")
            ).hexdigest()[:32]
            branch = branches.get(branch_id)
            if branch is None:
                branch = manager.fork_branch(
                    task_id, hypothesis_id,
                    title=title,
                    condition=condition,
                    parent_branch_id=root_branch_id,
                    branch_id=branch_id,
                    parent_provenance_ids=tuple(parents),
                )
                branches[branch_id] = branch
            # The in-memory snapshot can become stale when a durable callback or
            # replay reconciler has already advanced this branch. Re-read persisted
            # status immediately before transitioning; never attempt running -> running.
            branch = next(
                item for item in manager.list_branches(task_id)
                if item.branch_id == branch_id
            )
            if branch.status == "open":
                branch = manager.transition_branch(
                    task_id, branch_id, "running",
                    reason="Алгоритм выполнил конкретное решение; ожидается независимая проверка полного артефакта.",
                )
            # Terminal states are checked against the verifier target after evidence append.
            manager.record_branch_evidence(
                task_id, branch_id,
                {
                    "kind": evidence_kind,
                    "decision": evidence_decision,
                    "reason": str(record.get("reason", "Причина не указана"))[:512],
                    "sequence": sequence,
                    "trace_record": record,
                    "artifact_sha256": artifact_hash,
                },
                parent_provenance_ids=tuple(parents),
            )
            current = next(
                item for item in manager.list_branches(task_id)
                if item.branch_id == branch_id
            )
            target = (
                branch_target if verdict == "passed"
                else "inconclusive" if verdict in {"failed", "inconclusive"}
                else "running"
            )
            if target == "running" or current.status == target:
                continue
            if current.status in {"supported", "rejected", "pruned", "blocked", "cancelled", "superseded"}:
                raise AgentWorkflowError(
                    f"Trace branch {branch_id} has terminal status {current.status}, but verifier requires {target}."
                )
            if current.status == "inconclusive" and target == "supported":
                manager.transition_branch(
                    task_id, branch_id, "running",
                    reason="Повторная сверка получила независимое подтверждение; допускается восстановление из inconclusive.",
                    parent_provenance_ids=status_parents,
                )
            manager.transition_branch(
                task_id, branch_id, target,
                reason=(
                    "Независимый verifier подтвердил конкретное алгоритмическое решение."
                    if verdict == "passed"
                    else "Полный артефакт не получил verdict passed; ветвь не подтверждается."
                ),
                parent_provenance_ids=status_parents,
            )

        if omitted:
            limit_id = prefix + "limit_" + hashlib.sha256(
                f"{workflow_id}:{step_id}:{trace_key}:{total}".encode("utf-8")
            ).hexdigest()[:24]
            limit_branch = next(
                (item for item in manager.list_branches(task_id) if item.branch_id == limit_id),
                None,
            )
            if limit_branch is None:
                limit_branch = manager.fork_branch(
                    task_id, hypothesis_id,
                    title=f"{'Граф' if family == 'graph' else 'Horn'} · лимит трассировки",
                    condition=f"Решений всего {total}; сохранено {len(rows)}, не записано {omitted}.",
                    parent_branch_id=root_branch_id,
                    branch_id=limit_id,
                    parent_provenance_ids=tuple(parents),
                )
            # Apply the same stale-snapshot protection to the trace-limit branch.
            limit_branch = next(
                item for item in manager.list_branches(task_id)
                if item.branch_id == limit_id
            )
            if limit_branch.status == "open":
                limit_branch = manager.transition_branch(
                    task_id, limit_id, "running",
                    reason="Достигнут лимит durable-записей трассы; пропущенные решения не представлены как проверенные.",
                )
            # Terminal trace-limit state is checked after the expected verdict is known.
            manager.record_branch_evidence(
                task_id, limit_id,
                {
                    "kind": "branch_trace_limit",
                    "decision": "inconclusive",
                    "reason": "ограничение объёма durable-трассы",
                    "trace_kind": family,
                    "total_decisions": total,
                    "recorded_decisions": len(rows),
                    "omitted_decisions": omitted,
                    "artifact_sha256": artifact_hash,
                },
                parent_provenance_ids=tuple(parents),
            )
            current_limit = next(
                item for item in manager.list_branches(task_id)
                if item.branch_id == limit_id
            )
            if verdict in {"passed", "failed", "inconclusive"} and current_limit.status == "running":
                manager.transition_branch(
                    task_id, limit_id, "inconclusive",
                    reason="Часть реальных решений не представлена отдельными ветвями из-за установленного лимита.",
                    parent_provenance_ids=status_parents,
                )
            elif current_limit.status not in {"running", "inconclusive"}:
                raise AgentWorkflowError("Trace-limit branch has an inconsistent terminal status.")

    def _sync_algorithmic_branches(
        self,
        workflow_id: str,
        step_id: str,
        task_id: str | None,
        *,
        verdict: str,
        on_event: Callable[[StreamEvent], None] | None,
    ) -> None:
        """Persist algorithm-produced alternatives; never synthesize branch points."""
        if not task_id:
            return
        step_event = next((
            event for event in self.store.list_events(correlation_id=workflow_id)
            if event.event_type == "agent.workflow_step_completed"
            and event.payload.get("step_id") == step_id
            and event.payload.get("role") == "executor"
        ), None)
        if step_event is None:
            return
        output = step_event.payload.get("output")
        artifact = output.get("result") if isinstance(output, Mapping) else None
        if not isinstance(artifact, Mapping):
            return
        if "truth_table" not in artifact:
            self._sync_nontruth_table_branches(
                workflow_id, step_id, task_id, step_event, artifact,
                verdict=verdict, on_event=on_event,
            )
            return
        rows = artifact.get("truth_table")
        formula = artifact.get("formula")
        query = artifact.get("query", {})
        if not isinstance(rows, (list, tuple)) or not isinstance(formula, str) or not isinstance(query, Mapping):
            artifact_keys = ",".join(sorted(str(key) for key in artifact.keys())[:24])
            raise AgentWorkflowError(
                "Truth-table branch evidence is malformed; workflow stopped fail-closed "
                f"(truth_table={type(rows).__name__}, formula={type(formula).__name__}, "
                f"query={type(query).__name__}, artifact_keys={artifact_keys!r})."
            )
        if len(rows) > 4096:
            raise AgentWorkflowError("Truth-table branch count exceeds the published hard limit.")
        hypothesis_id, root_branch_id = self._hypothesis_ids(workflow_id, step_id)
        manager = HypothesisManager(TaskRuntime(self.store), on_event=on_event)
        hypothesis = next((
            item for item in manager.list_hypotheses(task_id)
            if item.hypothesis_id == hypothesis_id
        ), None)
        root_branch = next((
            item for item in manager.list_branches(task_id)
            if item.branch_id == root_branch_id
        ), None)
        if hypothesis is None or root_branch is None:
            raise AgentWorkflowError("Truth-table branches require the durable verification hypothesis.")
        parents = [
            item.provenance_id for item in self.store.list_provenance(
                subject_type="agent_execution", subject_id=step_event.payload.get("execution_id"),
            )
        ]
        for operation in self.store.list_operations(task_id=task_id):
            parents.extend(operation.provenance_ids)
        parents = list(dict.fromkeys(parents))
        formula_hash = hashlib.sha256(formula.encode("utf-8")).hexdigest()
        maximum = 256
        for index, row in enumerate(rows[:maximum]):
            if not isinstance(row, Mapping):
                raise AgentWorkflowError("Truth-table row is malformed; workflow stopped fail-closed.")
            assignment = row.get("assignment")
            value = row.get("value")
            if not isinstance(assignment, Mapping) or not assignment or not isinstance(value, bool):
                raise AgentWorkflowError("Truth-table assignment/value is malformed; workflow stopped fail-closed.")
            canonical_assignment = json.dumps(
                dict(assignment), ensure_ascii=True, sort_keys=True, separators=(",", ":"),
            )
            branch_id = "br_logic_" + hashlib.sha256(
                f"{workflow_id}:{step_id}:{formula_hash}:{canonical_assignment}".encode("utf-8")
            ).hexdigest()[:32]
            assignment_text = ", ".join(
                f"{name}={'И' if item else 'Л'}"
                for name, item in sorted(assignment.items())
            )
            decision = "supported" if value else "rejected"
            reason = (
                "формула истинна при данном назначении"
                if value else "контрпример: формула ложна при данном назначении"
                if query.get("question") in {"tautology", "entailment"}
                else "назначение не является свидетелем выполнимости: формула ложна"
            )
            branches = {item.branch_id: item for item in manager.list_branches(task_id)}
            branch = branches.get(branch_id)
            if branch is None:
                branch = manager.fork_branch(
                    task_id, hypothesis_id,
                    title=f"Таблица истинности · строка {index + 1}",
                    condition=f"Формула SHA-256 {formula_hash[:12]}; назначение: {assignment_text}.",
                    parent_branch_id=root_branch_id, branch_id=branch_id,
                    parent_provenance_ids=tuple(parents),
                )
            if branch.status == "open" or (branch.status == "inconclusive" and verdict == "pending"):
                branch = manager.transition_branch(
                    task_id, branch_id, "running",
                    reason="Алгоритм перебрал назначение; ожидается независимая проверка артефакта.",
                )
            manager.record_branch_evidence(
                task_id, branch_id,
                {
                    "kind": "truth_table_assignment",
                    "formula_sha256": formula_hash,
                    "row_index": index,
                    "assignment": dict(assignment),
                    "formula_value": value,
                    "question": query.get("question", "satisfiable"),
                    "decision": decision,
                    "reason": reason,
                    "artifact_sha256": step_event.payload.get("output_sha256"),
                },
                parent_provenance_ids=tuple(parents),
            )
            target_status = (
                decision if verdict == "passed"
                else "inconclusive" if verdict in {"failed", "inconclusive"}
                else "running"
            )
            current = next(
                item for item in manager.list_branches(task_id)
                if item.branch_id == branch_id
            )
            if target_status == "running" or current.status == target_status:
                continue
            if current.status in {"supported", "rejected", "pruned", "blocked", "cancelled", "superseded"}:
                raise AgentWorkflowError(
                    f"Branch {branch_id} has terminal status {current.status}, "
                    f"but verified evidence requires {target_status}."
                )
            if current.status == "inconclusive" and target_status in {"supported", "rejected"}:
                manager.transition_branch(
                    task_id, branch_id, "running",
                    reason="Получено повторно восстановленное независимое подтверждение.",
                )
            current = next(
                item for item in manager.list_branches(task_id)
                if item.branch_id == branch_id
            )
            if current.status == "running":
                manager.transition_branch(
                    task_id, branch_id, target_status,
                    reason=reason if verdict == "passed" else (
                        "Проверка артефакта не завершилась passed; ветвь не подтверждается."
                    ),
                    parent_provenance_ids=tuple(parents),
                )

        omitted = len(rows) - min(len(rows), maximum)
        if omitted:
            limit_branch_id = "br_logic_limit_" + hashlib.sha256(
                f"{workflow_id}:{step_id}:{formula_hash}:{maximum}".encode("utf-8")
            ).hexdigest()[:24]
            limit_branches = {item.branch_id: item for item in manager.list_branches(task_id)}
            limit_branch = limit_branches.get(limit_branch_id)
            if limit_branch is None:
                limit_branch = manager.fork_branch(
                    task_id, hypothesis_id,
                    title="Ограничение детализации ветвей",
                    condition=f"Из {len(rows)} назначений отдельно записаны первые {maximum}; пропущено {omitted}.",
                    parent_branch_id=root_branch_id, branch_id=limit_branch_id,
                    parent_provenance_ids=tuple(parents),
                )
            if limit_branch.status == "open" or (limit_branch.status == "inconclusive" and verdict == "pending"):
                limit_branch = manager.transition_branch(
                    task_id, limit_branch_id, "running",
                    reason="Достигнут лимит durable-ветвей для одного workflow.",
                )
            manager.record_branch_evidence(
                task_id, limit_branch_id,
                {
                    "kind": "branch_trace_limit",
                    "formula_sha256": formula_hash,
                    "total_rows": len(rows),
                    "recorded_rows": maximum,
                    "omitted_rows": omitted,
                    "reason": "лимит durable-ветвей 256; вычисление truth table завершено полностью",
                    "artifact_sha256": step_event.payload.get("output_sha256"),
                    "decision": "inconclusive",
                },
                parent_provenance_ids=tuple(parents),
            )
            if verdict in {"failed", "inconclusive", "passed"}:
                current_limit = next(
                    item for item in manager.list_branches(task_id)
                    if item.branch_id == limit_branch_id
                )
                if current_limit.status in {"supported", "rejected", "pruned", "blocked", "cancelled", "superseded"}:
                    raise AgentWorkflowError("Branch trace-limit record has an inconsistent terminal status.")
                if current_limit.status == "running":
                    manager.transition_branch(
                        task_id, limit_branch_id, "inconclusive",
                        reason="Не все назначения представлены отдельными durable-ветвями.",
                        parent_provenance_ids=tuple(parents),
                    )

    def _finalize_verification_hypothesis(
        self,
        workflow_id: str,
        step_id: str,
        task_id: str | None,
        execution_id: str | None,
        output_sha256: str | None,
        verdict: str,
        *,
        reason: str,
        parent_provenance_ids: tuple[str, ...] = (),
        on_event: Callable[[StreamEvent], None] | None,
    ) -> None:
        hypothesis_id, branch_id = self._ensure_verification_hypothesis(
            workflow_id, step_id, task_id, execution_id, output_sha256,
            on_event=on_event,
        )
        manager = HypothesisManager(TaskRuntime(self.store), on_event=on_event)
        hypothesis_status = {
            "passed": "supported", "failed": "rejected", "inconclusive": "inconclusive",
        }.get(verdict)
        if hypothesis_status is None:
            raise AgentWorkflowError(f"Unsupported verifier verdict for hypothesis: {verdict!r}.")
        branch_status = hypothesis_status
        hypothesis = next(
            item for item in manager.list_hypotheses(task_id)
            if item.hypothesis_id == hypothesis_id
        )
        if hypothesis.status == "proposed":
            hypothesis = manager.transition_hypothesis(
                task_id, hypothesis_id, "testing",
                reason="Результат ожидает независимого verdict.",
            )
        if hypothesis.status != hypothesis_status:
            try:
                manager.transition_hypothesis(
                    task_id, hypothesis_id, hypothesis_status, reason=reason,
                    parent_provenance_ids=parent_provenance_ids,
                )
            except ValueError as exc:
                raise AgentWorkflowError(
                    f"Cannot reconcile hypothesis {hypothesis_id} with verifier verdict {verdict}: {exc}"
                ) from exc
        branch = next(
            item for item in manager.list_branches(task_id)
            if item.branch_id == branch_id
        )
        if branch.status == "open":
            branch = manager.transition_branch(
                task_id, branch_id, "running",
                reason="Независимая проверка начала выполняться.",
            )
        if branch.status != branch_status:
            try:
                manager.transition_branch(
                    task_id, branch_id, branch_status, reason=reason,
                    parent_provenance_ids=parent_provenance_ids,
                )
            except ValueError as exc:
                raise AgentWorkflowError(
                    f"Cannot reconcile branch {branch_id} with verifier verdict {verdict}: {exc}"
                ) from exc
        self._sync_algorithmic_branches(
            workflow_id, step_id, task_id, verdict=verdict, on_event=on_event,
        )

    def _reconcile_workflow_hypotheses(
        self,
        workflow_id: str,
        *,
        on_event: Callable[[StreamEvent], None] | None,
    ) -> None:
        events = self.store.list_events(correlation_id=workflow_id)
        verification_events_by_target: dict[str, list[EventRecord]] = {}
        for verification_event in events:
            if verification_event.event_type not in {
                "agent.workflow_verification_completed",
                "agent.workflow_verification_failed",
                "agent.workflow_verification_inconclusive",
            }:
                continue
            target_id = verification_event.payload.get("target_step_id")
            if not isinstance(target_id, str) or not target_id:
                raise AgentWorkflowError(
                    "Durable verifier event has no target step identity; reconciliation stopped fail-closed."
                )
            verification_events_by_target.setdefault(target_id, []).append(verification_event)
        for target_id, target_events in verification_events_by_target.items():
            if len(target_events) != 1:
                raise AgentWorkflowError(
                    f"Multiple terminal verifier events exist for {target_id}; contradictory history is not reconciled."
                )
        verification_by_target = {
            target_id: target_events[0]
            for target_id, target_events in verification_events_by_target.items()
        }
        executor_events_by_step: dict[str, EventRecord] = {}
        for executor_event in events:
            executor_payload = executor_event.payload
            if (
                executor_event.event_type != "agent.workflow_step_completed"
                or executor_payload.get("role") != "executor"
                or executor_payload.get("requires_verification") is not True
            ):
                continue
            executor_step_id = executor_payload.get("step_id")
            if not isinstance(executor_step_id, str) or not executor_step_id:
                raise AgentWorkflowError(
                    "Completed executor history has no step identity; reconciliation stopped fail-closed."
                )
            if executor_step_id in executor_events_by_step:
                raise AgentWorkflowError(
                    f"Multiple completed executor events exist for {executor_step_id}; "
                    "reconciliation stopped fail-closed."
                )
            executor_events_by_step[executor_step_id] = executor_event
        orphaned_targets = set(verification_by_target) - set(executor_events_by_step)
        if orphaned_targets:
            raise AgentWorkflowError(
                "Durable verifier event has no matching completed executor target; "
                "reconciliation stopped fail-closed."
            )
        for event in events:
            if event.event_type != "agent.workflow_step_completed":
                continue
            payload = event.payload
            if payload.get("role") != "executor" or not payload.get("requires_verification"):
                continue
            task_id = payload.get("task_id")
            execution_id = payload.get("execution_id")
            output_sha256 = payload.get("output_sha256")
            step_id = payload.get("step_id")
            if (
                not all(isinstance(item, str) and item for item in (
                    task_id, execution_id, output_sha256, step_id,
                ))
                or not re.fullmatch(r"[0-9a-f]{64}", output_sha256 or "")
                or not isinstance(payload.get("plan_sha256"), str)
                or not re.fullmatch(r"[0-9a-f]{64}", payload.get("plan_sha256", ""))
            ):
                raise AgentWorkflowError(
                    "Completed executor history has malformed task/execution identity or output SHA-256; "
                    "verification reconciliation stopped fail-closed."
                )
            verification = verification_by_target.get(step_id)
            if verification is None:
                verdict = "inconclusive"
                reason = "Workflow завершился до получения независимого verdict; результат не подтверждён."
                parents: tuple[str, ...] = ()
            else:
                verifier_identity_fields = (
                    verification.payload.get("verifier_step_id"),
                    verification.payload.get("verifier_agent_id"),
                    verification.payload.get("verifier_agent_version"),
                    verification.payload.get("verifier_execution_id"),
                    verification.payload.get("verification_id"),
                )
                verdict = verification.payload.get("verdict")
                verifier_output_sha256 = verification.payload.get("verifier_output_sha256")
                expected_hypothesis_id, expected_branch_id = self._hypothesis_ids(workflow_id, step_id)
                expected_status = verdict if isinstance(verdict, str) else None
                if (
                    verification.payload.get("workflow_id") != workflow_id
                    or verification.payload.get("plan_sha256") != payload.get("plan_sha256")
                    or verification.payload.get("target_execution_id") != execution_id
                    or not all(isinstance(item, str) and item for item in verifier_identity_fields)
                    or not isinstance(verifier_output_sha256, str)
                    or not re.fullmatch(r"[0-9a-f]{64}", verifier_output_sha256)
                    or verification.payload.get("verification_status") != expected_status
                    or verification.payload.get("hypothesis_id") != expected_hypothesis_id
                    or verification.payload.get("branch_id") != expected_branch_id
                    or verification.payload.get("verifier_step_id") == step_id
                    or verification.payload.get("verifier_agent_id") == payload.get("agent_id")
                ):
                    raise AgentWorkflowError(
                        f"Verifier event for {step_id} has mismatched workflow, plan, target execution, "
                        "verdict status, hypothesis/branch identity or non-independent agent identity; "
                        "or malformed verifier identity; reconciliation stopped fail-closed."
                    )
                expected_event_type = ({
                    "passed": "agent.workflow_verification_completed",
                    "failed": "agent.workflow_verification_failed",
                    "inconclusive": "agent.workflow_verification_inconclusive",
                }.get(verdict) if isinstance(verdict, str) else None)
                if expected_event_type != verification.event_type:
                    raise AgentWorkflowError(
                        f"Verifier event for {step_id} has a malformed or contradictory verdict; "
                        "reconciliation stopped fail-closed."
                    )
                if (
                    verification.payload.get("checked_output_sha256") != output_sha256
                    or verification.payload.get("independent") is not True
                    or not isinstance(verification.payload.get("evidence"), str)
                    or not verification.payload.get("evidence", "").strip()
                    or not isinstance(verification.payload.get("method_id"), str)
                    or not verification.payload.get("method_id", "").strip()
                ):
                    raise AgentWorkflowError(
                        f"Verifier event for {step_id} has malformed evidence or a mismatched output hash; "
                        "reconciliation stopped fail-closed."
                    )
                reason = verification.payload["evidence"]
                # Validate algorithmic trace integrity before checking its provenance
                # binding. This preserves the specific fail-closed diagnosis for a
                # malformed or oversized artifact and guarantees no branch side effects.
                executor_output = payload.get("output")
                artifact = (
                    executor_output.get("result")
                    if isinstance(executor_output, Mapping) else None
                )
                if isinstance(artifact, Mapping):
                    trace_specs = (
                        ("route_trace", "route_trace_total_count", "route_trace_omitted_count", "graph"),
                        ("rule_match_trace", "rule_match_trace_total_count", "rule_match_trace_omitted_count", "horn"),
                    )
                    active_traces = [spec for spec in trace_specs if spec[0] in artifact]
                    if len(active_traces) > 1:
                        raise AgentWorkflowError(
                            "Algorithmic artifact contains multiple incompatible branch traces."
                        )
                    if active_traces:
                        trace_key, total_key, omitted_key, family = active_traces[0]
                        trace_rows = artifact.get(trace_key)
                        trace_total = artifact.get(total_key)
                        trace_omitted = artifact.get(omitted_key)
                        if (
                            not isinstance(trace_rows, (list, tuple))
                            or isinstance(trace_total, bool) or not isinstance(trace_total, int) or trace_total < 0
                            or isinstance(trace_omitted, bool) or not isinstance(trace_omitted, int) or trace_omitted < 0
                            or len(trace_rows) > 128
                            or trace_total != len(trace_rows) + trace_omitted
                        ):
                            raise AgentWorkflowError(
                                f"{family} branch trace is malformed or exceeds its bounded contract; workflow stopped fail-closed."
                            )
                        trace_bytes = 0
                        for index, trace_row in enumerate(trace_rows, start=1):
                            if not isinstance(trace_row, Mapping):
                                raise AgentWorkflowError(
                                    f"{family} trace row is not an object; workflow stopped fail-closed."
                                )
                            canonical_row = _clone_json(trace_row)
                            encoded_row = json.dumps(
                                canonical_row, ensure_ascii=True, sort_keys=True,
                                separators=(",", ":"), allow_nan=False,
                            ).encode("utf-8")
                            if len(encoded_row) > MAX_ALGORITHMIC_TRACE_RECORD_BYTES:
                                raise AgentWorkflowError(
                                    f"{family} branch trace record exceeds {MAX_ALGORITHMIC_TRACE_RECORD_BYTES} bytes; workflow stopped fail-closed."
                                )
                            if trace_bytes + len(encoded_row) > MAX_ALGORITHMIC_TRACE_TOTAL_BYTES:
                                raise AgentWorkflowError(
                                    f"{family} branch trace total exceeds {MAX_ALGORITHMIC_TRACE_TOTAL_BYTES} bytes; workflow stopped fail-closed."
                                )
                            trace_bytes += len(encoded_row)
                            sequence = canonical_row.get("sequence")
                            if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence != index:
                                raise AgentWorkflowError(
                                    f"{family} trace sequence is not a contiguous prefix; workflow stopped fail-closed."
                                )
                            if family == "graph" and canonical_row.get("decision") not in {"queued", "pruned", "stale"}:
                                raise AgentWorkflowError("Unknown graph route decision; workflow stopped fail-closed.")
                            if family == "horn" and not isinstance(canonical_row.get("matched"), bool):
                                raise AgentWorkflowError("Horn trace matched flag is malformed; workflow stopped fail-closed.")
                        if not isinstance(executor_output, Mapping) or _digest(executor_output) != output_sha256:
                            raise AgentWorkflowError(
                                f"{family} branch evidence artifact does not match executor output SHA-256; workflow stopped fail-closed."
                            )
                target_subject_id = _stable_id("verification_subject", f"{workflow_id}:{step_id}")
                verification_provenance = self.store.list_provenance(
                    subject_type="agent_workflow_verification",
                    subject_id=target_subject_id,
                )
                if not verification_provenance:
                    raise AgentWorkflowError(
                        f"Verifier event for {step_id} has no independent verifier provenance; "
                        "reconciliation stopped fail-closed."
                    )
                if (
                    len(verification_provenance) != 1
                    or verification.provenance_ids
                    != (verification_provenance[0].provenance_id,)
                ):
                    raise AgentWorkflowError(
                        f"Verifier event for {step_id} does not reference its independent verifier provenance; "
                        "reconciliation stopped fail-closed."
                    )
                verification_record = verification_provenance[0]
                target_step_provenance = self.store.list_provenance(
                    subject_type="agent_workflow_step",
                    subject_id=_stable_id("step_subject", f"{workflow_id}:{step_id}"),
                )
                verifier_execution_provenance = self.store.list_provenance(
                    subject_type="agent_execution",
                    subject_id=verification.payload["verifier_execution_id"],
                )
                required_lineage = {
                    target_step_provenance[-1].provenance_id if target_step_provenance else None,
                    verifier_execution_provenance[-1].provenance_id if verifier_execution_provenance else None,
                }
                required_lineage.discard(None)
                expected_details = {
                    "workflow_id": workflow_id,
                    "plan_sha256": payload["plan_sha256"],
                    "target_step_id": step_id,
                    "target_output_sha256": output_sha256,
                    "verifier_step_id": verification.payload["verifier_step_id"],
                    "verifier_agent_id": verification.payload["verifier_agent_id"],
                    "verifier_agent_version": verification.payload["verifier_agent_version"],
                    "method_id": verification.payload["method_id"],
                    "verdict": verdict,
                }
                if (
                    len(required_lineage) != 2
                    or not required_lineage.issubset(set(verification_record.parent_ids))
                    or len(verification_record.parent_ids) != len(set(verification_record.parent_ids))
                    or verification_record.artifact_sha256 != verifier_output_sha256
                    or any(
                        verification_record.details.get(key) != value
                        for key, value in expected_details.items()
                    )
                ):
                    raise AgentWorkflowError(
                        f"Verifier provenance for {step_id} has incomplete or mismatched artifact lineage; "
                        "reconciliation stopped fail-closed."
                    )
                parents = (verification_record.provenance_id,)
            self._finalize_verification_hypothesis(
                workflow_id, step_id, task_id, execution_id, output_sha256, verdict,
                reason=reason, parent_provenance_ids=parents, on_event=on_event,
            )

    @staticmethod
    def _step_result(event: EventRecord) -> AgentWorkflowStepResult:
        payload = event.payload
        return AgentWorkflowStepResult(
            step_id=payload["step_id"],
            agent_id=payload["agent_id"],
            status=payload["status"],
            execution_id=payload.get("execution_id"),
            task_id=payload.get("task_id"),
            output=payload.get("output"),
            output_sha256=payload.get("output_sha256"),
            verification_status=payload.get("verification_status"),
            verification_independent=payload.get("verification_independent"),
            role=payload.get("role", "executor"),
            verifies=payload.get("verifies"),
            depends_on=tuple(payload.get("depends_on", ())),
            error=payload.get("error"),
        )

    def _persist_verification(
        self,
        workflow_id: str,
        plan_sha256: str,
        verifier_step: Mapping[str, Any],
        target_step: Mapping[str, Any],
        verifier_pin: Mapping[str, Any],
        target_metadata: Mapping[str, Any],
        verifier_result: AgentExecutionResult,
        verifier_output: Mapping[str, Any],
        *,
        on_event: Callable[[StreamEvent], None] | None,
    ) -> tuple[str, VerificationStatus]:
        existing_event = next(
            (
                event for event in self.store.list_events(correlation_id=workflow_id)
                if event.event_type in {
                    "agent.workflow_verification_completed",
                    "agent.workflow_verification_failed",
                    "agent.workflow_verification_inconclusive",
                }
                and event.payload.get("target_step_id") == target_step["step_id"]
                and event.payload.get("verifier_step_id") == verifier_step["step_id"]
            ),
            None,
        )
        if existing_event is not None:
            verdict = existing_event.payload["verdict"]
            target_subject_id = _stable_id(
                "verification_subject", f"{workflow_id}:{target_step['step_id']}",
            )
            parents = tuple(
                item.provenance_id for item in self.store.list_provenance(
                    subject_type="agent_workflow_verification", subject_id=target_subject_id,
                )
            )
            self._finalize_verification_hypothesis(
                workflow_id, target_step["step_id"], target_metadata.get("task_id"),
                target_metadata.get("execution_id"), target_metadata.get("output_sha256"),
                verdict, reason=str(existing_event.payload.get("evidence") or f"Verifier verdict: {verdict}."),
                parent_provenance_ids=parents, on_event=on_event,
            )
            return verdict, VerificationStatus(existing_event.payload["verification_status"])
        verdict = verifier_output.get("verdict")
        checked_hash = verifier_output.get("checked_output_sha256")
        evidence = verifier_output.get("evidence")
        method_id = verifier_output.get("method_id")
        if verdict not in {"passed", "failed", "inconclusive"}:
            raise AgentWorkflowError("Verifier output verdict must be passed, failed or inconclusive.")
        if checked_hash != target_metadata.get("output_sha256"):
            raise AgentWorkflowError("Verifier checked_output_sha256 does not match the target artifact.")
        if not isinstance(evidence, str) or not evidence.strip() or len(evidence) > 4096:
            raise AgentWorkflowError("Verifier evidence must be a non-empty string of at most 4096 characters.")
        if not isinstance(method_id, str) or not method_id.strip() or len(method_id) > 128:
            raise AgentWorkflowError("Verifier method_id must be a non-empty string of at most 128 characters.")

        status = {
            "passed": VerificationStatus.PASSED,
            "failed": VerificationStatus.FAILED,
            "inconclusive": VerificationStatus.INCONCLUSIVE,
        }[verdict]
        target_step_id = target_step["step_id"]
        target_subject_id = _stable_id("step_subject", f"{workflow_id}:{target_step_id}")
        verification_id = _stable_id("verification", f"{workflow_id}:{target_step_id}")
        verifier_output_sha256 = _digest(verifier_output)
        target_provenance = self.store.list_provenance(
            subject_type="agent_workflow_step", subject_id=target_subject_id,
        )
        verifier_provenance = self.store.list_provenance(
            subject_type="agent_execution", subject_id=verifier_result.execution_id,
        )
        parent_ids = []
        if target_provenance:
            parent_ids.append(target_provenance[-1].provenance_id)
        if verifier_provenance:
            parent_ids.append(verifier_provenance[-1].provenance_id)
        provenance = ProvenanceRecord(
            subject_type="agent_workflow_verification",
            subject_id=_stable_id("verification_subject", f"{workflow_id}:{target_step_id}"),
            origin_type=ProvenanceType.DERIVED_VALUE,
            source=f"workflow_step:{workflow_id}:{target_step_id}",
            provenance_id=_stable_id("verification_provenance", f"{workflow_id}:{target_step_id}"),
            method="AgentCoordinator.verify",
            method_version=AGENT_COORDINATOR_VERSION,
            parent_ids=tuple(parent_ids),
            artifact_sha256=verifier_output_sha256,
            details={
                "workflow_id": workflow_id,
                "plan_sha256": plan_sha256,
                "target_step_id": target_step_id,
                "target_output_sha256": checked_hash,
                "verifier_step_id": verifier_step["step_id"],
                "verifier_agent_id": verifier_step["agent_id"],
                "verifier_agent_version": verifier_pin["version"],
                "method_id": method_id,
                "verdict": verdict,
            },
            created_at=_now(),
        )
        verification = VerificationRecord(
            subject_type="agent_workflow_step",
            subject_id=target_subject_id,
            verifier=f"{verifier_step['agent_id']}@{verifier_pin['version']}",
            method=method_id,
            verification_id=verification_id,
            status=status,
            task_id=verifier_result.task_id,
            independent=True,
            evidence=(
                f"target_output_sha256:{checked_hash}",
                f"verifier_output_sha256:{verifier_output_sha256}",
                evidence,
            ),
            details={
                "workflow_id": workflow_id,
                "target_step_id": target_step_id,
                "target_agent_id": target_step["agent_id"],
                "target_agent_version": target_metadata["agent_version"],
                "target_execution_id": target_metadata["execution_id"],
                "verifier_step_id": verifier_step["step_id"],
                "verifier_agent_id": verifier_step["agent_id"],
                "verifier_agent_version": verifier_pin["version"],
                "method_id": method_id,
                "verdict": verdict,
                "checked_output_sha256": checked_hash,
            },
            checked_at=_now(),
        )
        event_type = {
            "passed": "agent.workflow_verification_completed",
            "failed": "agent.workflow_verification_failed",
            "inconclusive": "agent.workflow_verification_inconclusive",
        }[verdict]
        self._publish(
            workflow_id, event_type, target_step_id,
            f"Независимая проверка {target_step_id}: {verdict} ({verifier_step['agent_id']}).",
            {
                "workflow_id": workflow_id,
                "plan_sha256": plan_sha256,
                "target_step_id": target_step_id,
                "verifier_step_id": verifier_step["step_id"],
                "verifier_agent_id": verifier_step["agent_id"],
                "verifier_agent_version": verifier_pin["version"],
                "verdict": verdict,
                "verification_status": status.value,
                "independent": True,
                "checked_output_sha256": checked_hash,
                "verifier_output_sha256": verifier_output_sha256,
                "method_id": method_id,
                "evidence": evidence,
                "verification_id": verification_id,
                "target_execution_id": target_metadata["execution_id"],
                "verifier_execution_id": verifier_result.execution_id,
                "hypothesis_id": self._hypothesis_ids(workflow_id, target_step_id)[0],
                "branch_id": self._hypothesis_ids(workflow_id, target_step_id)[1],
            },
            task_id=verifier_result.task_id,
            provenance=provenance,
            verification=verification,
            on_event=on_event,
        )
        target_subject_id = _stable_id("verification_subject", f"{workflow_id}:{target_step_id}")
        verification_parents = tuple(
            item.provenance_id for item in self.store.list_provenance(
                subject_type="agent_workflow_verification", subject_id=target_subject_id,
            )
        )
        self._finalize_verification_hypothesis(
            workflow_id, target_step_id, target_metadata.get("task_id"),
            target_metadata.get("execution_id"), target_metadata.get("output_sha256"),
            verdict, reason=evidence, parent_provenance_ids=verification_parents,
            on_event=on_event,
        )
        return verdict, status

    def _restore_terminal(
        self, workflow_id: str, plan_sha256: str, events: tuple[EventRecord, ...],
        terminal: EventRecord,
    ) -> AgentWorkflowResult:
        self._reconcile_workflow_hypotheses(workflow_id, on_event=None)
        step_results = [
            self._step_result(event)
            for event in events
            if event.event_type in {
                "agent.workflow_step_completed", "agent.workflow_step_failed",
                "agent.workflow_step_cancelled",
            }
        ]
        for event in events:
            if event.event_type not in {
                "agent.workflow_verification_completed",
                "agent.workflow_verification_failed",
                "agent.workflow_verification_inconclusive",
            }:
                continue
            target_id = event.payload.get("target_step_id")
            verdict = event.payload.get("verdict")
            for index, step in enumerate(step_results):
                if step.step_id == target_id:
                    step_results[index] = replace(
                        step,
                        verification_status=verdict,
                        verification_independent=True,
                    )
                    break
        steps = tuple(step_results)
        outputs = {
            step.step_id: dict(step.output)
            for step in steps if step.status == "succeeded" and step.output is not None
        }
        status = (
            AgentWorkflowStatus.SUCCEEDED if terminal.event_type == "agent.workflow_completed"
            else AgentWorkflowStatus.CANCELLED if terminal.event_type == "agent.workflow_cancelled"
            else AgentWorkflowStatus.FAILED
        )
        return AgentWorkflowResult(
            workflow_id=workflow_id, plan_sha256=plan_sha256, status=status,
            steps=steps, outputs=outputs, event_id=terminal.event_id,
            duplicate=True, error=terminal.payload.get("error") or terminal.payload.get("reason"),
        )

    def _validate_operation_budgets(
        self,
        ordered_steps: tuple[dict[str, Any], ...],
        agent_pins: Mapping[str, Mapping[str, Any]],
    ) -> None:
        """Preflight every step against its pinned active agent's operation budget."""
        limits: dict[str, int | None] = {}
        for step in ordered_steps:
            agent_id = step["agent_id"]
            if agent_id not in limits:
                active = self.factory.get_active_agent(agent_id)
                pin = agent_pins.get(agent_id)
                if (
                    active is None
                    or not isinstance(pin, Mapping)
                    or active["pointer"].get("candidate_id") != pin.get("candidate_id")
                    or active["pointer"].get("version") != pin.get("version")
                    or active["artifact"].get("spec_sha256") != pin.get("spec_sha256")
                ):
                    limits[agent_id] = None
                else:
                    budgets = active["artifact"]["spec"].get("budgets")
                    limit = budgets.get("max_operations") if isinstance(budgets, Mapping) else None
                    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
                        raise AgentWorkflowError(
                            f"Active agent {agent_id!r} has an invalid max_operations budget."
                        )
                    limits[agent_id] = limit
            limit = limits[agent_id]
            if limit is not None and len(step["operations"]) > limit:
                raise AgentWorkflowError(
                    f"Step {step['step_id']!r} declares {len(step['operations'])} operations; "
                    f"active agent {agent_id!r} allows at most {limit}."
                )

    def execute(
        self,
        plan: Mapping[str, Any],
        *,
        on_event: Callable[[StreamEvent], None] | None = None,
        cancellation: CancellationToken | None = None,
    ) -> AgentWorkflowResult:
        with self._lock:
            return self._execute(plan, on_event=on_event, cancellation=cancellation)

    def _execute(
        self,
        plan: Mapping[str, Any],
        *,
        on_event: Callable[[StreamEvent], None] | None = None,
        cancellation: CancellationToken | None = None,
    ) -> AgentWorkflowResult:
        normalized, ordered_steps, plan_sha256 = _normalise_plan(plan)
        workflow_id = normalized["workflow_id"]
        title = normalized["title"]
        token = cancellation or CancellationToken()
        token.add_checker(lambda: self.stop_controller.is_stop_requested(workflow_id))
        prior_events = self.store.list_events(correlation_id=workflow_id)
        for event in prior_events:
            prior_hash = event.payload.get("plan_sha256")
            if prior_hash is not None and prior_hash != plan_sha256:
                raise AgentWorkflowError(
                    "workflow_id is already bound to a different immutable plan; choose a new workflow_id."
                )
        terminal = next(
            (event for event in reversed(prior_events)
             if event.event_type in {
                 "agent.workflow_completed", "agent.workflow_failed", "agent.workflow_cancelled",
             }),
            None,
        )
        if terminal is not None:
            return self._restore_terminal(workflow_id, plan_sha256, prior_events, terminal)
        started_record = next(
            (event for event in prior_events if event.event_type == "agent.workflow_started"),
            None,
        )
        if started_record is None and self._should_stop(workflow_id, token):
            return self._finish_cancelled(
                workflow_id, plan_sha256, title, [], {},
                reason=token.reason, on_event=on_event, remaining_steps=ordered_steps,
            )
        if started_record is None:
            agent_pins: dict[str, dict[str, Any]] = {}
            for step in ordered_steps:
                agent_id = step["agent_id"]
                if agent_id in agent_pins:
                    continue
                active = self.factory.get_active_agent(agent_id)
                if active is None:
                    raise AgentFactoryError(f"Agent {agent_id!r} has no active version for this workflow.")
                agent_pins[agent_id] = {
                    "candidate_id": active["pointer"]["candidate_id"],
                    "version": active["pointer"]["version"],
                    "spec_sha256": active["artifact"]["spec_sha256"],
                    "capability_ids": sorted(
                        item["capability_id"] for item in active["artifact"]["spec"]["capabilities"]
                    ),
                }
            by_id = {step["step_id"]: step for step in ordered_steps}
            for verifier_step in ordered_steps:
                if verifier_step["role"] != "verifier":
                    continue
                target_step = by_id[verifier_step["verifies"]]
                target_pin = agent_pins[target_step["agent_id"]]
                verifier_pin = agent_pins[verifier_step["agent_id"]]
                if (
                    verifier_step["agent_id"] == target_step["agent_id"]
                    or verifier_pin["candidate_id"] == target_pin["candidate_id"]
                    or verifier_pin["spec_sha256"] == target_pin["spec_sha256"]
                    or not set(verifier_pin["capability_ids"]).isdisjoint(target_pin["capability_ids"])
                ):
                    raise AgentWorkflowError(
                        f"Verifier {verifier_step['step_id']!r} must use a distinct agent and disjoint capability set."
                    )
            _validate_expected_agent_pins(normalized.get("agent_pins", {}), agent_pins)
            self._validate_operation_budgets(ordered_steps, agent_pins)
            with self.store.transaction():
                if self._should_stop(workflow_id, token):
                    return self._finish_cancelled(
                        workflow_id, plan_sha256, title, [], {},
                        reason=token.reason, on_event=on_event, remaining_steps=ordered_steps,
                    )
                self._publish(
                    workflow_id, "agent.workflow_started", "start",
                    f"Координатор: начат сценарий «{normalized['title']}».",
                    {
                        "workflow_id": workflow_id, "plan_sha256": plan_sha256,
                        "title": normalized["title"], "step_count": len(ordered_steps),
                        "agent_pins": agent_pins,
                        "status": "running",
                    },
                    on_event=on_event,
                )
        else:
            agent_pins = started_record.payload.get("agent_pins")
            if not isinstance(agent_pins, Mapping):
                raise AgentWorkflowError("Stored workflow start event has no valid agent version pins.")
            _validate_expected_agent_pins(normalized.get("agent_pins", {}), agent_pins)
            self._validate_operation_budgets(ordered_steps, agent_pins)

        outputs: dict[str, dict[str, Any]] = {}
        metadata: dict[str, dict[str, Any]] = {}
        step_results: list[AgentWorkflowStepResult] = []
        verified_targets = {
            event.payload.get("target_step_id")
            for event in prior_events
            if event.event_type == "agent.workflow_verification_completed"
        }
        verification_events = {
            event.payload.get("target_step_id"): event
            for event in prior_events
            if event.event_type in {
                "agent.workflow_verification_completed",
                "agent.workflow_verification_failed",
                "agent.workflow_verification_inconclusive",
            }
        }
        by_id = {step["step_id"]: step for step in ordered_steps}
        for position, step in enumerate(ordered_steps):
            step_id = step["step_id"]
            existing_step = next(
                (event for event in prior_events
                 if event.event_type == "agent.workflow_step_completed"
                 and event.payload.get("step_id") == step_id),
                None,
            )
            if existing_step is not None:
                restored = self._step_result(existing_step)
                if step["role"] == "executor":
                    verification_event = verification_events.get(step_id)
                    if verification_event is not None:
                        restored = replace(
                            restored,
                            verification_status=verification_event.payload.get("verdict"),
                            verification_independent=True,
                        )
                step_results.append(restored)
                if restored.output is not None:
                    outputs[step_id] = dict(restored.output)
                metadata[step_id] = {
                    "output_sha256": existing_step.payload.get("output_sha256"),
                    "agent_id": existing_step.payload.get("agent_id"),
                    "agent_version": existing_step.payload.get("agent_version"),
                    "candidate_id": existing_step.payload.get("candidate_id"),
                    "spec_sha256": existing_step.payload.get("spec_sha256"),
                    "execution_id": existing_step.payload.get("execution_id"),
                    "task_id": existing_step.payload.get("task_id"),
                    "capability_ids": existing_step.payload.get("capability_ids", ()),
                }
                if step["role"] == "executor" and step["requires_verification"]:
                    self._ensure_verification_hypothesis(
                        workflow_id, step_id, restored.task_id, restored.execution_id,
                        existing_step.payload.get("output_sha256"), on_event=on_event,
                    )
                if step["role"] == "verifier":
                    verification_event = verification_events.get(step["verifies"])
                    if verification_event is not None:
                        for index, target_result in enumerate(step_results):
                            if target_result.step_id == step["verifies"]:
                                step_results[index] = replace(
                                    target_result,
                                    verification_status=verification_event.payload.get("verdict"),
                                    verification_independent=True,
                                )
                                break
                continue

            prior_failure = next(
                (event for event in prior_events
                 if event.event_type == "agent.workflow_step_failed"
                 and event.payload.get("step_id") == step_id),
                None,
            )
            if prior_failure is not None:
                failed = self._step_result(prior_failure)
                step_results.append(failed)
                return self._finish_failed(
                    workflow_id, plan_sha256, normalized["title"], step_results,
                    outputs, failed, on_event=on_event, cancellation=token,
                    remaining_steps=ordered_steps[position + 1:],
                )

            pin = agent_pins.get(step["agent_id"])
            active = self.factory.get_active_agent(step["agent_id"])
            if (
                not isinstance(pin, Mapping) or active is None
                or active["pointer"]["candidate_id"] != pin.get("candidate_id")
                or active["pointer"]["version"] != pin.get("version")
                or active["artifact"]["spec_sha256"] != pin.get("spec_sha256")
            ):
                failed = AgentWorkflowStepResult(
                    step_id=step_id, agent_id=step["agent_id"], status="failed",
                    execution_id=None, task_id=None, output=None, output_sha256=None,
                    verification_status=None, role=step["role"], verifies=step["verifies"],
                    depends_on=tuple(step["depends_on"]),
                    error="Active agent version no longer matches the immutable workflow pin.",
                )
                self._publish(
                    workflow_id, "agent.workflow_step_failed", step_id,
                    f"Подзадача {step_id}: активная версия агента изменилась.",
                    {"workflow_id": workflow_id, "plan_sha256": plan_sha256, **failed.to_dict()},
                    on_event=on_event,
                )
                step_results.append(failed)
                return self._finish_failed(
                    workflow_id, plan_sha256, normalized["title"], step_results,
                    outputs, failed, on_event=on_event, cancellation=token,
                    remaining_steps=ordered_steps[position + 1:],
                )

            try:
                resolved_inputs = _resolve_references(step["inputs"], outputs, metadata)
            except AgentWorkflowError as exc:
                failed = AgentWorkflowStepResult(
                    step_id=step_id, agent_id=step["agent_id"], status="failed",
                    execution_id=None, task_id=None, output=None, output_sha256=None,
                    verification_status=None, role=step["role"], verifies=step["verifies"],
                    depends_on=tuple(step["depends_on"]),
                    error=f"{type(exc).__name__}: {str(exc)[:1000]}",
                )
                self._publish(
                    workflow_id, "agent.workflow_step_failed", step_id,
                    f"Подзадача {step_id}: не удалось передать результат зависимости.",
                    {"workflow_id": workflow_id, "plan_sha256": plan_sha256, **failed.to_dict()},
                    on_event=on_event,
                )
                step_results.append(failed)
                return self._finish_failed(
                    workflow_id, plan_sha256, normalized["title"], step_results,
                    outputs, failed, on_event=on_event, cancellation=token,
                    remaining_steps=ordered_steps[position + 1:],
                )
            input_sha256 = _digest(resolved_inputs)
            if self._should_stop(workflow_id, token):
                cancelled_step = AgentWorkflowStepResult(
                    step_id=step_id, agent_id=step["agent_id"], status="cancelled",
                    execution_id=None, task_id=None, output=None, output_sha256=None,
                    verification_status="not_run", role=step["role"],
                    verifies=step["verifies"], depends_on=tuple(step["depends_on"]),
                    error=token.reason,
                )
                self._publish(
                    workflow_id, "agent.workflow_step_cancelled", f"step-cancelled:{step_id}",
                    f"Подзадача {step_id} отменена до запуска.",
                    {"workflow_id": workflow_id, **cancelled_step.to_dict()},
                    on_event=on_event,
                )
                step_results.append(cancelled_step)
                return self._finish_cancelled(
                    workflow_id, plan_sha256, normalized["title"], step_results, outputs,
                    reason=token.reason, on_event=on_event,
                    remaining_steps=ordered_steps[position + 1:],
                )

            if not any(
                event.event_type == "agent.workflow_step_started"
                and event.payload.get("step_id") == step_id
                for event in prior_events
            ):
                self._publish(
                    workflow_id, "agent.workflow_step_started", step_id,
                    f"Назначена подзадача {step_id} агенту {step['agent_id']}.",
                    {
                        "workflow_id": workflow_id, "plan_sha256": plan_sha256,
                        "step_id": step_id, "agent_id": step["agent_id"],
                        "role": step["role"], "verifies": step["verifies"],
                        "requires_verification": step["requires_verification"],
                        "depends_on": step["depends_on"], "input_sha256": input_sha256,
                        "agent_version": pin["version"], "candidate_id": pin["candidate_id"],
                        "spec_sha256": pin["spec_sha256"], "status": "running",
                    },
                    on_event=on_event,
                )

            if self._should_stop(workflow_id, token):
                cancelled_step = AgentWorkflowStepResult(
                    step_id=step_id, agent_id=step["agent_id"], status="cancelled",
                    execution_id=None, task_id=None, output=None, output_sha256=None,
                    verification_status="not_run", role=step["role"],
                    verifies=step["verifies"], depends_on=tuple(step["depends_on"]),
                    error=token.reason,
                )
                self._publish(
                    workflow_id, "agent.workflow_step_cancelled", f"step-cancelled:{step_id}",
                    f"Подзадача {step_id} отменена до запуска.",
                    {"workflow_id": workflow_id, **cancelled_step.to_dict()},
                    on_event=on_event,
                )
                step_results.append(cancelled_step)
                return self._finish_cancelled(
                    workflow_id, plan_sha256, normalized["title"], step_results, outputs,
                    reason=token.reason, on_event=on_event,
                    remaining_steps=ordered_steps[position + 1:],
                )

            try:
                result = self.runtime.execute(
                    step["agent_id"], resolved_inputs, step["operations"],
                    step["output_bindings"],
                    title=f"{normalized['title']} / {step_id}",
                    on_event=on_event, cancellation=token,
                )
            except (AgentFactoryError, AgentExecutionError, ValueError, TypeError) as exc:
                failed = AgentWorkflowStepResult(
                    step_id=step_id, agent_id=step["agent_id"], status="failed",
                    execution_id=None, task_id=None, output=None, output_sha256=None,
                    verification_status=None, role=step["role"], verifies=step["verifies"],
                    depends_on=tuple(step["depends_on"]),
                    error=f"{type(exc).__name__}: {str(exc)[:1000]}",
                )
                self._publish(
                    workflow_id, "agent.workflow_step_failed", step_id,
                    f"Подзадача {step_id}: агент не смог выполнить запрос.",
                    {
                        "workflow_id": workflow_id, "plan_sha256": plan_sha256,
                        **failed.to_dict(),
                    },
                    on_event=on_event,
                )
                step_results.append(failed)
                return self._finish_failed(
                    workflow_id, plan_sha256, normalized["title"], step_results,
                    outputs, failed, on_event=on_event, cancellation=token,
                    remaining_steps=ordered_steps[position + 1:],
                )

            if result.status is AgentExecutionStatus.CANCELLED:
                cancelled_step = AgentWorkflowStepResult(
                    step_id=step_id, agent_id=step["agent_id"], status="cancelled",
                    execution_id=result.execution_id, task_id=result.task_id,
                    output=None, output_sha256=None,
                    verification_status=result.verification_status.value,
                    verification_independent=None, role=step["role"],
                    verifies=step["verifies"], depends_on=tuple(step["depends_on"]),
                    error=result.error or token.reason,
                )
                self._publish(
                    workflow_id, "agent.workflow_step_cancelled", f"step-cancelled:{step_id}",
                    f"Подзадача {step_id} остановлена внутри AgentRuntime.",
                    {"workflow_id": workflow_id, **cancelled_step.to_dict()},
                    on_event=on_event,
                )
                step_results.append(cancelled_step)
                return self._finish_cancelled(
                    workflow_id, plan_sha256, normalized["title"], step_results, outputs,
                    reason=result.error or token.reason, on_event=on_event,
                    remaining_steps=ordered_steps[position + 1:],
                )

            if result.status is not AgentExecutionStatus.SUCCEEDED or result.output is None:
                failed = AgentWorkflowStepResult(
                    step_id=step_id, agent_id=step["agent_id"], status="failed",
                    execution_id=result.execution_id, task_id=result.task_id,
                    output=None, output_sha256=None,
                    verification_status=result.verification_status.value,
                    role=step["role"], verifies=step["verifies"],
                    depends_on=tuple(step["depends_on"]),
                    error=result.error or "Agent execution did not produce a verified output.",
                )
                self._publish(
                    workflow_id, "agent.workflow_step_failed", step_id,
                    f"Подзадача {step_id}: выполнение завершилось ошибкой.",
                    {
                        "workflow_id": workflow_id, "plan_sha256": plan_sha256,
                        **failed.to_dict(),
                    },
                    task_id=result.task_id, on_event=on_event,
                )
                step_results.append(failed)
                return self._finish_failed(
                    workflow_id, plan_sha256, normalized["title"], step_results,
                    outputs, failed, on_event=on_event, cancellation=token,
                    remaining_steps=ordered_steps[position + 1:],
                )

            if result.agent_version != pin["version"] or result.candidate_id != pin["candidate_id"]:
                failed = AgentWorkflowStepResult(
                    step_id=step_id, agent_id=step["agent_id"], status="failed",
                    execution_id=result.execution_id, task_id=result.task_id,
                    output=None, output_sha256=None,
                    verification_status=result.verification_status.value,
                    role=step["role"], verifies=step["verifies"],
                    depends_on=tuple(step["depends_on"]),
                    error="Agent execution did not use the pinned active version.",
                )
                self._publish(
                    workflow_id, "agent.workflow_step_failed", step_id,
                    f"Подзадача {step_id}: исполнитель использовал версию вне workflow pin.",
                    {"workflow_id": workflow_id, "plan_sha256": plan_sha256, **failed.to_dict()},
                    task_id=result.task_id, on_event=on_event,
                )
                step_results.append(failed)
                return self._finish_failed(
                    workflow_id, plan_sha256, normalized["title"], step_results,
                    outputs, failed, on_event=on_event, cancellation=token,
                    remaining_steps=ordered_steps[position + 1:],
                )

            output = dict(result.output)
            output_sha256 = _digest(output)
            if len(_canonical(output).encode("utf-8")) > MAX_WORKFLOW_OUTPUT_BYTES:
                failed = AgentWorkflowStepResult(
                    step_id=step_id, agent_id=step["agent_id"], status="failed",
                    execution_id=result.execution_id, task_id=result.task_id,
                    output=None, output_sha256=output_sha256,
                    verification_status=result.verification_status.value,
                    role=step["role"], verifies=step["verifies"],
                    depends_on=tuple(step["depends_on"]),
                    error=f"Agent output exceeds workflow limit {MAX_WORKFLOW_OUTPUT_BYTES} bytes.",
                )
                self._publish(
                    workflow_id, "agent.workflow_step_failed", step_id,
                    f"Подзадача {step_id}: результат превышает лимит передачи.",
                    {"workflow_id": workflow_id, "plan_sha256": plan_sha256, **failed.to_dict()},
                    task_id=result.task_id, on_event=on_event,
                )
                step_results.append(failed)
                return self._finish_failed(
                    workflow_id, plan_sha256, normalized["title"], step_results,
                    outputs, failed, on_event=on_event, cancellation=token,
                    remaining_steps=ordered_steps[position + 1:],
                )

            if step["role"] == "verifier":
                target_id = step["verifies"]
                target_step = by_id[target_id]
                target_output = outputs.get(target_id)
                target_metadata = metadata.get(target_id)
                if target_output is None or target_metadata is None:
                    verifier_error = "Verifier target output or metadata is unavailable."
                    verdict = None
                    verification_status = None
                else:
                    try:
                        verdict, verification_status = self._persist_verification(
                            workflow_id, plan_sha256, step, target_step, pin,
                            target_metadata, result, output, on_event=on_event,
                        )
                        verifier_error = None
                    except AgentWorkflowError as exc:
                        verdict = None
                        verification_status = None
                        verifier_error = f"{type(exc).__name__}: {str(exc)[:1000]}"
                if verdict is not None:
                    for index, target_result in enumerate(step_results):
                        if target_result.step_id == target_id:
                            step_results[index] = replace(
                                target_result,
                                verification_status=verdict,
                                verification_independent=True,
                            )
                            break
                if verdict == "passed":
                    verified_targets.add(target_id)
                elif verdict is not None:
                    verifier_error = f"Independent verification verdict: {verdict}."
                if verifier_error is not None:
                    failed = AgentWorkflowStepResult(
                        step_id=step_id, agent_id=step["agent_id"], status="failed",
                        execution_id=result.execution_id, task_id=result.task_id,
                        output=output, output_sha256=output_sha256,
                        verification_status=verification_status.value if verification_status else None,
                        verification_independent=False, role="verifier", verifies=target_id,
                        depends_on=tuple(step["depends_on"]), error=verifier_error,
                    )
                    self._publish(
                        workflow_id, "agent.workflow_step_failed", step_id,
                        f"Верификатор {step['agent_id']} не подтвердил подзадачу {target_id}.",
                        {
                            "workflow_id": workflow_id, "plan_sha256": plan_sha256,
                            "agent_version": pin["version"], "candidate_id": pin["candidate_id"],
                            "spec_sha256": pin["spec_sha256"],
                            "capability_ids": pin["capability_ids"],
                            **failed.to_dict(),
                        },
                        task_id=result.task_id, on_event=on_event,
                    )
                    step_results.append(failed)
                    return self._finish_failed(
                        workflow_id, plan_sha256, normalized["title"], step_results,
                        outputs, failed, on_event=on_event, cancellation=token,
                    remaining_steps=ordered_steps[position + 1:],
                    )

            execution_provenance = self.store.list_provenance(
                subject_type="agent_execution", subject_id=result.execution_id,
            )
            provenance = ProvenanceRecord(
                subject_type="agent_workflow_step",
                subject_id=_stable_id("step_subject", f"{workflow_id}:{step_id}"),
                origin_type=ProvenanceType.DERIVED_VALUE,
                source=f"agent_execution:{result.execution_id}",
                provenance_id=_stable_id("step_provenance", f"{workflow_id}:{step_id}"),
                method="AgentCoordinator.execute",
                method_version=AGENT_COORDINATOR_VERSION,
                parent_ids=(execution_provenance[-1].provenance_id,) if execution_provenance else (),
                artifact_sha256=output_sha256,
                details={
                    "workflow_id": workflow_id, "step_id": step_id,
                    "agent_id": step["agent_id"], "execution_id": result.execution_id,
                    "plan_sha256": plan_sha256, "output_sha256": output_sha256,
                },
                created_at=_now(),
            )
            completed = AgentWorkflowStepResult(
                step_id=step_id, agent_id=step["agent_id"], status="succeeded",
                execution_id=result.execution_id, task_id=result.task_id,
                output=output, output_sha256=output_sha256,
                verification_status=result.verification_status.value,
                verification_independent=False,
                role=step["role"], verifies=step["verifies"],
                depends_on=tuple(step["depends_on"]),
            )
            self._publish(
                workflow_id, "agent.workflow_step_completed", step_id,
                (
                    f"Верификатор {step['agent_id']} завершил независимую проверку."
                    if step["role"] == "verifier"
                    else f"Подзадача {step_id}: агент {step['agent_id']} завершил работу; независимая проверка: нет."
                ),
                {
                    "workflow_id": workflow_id, "plan_sha256": plan_sha256,
                    "agent_version": pin["version"], "candidate_id": pin["candidate_id"],
                    "spec_sha256": pin["spec_sha256"], "capability_ids": pin["capability_ids"],
                    "role": step["role"], "verifies": step["verifies"],
                    "requires_verification": step["requires_verification"],
                    **completed.to_dict(),
                },
                task_id=result.task_id, provenance=provenance, on_event=on_event,
            )
            outputs[step_id] = output
            metadata[step_id] = {
                "output_sha256": output_sha256,
                "agent_id": step["agent_id"],
                "agent_version": pin["version"],
                "candidate_id": pin["candidate_id"],
                "spec_sha256": pin["spec_sha256"],
                "execution_id": result.execution_id,
                "task_id": result.task_id,
                "capability_ids": pin["capability_ids"],
            }
            if step["role"] == "executor" and step["requires_verification"]:
                self._ensure_verification_hypothesis(
                    workflow_id, step_id, result.task_id, result.execution_id,
                    output_sha256, on_event=on_event,
                )
                self._sync_algorithmic_branches(
                    workflow_id, step_id, result.task_id, verdict="pending", on_event=on_event,
                )
            step_results.append(completed)

        required_verifications = {
            step["step_id"] for step in ordered_steps
            if step["role"] == "executor" and step["requires_verification"]
        }
        missing_verifications = required_verifications - verified_targets
        if missing_verifications:
            missing_id = sorted(missing_verifications)[0]
            failed = AgentWorkflowStepResult(
                step_id=missing_id, agent_id=by_id[missing_id]["agent_id"], status="failed",
                execution_id=None, task_id=None, output=outputs.get(missing_id),
                output_sha256=metadata.get(missing_id, {}).get("output_sha256"),
                verification_status="inconclusive", verification_independent=False,
                error="Required independent verifier did not complete successfully.",
            )
            step_results.append(failed)
            return self._finish_failed(
                workflow_id, plan_sha256, normalized["title"], step_results,
                outputs, failed, on_event=on_event, cancellation=token,
                    remaining_steps=ordered_steps[position + 1:],
            )

        with self.store.transaction():
            if self._should_stop(workflow_id, token):
                return self._finish_cancelled(
                    workflow_id, plan_sha256, normalized["title"], step_results, outputs,
                    reason=token.reason, on_event=on_event,
                )
            terminal_event = self._publish(
                workflow_id, "agent.workflow_completed", "complete",
                f"Координатор: сценарий «{normalized['title']}» завершён.",
                {
                    "workflow_id": workflow_id, "plan_sha256": plan_sha256,
                    "title": normalized["title"], "status": "succeeded",
                    "step_ids": [step["step_id"] for step in ordered_steps],
                    "output_sha256": {item.step_id: item.output_sha256 for item in step_results},
                },
                on_event=on_event,
            )
        return AgentWorkflowResult(
            workflow_id=workflow_id, plan_sha256=plan_sha256,
            status=AgentWorkflowStatus.SUCCEEDED, steps=tuple(step_results),
            outputs=outputs, event_id=terminal_event.event_id,
        )

    def _should_stop(self, workflow_id: str, cancellation: CancellationToken) -> bool:
        if not cancellation.is_cancelled():
            return False
        try:
            if not self.stop_controller.is_stop_requested(workflow_id):
                self.stop_controller.request_stop(
                    workflow_id,
                    requested_by=cancellation.requested_by,
                    reason=cancellation.reason,
                )
            return True
        except Exception:
            # If durable STOP cannot be checked or recorded, never launch another step.
            return True

    def _finish_cancelled(
        self,
        workflow_id: str,
        plan_sha256: str,
        title: str,
        step_results: list[AgentWorkflowStepResult],
        outputs: Mapping[str, Mapping[str, Any]],
        *,
        reason: str,
        on_event: Callable[[StreamEvent], None] | None,
        remaining_steps: Sequence[Mapping[str, Any]] = (),
    ) -> AgentWorkflowResult:
        self._reconcile_workflow_hypotheses(workflow_id, on_event=on_event)
        with self.store.transaction():
            prior = self.store.list_events(correlation_id=workflow_id)
            terminal = next(
                (event for event in reversed(prior) if event.event_type in {
                    "agent.workflow_completed", "agent.workflow_failed", "agent.workflow_cancelled",
                }),
                None,
            )
            if terminal is not None:
                return self._restore_terminal(workflow_id, plan_sha256, prior, terminal)
            if not self.stop_controller.is_stop_requested(workflow_id):
                self.stop_controller.request_stop(
                    workflow_id, requested_by="agent_runtime",
                    reason=reason or "AgentRuntime reported cancellation.",
                )
            known_step_ids = {item.step_id for item in step_results}
            for step in remaining_steps:
                step_id = str(step["step_id"])
                if step_id in known_step_ids:
                    continue
                cancelled_step = AgentWorkflowStepResult(
                    step_id=step_id, agent_id=str(step["agent_id"]), status="cancelled",
                    execution_id=None, task_id=None, output=None, output_sha256=None,
                    verification_status="not_run", role=str(step.get("role", "executor")),
                    verifies=step.get("verifies"),
                    depends_on=tuple(step.get("depends_on", ())), error=reason,
                )
                self._publish(
                    workflow_id, "agent.workflow_step_cancelled", f"step-cancelled:{step_id}",
                    f"Подзадача {step_id} не запускалась из-за STOP.",
                    {"workflow_id": workflow_id, **cancelled_step.to_dict()},
                    on_event=on_event,
                )
                step_results.append(cancelled_step)
                known_step_ids.add(step_id)
            stop_request = self.stop_controller.get_stop_request(workflow_id)
            effective_reason = (
                str(stop_request.payload.get("reason"))
                if stop_request is not None and stop_request.payload.get("reason")
                else reason
            )
            terminal_event = self._publish(
                workflow_id, "agent.workflow_cancelled", "cancelled",
                f"Координатор: сценарий «{title}» отменён на безопасной границе.",
                {
                    "workflow_id": workflow_id, "plan_sha256": plan_sha256,
                    "title": title, "status": "cancelled", "reason": effective_reason,
                    "requested_by": (
                        stop_request.payload.get("requested_by") if stop_request is not None else "local_stop"
                    ),
                    "stop_request_event_id": stop_request.event_id if stop_request is not None else None,
                    "completed_step_ids": [
                        item.step_id for item in step_results if item.status == "succeeded"
                    ],
                    "cancelled_step_ids": [
                        item.step_id for item in step_results if item.status == "cancelled"
                    ],
                    "partial_output_sha256": {
                        key: _digest(value) for key, value in outputs.items()
                    },
                },
                on_event=on_event,
            )
        return AgentWorkflowResult(
            workflow_id=workflow_id, plan_sha256=plan_sha256,
            status=AgentWorkflowStatus.CANCELLED, steps=tuple(step_results),
            outputs=dict(outputs), event_id=terminal_event.event_id,
            error=effective_reason,
        )

    def _finish_failed(
        self,
        workflow_id: str,
        plan_sha256: str,
        title: str,
        step_results: list[AgentWorkflowStepResult],
        outputs: Mapping[str, Mapping[str, Any]],
        failed: AgentWorkflowStepResult,
        *,
        on_event: Callable[[StreamEvent], None] | None,
        cancellation: CancellationToken,
        remaining_steps: Sequence[Mapping[str, Any]] = (),
    ) -> AgentWorkflowResult:
        self._reconcile_workflow_hypotheses(workflow_id, on_event=on_event)
        with self.store.transaction():
            if self._should_stop(workflow_id, cancellation):
                return self._finish_cancelled(
                    workflow_id, plan_sha256, title, step_results, outputs,
                    reason=cancellation.reason, on_event=on_event,
                    remaining_steps=remaining_steps,
                )
            terminal_event = self._publish(
                workflow_id, "agent.workflow_failed", "failed",
                f"Координатор: сценарий «{title}» остановлен на подзадаче {failed.step_id}.",
                {
                    "workflow_id": workflow_id, "plan_sha256": plan_sha256,
                    "title": title, "status": "failed",
                    "failed_step_id": failed.step_id, "error": failed.error,
                    "completed_step_ids": [
                        item.step_id for item in step_results if item.status == "succeeded"
                    ],
                },
                on_event=on_event,
            )
        return AgentWorkflowResult(
            workflow_id=workflow_id, plan_sha256=plan_sha256,
            status=AgentWorkflowStatus.FAILED, steps=tuple(step_results),
            outputs=dict(outputs), event_id=terminal_event.event_id,
            error=failed.error,
        )


__all__ = [
    "AGENT_COORDINATOR_VERSION", "AgentCoordinator", "AgentWorkflowError",
    "AgentWorkflowResult", "AgentWorkflowStatus", "AgentWorkflowStepResult",
]