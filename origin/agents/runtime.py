"""Bounded execution of active declarative agents through ReasoningEngine v0.

Agent Runtime binds validated JSON inputs to a typed plan, delegates computation
to the existing ReasoningEngine, maps declared output fields and checks the
active agent's output contract. It never executes user-provided code.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from threading import RLock
from typing import Any, Callable, Mapping
from uuid import NAMESPACE_URL, uuid5

from ..core.cancellation import CancellationToken
from ..core.events import DurableEventBus
from ..core.models import (
    EventRecord,
    ProvenanceRecord,
    ProvenanceType,
    VerificationRecord,
    VerificationStatus,
)
from ..core.reasoning import ReasoningEngine, ReasoningError, StreamEvent
from ..core.storage import SQLiteStore
from .factory import AgentFactory, AgentFactoryError, _canonical, _text


AGENT_RUNTIME_VERSION = "0.1.0"
MAX_BINDING_FIELDS = 64
MAX_BINDING_PATH_DEPTH = 16


class AgentExecutionError(RuntimeError):
    """Base class for Agent Runtime execution failures."""


class AgentExecutionStatus(str, Enum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class AgentExecutionResult:
    execution_id: str
    agent_id: str
    agent_version: str
    candidate_id: str
    task_id: str | None
    request_id: str
    status: AgentExecutionStatus
    output: Mapping[str, Any] | None
    verification_id: str | None
    verification_status: VerificationStatus
    event_id: str
    event_sequence: int | None
    error: str | None = None
    duplicate: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "execution_id": self.execution_id,
            "agent_id": self.agent_id,
            "agent_version": self.agent_version,
            "candidate_id": self.candidate_id,
            "task_id": self.task_id,
            "request_id": self.request_id,
            "status": self.status.value,
            "output": dict(self.output) if self.output is not None else None,
            "verification_id": self.verification_id,
            "verification_status": self.verification_status.value,
            "event_id": self.event_id,
            "event_sequence": self.event_sequence,
            "error": self.error,
            "duplicate": self.duplicate,
        }


def _plain_json(value: Any, *, depth: int = 0, budget: list[int] | None = None) -> Any:
    if budget is None:
        budget = [0]
    budget[0] += 1
    if budget[0] > 8192 or depth > 32:
        raise AgentExecutionError("Runtime JSON value exceeds structural limits.")
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise AgentExecutionError("Runtime JSON numbers must be finite.")
        return value
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise AgentExecutionError("Runtime JSON object keys must be strings.")
            result[key] = _plain_json(item, depth=depth + 1, budget=budget)
        return result
    if isinstance(value, (list, tuple)):
        return [_plain_json(item, depth=depth + 1, budget=budget) for item in value]
    raise AgentExecutionError(f"Unsupported runtime JSON value: {type(value).__name__}.")


def _canonical_json(value: Any) -> str:
    try:
        return _canonical(_plain_json(value))
    except (AgentFactoryError, TypeError, ValueError) as exc:
        raise AgentExecutionError(str(exc)) from exc


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _stable_id(kind: str, value: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"origin:agent-runtime:{kind}:{value}"))


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _validate_output_bindings(
    bindings: Mapping[str, Any],
    operation_ids: set[str],
    output_contract: Mapping[str, Any],
) -> dict[str, dict[str, Any]]:
    if not isinstance(bindings, Mapping) or len(bindings) > MAX_BINDING_FIELDS:
        raise AgentExecutionError(
            f"output_bindings must be an object with at most {MAX_BINDING_FIELDS} fields."
        )
    properties = output_contract.get("properties", {})
    if not isinstance(properties, Mapping):
        raise AgentExecutionError("Active output contract has no valid properties object.")
    unknown_fields = set(bindings) - set(properties)
    missing_fields = set(output_contract.get("required", [])) - set(bindings)
    if unknown_fields:
        raise AgentExecutionError(
            "Output bindings contain fields outside the active contract: "
            + ", ".join(sorted(str(item) for item in unknown_fields))
        )
    if missing_fields:
        raise AgentExecutionError(
            "Output bindings do not provide required contract fields: "
            + ", ".join(sorted(missing_fields))
        )
    normalized: dict[str, dict[str, Any]] = {}
    for field, raw in bindings.items():
        if (
            not isinstance(field, str) or not isinstance(raw, Mapping)
            or set(raw) != {"$ref", "path"}
        ):
            raise AgentExecutionError(
                f"Output binding {field!r} must have exactly $ref and path."
            )
        reference = raw["$ref"]
        path = raw["path"]
        if not isinstance(reference, str) or reference not in operation_ids:
            raise AgentExecutionError(
                f"Output binding {field!r} references an unknown operation node."
            )
        if not isinstance(path, (list, tuple)) or len(path) > MAX_BINDING_PATH_DEPTH:
            raise AgentExecutionError(
                f"Output binding {field!r}.path must contain at most "
                f"{MAX_BINDING_PATH_DEPTH} elements."
            )
        checked_path: list[str | int] = []
        for component in path:
            if isinstance(component, str):
                checked_path.append(_text(component, f"output_bindings.{field}.path item", 128))
            elif isinstance(component, int) and not isinstance(component, bool) and 0 <= component <= 1_000_000:
                checked_path.append(component)
            else:
                raise AgentExecutionError(
                    f"Output binding {field!r} path elements must be string keys or non-negative integer indexes."
                )
        normalized[field] = {"$ref": reference, "path": checked_path}
    return normalized


def _resolve_output_bindings(
    bindings: Mapping[str, Mapping[str, Any]],
    outputs: Mapping[str, Any],
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for field, binding in bindings.items():
        reference = binding["$ref"]
        if reference not in outputs:
            raise AgentExecutionError(
                f"Output binding {field!r} references an operation without a successful output."
            )
        current: Any = outputs[reference]
        for component in binding["path"]:
            if isinstance(current, Mapping):
                if not isinstance(component, str) or component not in current:
                    raise AgentExecutionError(
                        f"Output binding {field!r} cannot resolve object key {component!r}."
                    )
                current = current[component]
            elif isinstance(current, (list, tuple)):
                if not isinstance(component, int) or component >= len(current):
                    raise AgentExecutionError(
                        f"Output binding {field!r} cannot resolve array index {component!r}."
                    )
                current = current[component]
            else:
                raise AgentExecutionError(
                    f"Output binding {field!r} path traverses a scalar value."
                )
        result[field] = _plain_json(current)
    return result


def _rewrite_node_references(
    value: Any,
    node_ids: Mapping[str, str],
    *,
    depth: int = 0,
    budget: list[int] | None = None,
) -> Any:
    if budget is None:
        budget = [0]
    budget[0] += 1
    if budget[0] > 4096 or depth > 24:
        raise AgentExecutionError("Reasoning reference rewrite exceeds complexity limits.")
    if isinstance(value, Mapping):
        if set(value) == {"$ref", "path"}:
            original = value["$ref"]
            if not isinstance(original, str) or original not in node_ids:
                raise AgentExecutionError(f"Reasoning reference {original!r} is not declared in this plan.")
            return {
                "$ref": node_ids[original],
                "path": _plain_json(value["path"]),
            }
        return {
            key: _rewrite_node_references(child, node_ids, depth=depth + 1, budget=budget)
            for key, child in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [
            _rewrite_node_references(child, node_ids, depth=depth + 1, budget=budget)
            for child in value
        ]
    return value


def _namespace_reasoning_request(
    request: Mapping[str, Any],
    output_bindings: Mapping[str, Mapping[str, Any]],
    execution_id: str,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, str]]:
    """Give each invocation globally unique graph node IDs without changing agent-facing names."""
    operations = request["operations"]
    node_ids: dict[str, str] = {}
    for operation in operations:
        original = operation["node_id"]
        node_ids[original] = "agentnode_" + hashlib.sha256(
            f"{execution_id}:{original}".encode("utf-8")
        ).hexdigest()[:32]
    rewritten_operations: list[dict[str, Any]] = []
    for operation in operations:
        rewritten = dict(operation)
        rewritten["node_id"] = node_ids[operation["node_id"]]
        rewritten["depends_on"] = [
            node_ids[dependency] for dependency in operation.get("depends_on", [])
        ]
        rewritten["arguments"] = _rewrite_node_references(
            operation["arguments"], node_ids,
        )
        rewritten_operations.append(rewritten)
    rewritten_bindings = {
        field: {"$ref": node_ids[binding["$ref"]], "path": list(binding["path"])}
        for field, binding in output_bindings.items()
    }
    request_id = "agent-" + hashlib.sha256(execution_id.encode("utf-8")).hexdigest()[:40]
    namespaced_request = {
        "request_id": request_id,
        "title": request["title"],
        "operations": rewritten_operations,
    }
    return namespaced_request, rewritten_bindings, node_ids


class AgentRuntime:
    """Execute active Agent Specs through the existing verified ReasoningEngine."""

    def __init__(
        self,
        root: str | Path,
        store: SQLiteStore,
        *,
        factory: AgentFactory | None = None,
        engine: ReasoningEngine | None = None,
    ) -> None:
        if not isinstance(store, SQLiteStore):
            raise TypeError("store must be a SQLiteStore.")
        self.store = store
        self.factory = factory or AgentFactory(root, store)
        if self.factory.store is not store:
            raise TypeError("factory must use the same SQLiteStore.")
        self.engine = engine or ReasoningEngine(store)
        if self.engine.store is not store:
            raise TypeError("engine must use the same SQLiteStore.")
        self.events = DurableEventBus(store)
        self._execution_lock = RLock()

    def _existing_result(self, execution_id: str) -> AgentExecutionResult | None:
        events = self.store.list_events(correlation_id=execution_id)
        for event in reversed(events):
            if event.event_type not in {
                "agent.execution_completed", "agent.execution_failed",
                "agent.execution_cancelled", "agent.output_contract_failed",
            }:
                continue
            payload = event.payload
            try:
                status = AgentExecutionStatus(payload["status"])
                verification_status = VerificationStatus(payload["verification_status"])
                output = payload.get("output")
                if output is not None:
                    output = _plain_json(output)
                return AgentExecutionResult(
                    execution_id=execution_id,
                    agent_id=payload["agent_id"],
                    agent_version=payload["agent_version"],
                    candidate_id=payload["candidate_id"],
                    task_id=payload.get("task_id"),
                    request_id=payload["request_id"],
                    status=status,
                    output=output,
                    verification_id=payload.get("verification_id"),
                    verification_status=verification_status,
                    event_id=event.event_id,
                    event_sequence=None,
                    error=payload.get("error"),
                    duplicate=True,
                )
            except (KeyError, TypeError, ValueError, AgentExecutionError) as exc:
                raise AgentExecutionError(
                    f"Durable agent execution event {event.event_id} is malformed."
                ) from exc
        return None

    def _record_outcome(
        self,
        *,
        execution_id: str,
        active: Mapping[str, Any],
        task_id: str | None,
        request_id: str,
        input_sha256: str,
        request_sha256: str,
        node_id_map: Mapping[str, str],
        output: Mapping[str, Any] | None,
        status: AgentExecutionStatus,
        verification_status: VerificationStatus,
        error: str | None,
        duplicate: bool = False,
    ) -> AgentExecutionResult:
        artifact = active["artifact"]
        spec = artifact["spec"]
        candidate_id = artifact["candidate_id"]
        agent_id = spec["agent_id"]
        version = spec["version"]
        now = _now()
        verification_id = _stable_id("verification", execution_id)
        provenance_id = _stable_id("provenance", execution_id)
        contract_failure = bool(
            verification_status is VerificationStatus.FAILED
            and error
            and (
                "Output binding" in error
                or "output." in error
                or "Agent output" in error
            )
        )
        event_type = (
            "agent.execution_completed"
            if status is AgentExecutionStatus.SUCCEEDED
            else "agent.execution_cancelled"
            if status is AgentExecutionStatus.CANCELLED
            else "agent.output_contract_failed"
            if contract_failure
            else "agent.execution_failed"
        )
        event_id = _stable_id("event", execution_id)
        operation_provenance = (
            tuple(
                identifier
                for operation in self.store.list_operations(task_id=task_id)
                for identifier in operation.provenance_ids
            )
            if task_id is not None else ()
        )
        candidate_provenance = self.store.list_provenance(
            subject_type="agent_candidate", subject_id=candidate_id,
        )
        parent_ids: list[str] = []
        if candidate_provenance:
            parent_ids.append(candidate_provenance[-1].provenance_id)
        parent_ids.extend(operation_provenance)
        parent_ids = list(dict.fromkeys(parent_ids))
        output_data = dict(output) if output is not None else None
        output_sha256 = _digest(output_data) if output_data is not None else None
        evidence = (
            ("active_agent_spec_hash_verified", "reasoning_engine_verification_gate_passed",
             "output_binding_map_resolved", "output_contract_passed")
            if verification_status is VerificationStatus.PASSED
            else ("active_agent_spec_hash_verified", "reasoning_engine_failed_before_output")
            if verification_status is VerificationStatus.NOT_RUN
            else ("active_agent_spec_hash_verified", "post_execution_acceptance_failed",
                  "output_contract_or_binding_failed")
            if contract_failure
            else ("active_agent_spec_hash_verified", "active_agent_version_changed_before_acceptance")
        )
        if verification_status is VerificationStatus.PASSED:
            verifier = "agent_output_contract_validator"
            method = "bounded_declarative_json_contract_v1"
        elif verification_status is VerificationStatus.NOT_RUN:
            verifier = "agent_output_contract_validator"
            method = "not_run_reasoning_engine_failed"
        elif contract_failure:
            verifier = "agent_output_contract_validator"
            method = "output_binding_and_contract_validation_v1"
        else:
            verifier = "agent_runtime_guard"
            method = "active_agent_version_consistency_v1"
        verification = VerificationRecord(
            subject_type="agent_execution",
            subject_id=execution_id,
            verifier=verifier,
            method=method,
            verification_id=verification_id,
            status=verification_status,
            task_id=task_id,
            independent=False,
            evidence=evidence,
            details={
                "agent_id": agent_id, "agent_version": version,
                "candidate_id": candidate_id, "spec_sha256": artifact["spec_sha256"],
                "input_sha256": input_sha256, "request_sha256": request_sha256,
                "output_sha256": output_sha256,
                "error": error,
            },
            checked_at=now,
        )
        provenance = ProvenanceRecord(
            subject_type="agent_execution",
            subject_id=execution_id,
            origin_type=ProvenanceType.DERIVED_VALUE,
            source=f"active_agent:{agent_id}@{version}",
            provenance_id=provenance_id,
            method="AgentRuntime.execute",
            method_version=AGENT_RUNTIME_VERSION,
            parent_ids=tuple(parent_ids),
            artifact_sha256=output_sha256 or request_sha256,
            details={
                "agent_id": agent_id, "version": version,
                "candidate_id": candidate_id, "task_id": task_id,
                "request_id": request_id, "input_sha256": input_sha256,
                "request_sha256": request_sha256,
                "output_sha256": output_sha256, "status": status.value,
                "verification_status": verification.status.value,
            },
            created_at=now,
        )
        message = (
            f"Агент {agent_id} v{version}: результат проверен по выходному контракту."
            if status is AgentExecutionStatus.SUCCEEDED
            else f"Агент {agent_id} v{version}: выполнение не завершено успешно. {error or ''}".strip()
        )
        event = EventRecord(
            component="agent_runtime", event_type=event_type,
            event_id=event_id, occurred_at=now, task_id=task_id,
            correlation_id=execution_id, message=message,
            payload={
                "execution_id": execution_id, "agent_id": agent_id,
                "agent_version": version, "candidate_id": candidate_id,
                "spec_sha256": artifact["spec_sha256"], "task_id": task_id,
                "request_id": request_id, "input_sha256": input_sha256,
                "request_sha256": request_sha256,
                "node_id_map": dict(node_id_map),
                "status": status.value,
                "verification_id": verification_id,
                "verification_status": verification_status.value,
                "output_sha256": output_sha256,
                "output": output_data,
                "error": error[:1000] if error else None,
                "reasoning_duplicate": duplicate,
            },
            provenance_ids=(provenance_id,),
        )
        with self.store.transaction():
            self.store.save_verification(verification)
            self.store.save_provenance(provenance)
            receipt = self.events.publish(event)
        return AgentExecutionResult(
            execution_id=execution_id, agent_id=agent_id, agent_version=version,
            candidate_id=candidate_id, task_id=task_id, request_id=request_id,
            status=status, output=output_data, verification_id=verification_id,
            verification_status=verification_status, event_id=event_id,
            event_sequence=receipt.sequence, error=error, duplicate=duplicate,
        )

    def execute(
        self,
        agent_id: str,
        inputs: Mapping[str, Any],
        operations: list[Mapping[str, Any]],
        output_bindings: Mapping[str, Any],
        *,
        title: str | None = None,
        on_event: Callable[[StreamEvent], None] | None = None,
        cancellation: CancellationToken | None = None,
    ) -> AgentExecutionResult:
        """Serialize invocations through this runtime instance."""
        with self._execution_lock:
            return self._execute(
                agent_id, inputs, operations, output_bindings,
                title=title, on_event=on_event, cancellation=cancellation,
            )

    def _execute(
        self,
        agent_id: str,
        inputs: Mapping[str, Any],
        operations: list[Mapping[str, Any]],
        output_bindings: Mapping[str, Any],
        *,
        title: str | None = None,
        on_event: Callable[[StreamEvent], None] | None = None,
        cancellation: CancellationToken | None = None,
    ) -> AgentExecutionResult:
        """Run one active agent plan; all computation remains in ReasoningEngine."""
        active = self.factory.get_active_agent(agent_id)
        if active is None:
            raise AgentFactoryError(f"Agent {agent_id!r} has no active version.")
        request = self.factory.prepare_execution_request(
            agent_id, inputs, operations, title=title,
        )
        active_after_prepare = self.factory.get_active_agent(agent_id)
        if (
            active_after_prepare is None
            or active_after_prepare["pointer"]["candidate_id"] != active["pointer"]["candidate_id"]
            or active_after_prepare["artifact"]["spec_sha256"] != active["artifact"]["spec_sha256"]
        ):
            raise AgentExecutionError("Active agent version changed while the request was being prepared.")
        active = active_after_prepare
        spec = active["artifact"]["spec"]
        budgets = spec.get("budgets")
        max_operations = budgets.get("max_operations") if isinstance(budgets, Mapping) else None
        prepared_operations = request.get("operations") if isinstance(request, Mapping) else None
        if (
            not isinstance(max_operations, int)
            or isinstance(max_operations, bool)
            or max_operations < 1
        ):
            raise AgentExecutionError("Active agent max_operations budget is invalid.")
        if (
            not isinstance(prepared_operations, list)
            or not prepared_operations
            or len(prepared_operations) > max_operations
        ):
            count = len(prepared_operations) if isinstance(prepared_operations, list) else "invalid"
            raise AgentExecutionError(
                f"Agent operation count {count} exceeds runtime max_operations budget {max_operations}."
            )
        bindings = _validate_output_bindings(
            output_bindings,
            {item["node_id"] for item in request["operations"]},
            spec["output_contract"],
        )
        plain_inputs = _plain_json(inputs)
        input_sha256 = _digest(plain_inputs)
        canonical_invocation = {
            "inputs": plain_inputs,
            "operations": request["operations"],
            "output_bindings": bindings,
            "title": request["title"],
        }
        request_sha256 = _digest(canonical_invocation)
        execution_id = "agentexec_" + hashlib.sha256(
            (active["artifact"]["spec_sha256"] + request_sha256).encode("utf-8")
        ).hexdigest()[:32]
        namespaced_request, namespaced_bindings, node_id_map = _namespace_reasoning_request(
            request, bindings, execution_id,
        )
        existing = self._existing_result(execution_id)
        if existing is not None:
            return existing

        # Durable lifecycle boundary: the stream begins only after the start
        # event has been committed to the shared event journal.
        prior_events = self.store.list_events(correlation_id=execution_id)
        started_event = next(
            (item for item in prior_events if item.event_type == "agent.execution_started"),
            None,
        )
        if started_event is None:
            started_event = EventRecord(
                component="agent_runtime",
                event_type="agent.execution_started",
                event_id=_stable_id("event_started", execution_id),
                occurred_at=_now(),
                correlation_id=execution_id,
                message=f"Агент {spec['agent_id']} v{spec['version']}: выполнение начато.",
                payload={
                    "execution_id": execution_id,
                    "agent_id": spec["agent_id"],
                    "agent_version": spec["version"],
                    "candidate_id": active["pointer"]["candidate_id"],
                    "spec_sha256": active["artifact"]["spec_sha256"],
                    "input_sha256": input_sha256,
                    "request_sha256": request_sha256,
                    "operation_count": len(request["operations"]),
                    "status": "running",
                },
            )
            with self.store.transaction():
                started_receipt = self.events.publish(started_event)
            if on_event is not None:
                try:
                    on_event(StreamEvent(started_receipt.sequence, started_event))
                except Exception:
                    pass

        def finish(**kwargs: Any) -> AgentExecutionResult:
            result = self._record_outcome(**kwargs)
            if on_event is not None:
                persisted = self.store.get_event(result.event_id)
                if persisted is not None and result.event_sequence is not None:
                    try:
                        on_event(StreamEvent(result.event_sequence, persisted))
                    except Exception:
                        pass
            return result

        streamed: list[StreamEvent] = []

        def capture(item: StreamEvent) -> None:
            streamed.append(item)
            if on_event is not None:
                try:
                    on_event(item)
                except Exception:
                    pass

        try:
            if cancellation is None:
                execution = self.engine.execute(namespaced_request, on_event=capture)
            else:
                execution = self.engine.execute(
                    namespaced_request, on_event=capture, cancellation=cancellation,
                )
        except ReasoningError as exc:
            task_id = next((item.event.task_id for item in reversed(streamed) if item.event.task_id), None)
            return finish(
                execution_id=execution_id, active=active, task_id=task_id,
                request_id=namespaced_request["request_id"], input_sha256=input_sha256,
                request_sha256=request_sha256, node_id_map=node_id_map,
                output=None, status=AgentExecutionStatus.FAILED,
                verification_status=VerificationStatus.NOT_RUN,
                error=f"{type(exc).__name__}: {str(exc)[:1000]}",
            )

        if execution.status.value == "cancelled":
            return finish(
                execution_id=execution_id, active=active, task_id=execution.task_id,
                request_id=namespaced_request["request_id"], input_sha256=input_sha256,
                request_sha256=request_sha256, node_id_map=node_id_map,
                output=None, status=AgentExecutionStatus.CANCELLED,
                verification_status=VerificationStatus.NOT_RUN,
                error=cancellation.reason if cancellation is not None else "STOP requested.",
            )

        active_after_execution = self.factory.get_active_agent(agent_id)
        if (
            active_after_execution is None
            or active_after_execution["pointer"]["candidate_id"] != active["pointer"]["candidate_id"]
            or active_after_execution["artifact"]["spec_sha256"] != active["artifact"]["spec_sha256"]
        ):
            return finish(
                execution_id=execution_id, active=active, task_id=execution.task_id,
                request_id=namespaced_request["request_id"], input_sha256=input_sha256,
                request_sha256=request_sha256, node_id_map=node_id_map,
                output=None, status=AgentExecutionStatus.FAILED,
                verification_status=VerificationStatus.FAILED,
                error="Active agent version changed during execution.",
            )

        try:
            output = _resolve_output_bindings(namespaced_bindings, execution.outputs)
            checked_output = self.factory.validate_agent_output(agent_id, output)
        except (AgentFactoryError, AgentExecutionError) as exc:
            return finish(
                execution_id=execution_id, active=active, task_id=execution.task_id,
                request_id=namespaced_request["request_id"], input_sha256=input_sha256,
                request_sha256=request_sha256, node_id_map=node_id_map,
                output=None, status=AgentExecutionStatus.FAILED,
                verification_status=VerificationStatus.FAILED,
                error=f"{type(exc).__name__}: {str(exc)[:1000]}",
            )
        return finish(
            execution_id=execution_id, active=active, task_id=execution.task_id,
            request_id=namespaced_request["request_id"], input_sha256=input_sha256,
                request_sha256=request_sha256, node_id_map=node_id_map,
            output=checked_output, status=AgentExecutionStatus.SUCCEEDED,
            verification_status=VerificationStatus.PASSED, error=None,
            duplicate=execution.duplicate,
        )


__all__ = [
    "AGENT_RUNTIME_VERSION", "AgentExecutionError", "AgentExecutionResult",
    "AgentExecutionStatus", "AgentRuntime",
]
