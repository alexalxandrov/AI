"""Durable, explicit hypotheses and reasoning branches.

Records are represented by append-only events and provenance, not hidden model
thoughts. Every state change is validated and persisted before it is streamed.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Mapping
from uuid import uuid4

from .models import EventRecord, ProvenanceRecord, ProvenanceType
from .reasoning import StreamEvent
from .task_runtime import TaskRuntime


class HypothesisError(ValueError):
    """Invalid hypothesis/branch data or lifecycle transition."""


_HYPOTHESIS_TRANSITIONS = {
    "proposed": frozenset({"testing", "rejected", "inconclusive"}),
    "testing": frozenset({"supported", "rejected", "inconclusive"}),
    "inconclusive": frozenset({"testing", "rejected", "superseded"}),
    "supported": frozenset({"superseded"}),
    "rejected": frozenset({"superseded"}),
    "superseded": frozenset(),
}
_BRANCH_TRANSITIONS = {
    "open": frozenset({"running", "blocked", "pruned", "cancelled"}),
    "running": frozenset({"supported", "rejected", "inconclusive", "blocked", "pruned", "cancelled"}),
    "blocked": frozenset({"open", "pruned", "cancelled"}),
    "inconclusive": frozenset({"running", "pruned", "superseded", "cancelled"}),
    "supported": frozenset({"superseded"}),
    "rejected": frozenset({"superseded"}),
    "pruned": frozenset(),
    "cancelled": frozenset(),
    "superseded": frozenset(),
}


def _required_text(value: Any, name: str, maximum: int = 2048) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip() or len(value) > maximum:
        raise HypothesisError(f"{name} must be a non-empty trimmed string of at most {maximum} characters.")
    return value


def _identifier(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip() or len(value) > 128 or any(c.isspace() for c in value):
        raise HypothesisError(f"{name} must be a non-empty identifier of at most 128 characters.")
    return value


def _plain_json_value(value: Any) -> Any:
    """Convert immutable event payload containers into canonical JSON containers."""
    if isinstance(value, Mapping):
        return {key: _plain_json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_plain_json_value(item) for item in value]
    return value

def _require_provenance_lineage(
    store: Any,
    provenance: ProvenanceRecord,
    required_parent_ids: tuple[str, ...],
    context: str,
) -> None:
    """Reject missing parents and provenance records that omit required causal links."""
    parent_ids = tuple(provenance.parent_ids)
    if len(parent_ids) != len(set(parent_ids)):
        raise HypothesisError(f"{context} provenance contains duplicate parents.")
    for parent_id in parent_ids:
        if store.get_provenance(parent_id) is None:
            raise HypothesisError(f"{context} provenance references a missing parent.")
    if not set(required_parent_ids).issubset(parent_ids):
        raise HypothesisError(f"{context} provenance lineage omits prior evidence.")


@dataclass(frozen=True, slots=True)
class HypothesisRecord:
    hypothesis_id: str
    task_id: str
    statement: str
    status: str
    rationale: str
    parent_hypothesis_id: str | None
    created_at: datetime
    updated_at: datetime
    provenance_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class BranchRecord:
    branch_id: str
    task_id: str
    hypothesis_id: str
    title: str
    condition: str
    status: str
    parent_branch_id: str | None
    reason: str | None
    created_at: datetime
    updated_at: datetime
    provenance_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...] = ()


class HypothesisManager:
    """Manage explicit hypotheses and branches over the existing durable event bus."""

    def __init__(
        self,
        runtime: TaskRuntime,
        *,
        on_event: Callable[[StreamEvent], None] | None = None,
    ) -> None:
        if not isinstance(runtime, TaskRuntime):
            raise TypeError("runtime must be a TaskRuntime instance.")
        if on_event is not None and not callable(on_event):
            raise TypeError("on_event must be callable or None.")
        self.runtime = runtime
        self.store = runtime.store
        self.on_event = on_event

    def propose(
        self,
        task_id: str,
        statement: str,
        *,
        rationale: str,
        parent_hypothesis_id: str | None = None,
        hypothesis_id: str | None = None,
        parent_provenance_ids: tuple[str, ...] = (),
    ) -> HypothesisRecord:
        task_id = _identifier(task_id, "task_id")
        statement = _required_text(statement, "statement")
        rationale = _required_text(rationale, "rationale")
        task = self._task(task_id)
        parent_hypothesis = None
        if parent_hypothesis_id is not None:
            parent_hypothesis_id = _identifier(parent_hypothesis_id, "parent_hypothesis_id")
            parent_hypothesis = next(
                (item for item in self.list_hypotheses(task_id)
                 if item.hypothesis_id == parent_hypothesis_id),
                None,
            )
            if parent_hypothesis is None:
                raise HypothesisError("parent hypothesis must exist in the same task.")
        provenance_parents = tuple(dict.fromkeys((
            *(parent_hypothesis.provenance_ids if parent_hypothesis is not None else ()),
            *self._validated_parent_ids(parent_provenance_ids),
        )))
        identifier = _identifier(hypothesis_id, "hypothesis_id") if hypothesis_id else "hyp_" + uuid4().hex
        if any(item.hypothesis_id == identifier for item in self.list_hypotheses(task_id)):
            raise HypothesisError("hypothesis_id already exists in this task.")
        self._publish(
            task_id, task.correlation_id, "reasoning.hypothesis_created",
            f"Создана гипотеза: {statement}",
            {
                "hypothesis_id": identifier, "statement": statement, "rationale": rationale,
                "status": "proposed", "parent_hypothesis_id": parent_hypothesis_id,
            },
            subject_type="hypothesis", subject_id=identifier, method="hypothesis.propose",
            parent_ids=provenance_parents,
        )
        return next(item for item in self.list_hypotheses(task_id) if item.hypothesis_id == identifier)

    def transition_hypothesis(
        self, task_id: str, hypothesis_id: str, status: str, *, reason: str,
        parent_provenance_ids: tuple[str, ...] = (),
    ) -> HypothesisRecord:
        task_id = _identifier(task_id, "task_id")
        hypothesis_id = _identifier(hypothesis_id, "hypothesis_id")
        status = _required_text(status, "status", 32)
        reason = _required_text(reason, "reason")
        current = next((item for item in self.list_hypotheses(task_id) if item.hypothesis_id == hypothesis_id), None)
        if current is None:
            raise HypothesisError("hypothesis does not exist in this task.")
        if status not in _HYPOTHESIS_TRANSITIONS.get(current.status, frozenset()):
            raise HypothesisError(f"invalid hypothesis transition: {current.status} -> {status}.")
        task = self._task(task_id)
        provenance_parents = tuple(dict.fromkeys((
            *current.provenance_ids, *self._validated_parent_ids(parent_provenance_ids),
        )))
        self._publish(
            task_id, task.correlation_id, "reasoning.hypothesis_status_changed",
            f"Гипотеза {hypothesis_id}: {current.status} → {status}",
            {"hypothesis_id": hypothesis_id, "statement": current.statement,
             "previous_status": current.status, "status": status, "reason": reason},
            subject_type="hypothesis", subject_id=hypothesis_id,
            method="hypothesis.transition", parent_ids=provenance_parents,
        )
        return next(item for item in self.list_hypotheses(task_id) if item.hypothesis_id == hypothesis_id)

    def fork_branch(
        self,
        task_id: str,
        hypothesis_id: str,
        *,
        title: str,
        condition: str,
        parent_branch_id: str | None = None,
        branch_id: str | None = None,
        parent_provenance_ids: tuple[str, ...] = (),
    ) -> BranchRecord:
        task_id = _identifier(task_id, "task_id")
        hypothesis_id = _identifier(hypothesis_id, "hypothesis_id")
        title = _required_text(title, "title", 160)
        condition = _required_text(condition, "condition")
        hypotheses = {item.hypothesis_id: item for item in self.list_hypotheses(task_id)}
        hypothesis = hypotheses.get(hypothesis_id)
        if hypothesis is None:
            raise HypothesisError("branch hypothesis must exist in the same task.")
        if hypothesis.status in {"rejected", "superseded"}:
            raise HypothesisError("cannot branch from a rejected or superseded hypothesis.")
        if parent_branch_id is not None:
            parent_branch_id = _identifier(parent_branch_id, "parent_branch_id")
            parent = next((item for item in self.list_branches(task_id) if item.branch_id == parent_branch_id), None)
            if parent is None or parent.hypothesis_id != hypothesis_id:
                raise HypothesisError("parent branch must belong to the same task and hypothesis.")
        identifier = _identifier(branch_id, "branch_id") if branch_id else "br_" + uuid4().hex
        if any(item.branch_id == identifier for item in self.list_branches(task_id)):
            raise HypothesisError("branch_id already exists in this task.")
        task = self._task(task_id)
        parents = tuple(dict.fromkeys((
            *hypothesis.provenance_ids, *self._validated_parent_ids(parent_provenance_ids),
        )))
        if parent_branch_id is not None:
            parent = next(item for item in self.list_branches(task_id) if item.branch_id == parent_branch_id)
            parents = tuple(dict.fromkeys((*parents, *parent.provenance_ids)))
        self._publish(
            task_id, task.correlation_id, "reasoning.branch_created",
            f"Открыта ветвь «{title}»: {condition}",
            {"branch_id": identifier, "hypothesis_id": hypothesis_id, "title": title,
             "condition": condition, "status": "open", "parent_branch_id": parent_branch_id},
            subject_type="reasoning_branch", subject_id=identifier,
            method="hypothesis.fork_branch", parent_ids=parents,
        )
        return next(item for item in self.list_branches(task_id) if item.branch_id == identifier)

    def transition_branch(
        self, task_id: str, branch_id: str, status: str, *, reason: str,
        parent_provenance_ids: tuple[str, ...] = (),
    ) -> BranchRecord:
        task_id = _identifier(task_id, "task_id")
        branch_id = _identifier(branch_id, "branch_id")
        status = _required_text(status, "status", 32)
        reason = _required_text(reason, "reason")
        current = next((item for item in self.list_branches(task_id) if item.branch_id == branch_id), None)
        if current is None:
            raise HypothesisError("branch does not exist in this task.")
        if status not in _BRANCH_TRANSITIONS.get(current.status, frozenset()):
            raise HypothesisError(f"invalid branch transition: {current.status} -> {status}.")
        task = self._task(task_id)
        provenance_parents = tuple(dict.fromkeys((
            *current.provenance_ids, *self._validated_parent_ids(parent_provenance_ids),
        )))
        self._publish(
            task_id, task.correlation_id, "reasoning.branch_status_changed",
            f"Ветвь «{current.title}»: {current.status} → {status}",
            {"branch_id": branch_id, "hypothesis_id": current.hypothesis_id,
             "title": current.title, "condition": current.condition,
             "previous_status": current.status, "status": status, "reason": reason},
            subject_type="reasoning_branch", subject_id=branch_id,
            method="hypothesis.branch_transition", parent_ids=provenance_parents,
        )
        return next(item for item in self.list_branches(task_id) if item.branch_id == branch_id)


    def record_branch_evidence(
        self,
        task_id: str,
        branch_id: str,
        evidence: Mapping[str, Any],
        *,
        parent_provenance_ids: tuple[str, ...] = (),
    ) -> BranchRecord:
        """Append one bounded, replayable evidence record to an existing branch."""
        task_id = _identifier(task_id, "task_id")
        branch_id = _identifier(branch_id, "branch_id")
        if not isinstance(evidence, Mapping) or not evidence:
            raise HypothesisError("branch evidence must be a non-empty JSON object.")
        try:
            evidence = _plain_json_value(dict(evidence))
            encoded = json.dumps(
                evidence, ensure_ascii=False, sort_keys=True,
                separators=(",", ":"), allow_nan=False,
            )
        except (TypeError, ValueError, RecursionError) as exc:
            raise HypothesisError(f"branch evidence must be finite JSON: {exc}") from exc
        if len(encoded.encode("utf-8")) > 8192:
            raise HypothesisError("branch evidence exceeds 8192 bytes.")
        branches = {item.branch_id: item for item in self.list_branches(task_id)}
        current = branches.get(branch_id)
        if current is None:
            raise HypothesisError("branch does not exist in this task.")
        evidence_id = "evidence_" + hashlib.sha256(
            f"{branch_id}:{encoded}".encode("utf-8")
        ).hexdigest()[:32]
        if evidence_id in current.evidence_ids:
            return current
        if current.status not in {"open", "running", "inconclusive"}:
            raise HypothesisError("evidence can only be appended to an open, running or inconclusive branch.")
        task = self._task(task_id)
        parents = tuple(dict.fromkeys((
            *current.provenance_ids, *self._validated_parent_ids(parent_provenance_ids),
        )))
        payload = {
            "branch_id": branch_id,
            "hypothesis_id": current.hypothesis_id,
            "evidence_id": evidence_id,
            "evidence_type": str(evidence.get("kind", "algorithmic_evidence"))[:64],
            "decision": str(evidence.get("decision", "unclassified"))[:32],
            "reason": str(evidence.get("reason", "Причина не указана"))[:512],
            "evidence": evidence,
        }
        self._publish(
            task_id, task.correlation_id, "reasoning.branch_evidence_recorded",
            f"Для ветви «{current.title}» зафиксировано проверяемое evidence.",
            payload,
            subject_type="reasoning_branch_evidence", subject_id=evidence_id,
            method="hypothesis.record_branch_evidence", parent_ids=parents,
        )
        return next(item for item in self.list_branches(task_id) if item.branch_id == branch_id)

    def list_hypotheses(self, task_id: str) -> tuple[HypothesisRecord, ...]:
        task_id = _identifier(task_id, "task_id")
        task = self._task(task_id)
        state: dict[str, dict[str, Any]] = {}
        for event in self.store.list_events(task_id=task_id):
            if event.event_type not in {
                "reasoning.hypothesis_created",
                "reasoning.hypothesis_status_changed",
            }:
                continue
            payload = dict(event.payload)
            identifier = _identifier(payload.get("hypothesis_id"), "hypothesis_id")
            if event.task_id != task_id or payload.get("task_id") != task_id:
                raise HypothesisError("hypothesis event references a different task.")
            if event.component != "reasoning_hypotheses" or len(event.provenance_ids) != 1:
                raise HypothesisError("hypothesis event has malformed component or provenance.")
            provenance = self.store.get_provenance(event.provenance_ids[0])
            expected_method = (
                "hypothesis.propose"
                if event.event_type == "reasoning.hypothesis_created"
                else "hypothesis.transition"
            )
            if (
                provenance is None
                or provenance.subject_type != "hypothesis"
                or provenance.subject_id != identifier
                or provenance.method != expected_method
            ):
                raise HypothesisError("hypothesis event provenance is missing or mismatched.")

            if event.event_type == "reasoning.hypothesis_created":
                if identifier in state:
                    raise HypothesisError("duplicate hypothesis creation event.")
                statement = _required_text(payload.get("statement"), "statement")
                rationale = _required_text(payload.get("rationale"), "rationale")
                if payload.get("status") != "proposed":
                    raise HypothesisError("new hypothesis must start in proposed status.")
                parent_id = payload.get("parent_hypothesis_id")
                required_parents: tuple[str, ...] = ()
                if parent_id is not None:
                    parent_id = _identifier(parent_id, "parent_hypothesis_id")
                    parent = state.get(parent_id)
                    if parent is None:
                        raise HypothesisError("hypothesis creation references a missing or later parent.")
                    required_parents = tuple(parent["provenance_ids"])
                _require_provenance_lineage(
                    self.store, provenance, required_parents, "hypothesis creation",
                )
                state[identifier] = {
                    "hypothesis_id": identifier, "task_id": task_id,
                    "statement": statement, "rationale": rationale,
                    "parent_hypothesis_id": parent_id, "status": "proposed",
                    "created_at": event.occurred_at, "updated_at": event.occurred_at,
                    "provenance_ids": list(event.provenance_ids),
                }
                continue

            current = state.get(identifier)
            if current is None:
                raise HypothesisError("hypothesis transition references a missing hypothesis.")
            previous_status = payload.get("previous_status")
            status = payload.get("status")
            if previous_status != current["status"]:
                raise HypothesisError("hypothesis transition history has a status mismatch.")
            _require_provenance_lineage(
                self.store, provenance, tuple(current["provenance_ids"]), "hypothesis transition",
            )
            if status not in _HYPOTHESIS_TRANSITIONS.get(current["status"], frozenset()):
                raise HypothesisError("hypothesis history contains an invalid status transition.")
            if payload.get("statement") != current["statement"]:
                raise HypothesisError("hypothesis transition changes immutable statement data.")
            _required_text(payload.get("reason"), "reason")
            current["status"] = status
            current["updated_at"] = event.occurred_at
            current["provenance_ids"].extend(event.provenance_ids)

        return tuple(
            HypothesisRecord(**{**item, "provenance_ids": tuple(item["provenance_ids"])})
            for item in state.values()
        )

    def list_branches(self, task_id: str) -> tuple[BranchRecord, ...]:
        task_id = _identifier(task_id, "task_id")
        self.list_hypotheses(task_id)  # Validate the complete hypothesis history first.
        hypothesis_status: dict[str, str] = {}
        hypothesis_provenance: dict[str, list[str]] = {}
        state: dict[str, dict[str, Any]] = {}
        for event in self.store.list_events(task_id=task_id):
            if event.event_type == "reasoning.hypothesis_created":
                identifier = event.payload["hypothesis_id"]
                hypothesis_status[identifier] = "proposed"
                hypothesis_provenance[identifier] = list(event.provenance_ids)
                continue
            if event.event_type == "reasoning.hypothesis_status_changed":
                identifier = event.payload["hypothesis_id"]
                hypothesis_status[identifier] = event.payload["status"]
                hypothesis_provenance.setdefault(identifier, []).extend(event.provenance_ids)
                continue
            if event.event_type not in {
                "reasoning.branch_created",
                "reasoning.branch_status_changed",
                "reasoning.branch_evidence_recorded",
            }:
                continue
            payload = dict(event.payload)
            identifier = _identifier(payload.get("branch_id"), "branch_id")
            if event.task_id != task_id or payload.get("task_id") != task_id:
                raise HypothesisError("branch event references a different task.")
            if event.component != "reasoning_hypotheses" or len(event.provenance_ids) != 1:
                raise HypothesisError("branch event has malformed component or provenance.")
            if event.event_type == "reasoning.branch_created":
                expected_method = "hypothesis.fork_branch"
                expected_subject_type = "reasoning_branch"
            elif event.event_type == "reasoning.branch_status_changed":
                expected_method = "hypothesis.branch_transition"
                expected_subject_type = "reasoning_branch"
            else:
                expected_method = "hypothesis.record_branch_evidence"
                expected_subject_type = "reasoning_branch_evidence"
            subject_id = (
                payload.get("evidence_id")
                if event.event_type == "reasoning.branch_evidence_recorded"
                else identifier
            )
            provenance = self.store.get_provenance(event.provenance_ids[0])
            if (
                provenance is None
                or provenance.subject_type != expected_subject_type
                or provenance.method != expected_method
            ):
                raise HypothesisError("branch event provenance is missing or mismatched.")

            if event.event_type == "reasoning.branch_created":
                if identifier in state:
                    raise HypothesisError("duplicate branch creation event.")
                hypothesis_id = _identifier(payload.get("hypothesis_id"), "hypothesis_id")
                hypothesis_status_at_creation = hypothesis_status.get(hypothesis_id)
                if hypothesis_status_at_creation in {None, "rejected", "superseded"}:
                    raise HypothesisError("branch creation references an unavailable hypothesis.")
                title = _required_text(payload.get("title"), "title", 160)
                condition = _required_text(payload.get("condition"), "condition")
                if payload.get("status") != "open":
                    raise HypothesisError("new branch must start in open status.")
                parent_branch_id = payload.get("parent_branch_id")
                if parent_branch_id is not None:
                    parent_branch_id = _identifier(parent_branch_id, "parent_branch_id")
                    parent = state.get(parent_branch_id)
                    if parent is None or parent["hypothesis_id"] != hypothesis_id:
                        raise HypothesisError("branch creation references a missing or foreign parent branch.")
                required_parents = list(hypothesis_provenance.get(hypothesis_id, ()))
                if parent_branch_id is not None:
                    required_parents.extend(parent["provenance_ids"])
                _require_provenance_lineage(
                    self.store, provenance, tuple(required_parents), "branch creation",
                )
                if provenance.subject_id != identifier:
                    raise HypothesisError("branch creation provenance subject is mismatched.")
                state[identifier] = {
                    "branch_id": identifier, "task_id": task_id,
                    "hypothesis_id": hypothesis_id, "title": title,
                    "condition": condition, "status": "open",
                    "parent_branch_id": parent_branch_id, "reason": None,
                    "created_at": event.occurred_at, "updated_at": event.occurred_at,
                    "provenance_ids": list(event.provenance_ids), "evidence_ids": [],
                }
                continue

            current = state.get(identifier)
            if current is None:
                raise HypothesisError("branch event references a missing branch.")
            if payload.get("hypothesis_id") != current["hypothesis_id"]:
                raise HypothesisError("branch event changes its hypothesis identity.")

            if event.event_type == "reasoning.branch_status_changed":
                previous_status = payload.get("previous_status")
                status = payload.get("status")
                if previous_status != current["status"]:
                    raise HypothesisError("branch transition history has a status mismatch.")
                if status not in _BRANCH_TRANSITIONS.get(current["status"], frozenset()):
                    raise HypothesisError("branch history contains an invalid status transition.")
                if payload.get("title") != current["title"] or payload.get("condition") != current["condition"]:
                    raise HypothesisError("branch transition changes immutable branch data.")
                _required_text(payload.get("reason"), "reason")
                _require_provenance_lineage(
                    self.store, provenance, tuple(current["provenance_ids"]), "branch transition",
                )
                if provenance.subject_id != identifier:
                    raise HypothesisError("branch transition provenance subject is mismatched.")
                current["status"] = status
                current["reason"] = payload["reason"]
            else:
                evidence = payload.get("evidence")
                if not isinstance(evidence, Mapping) or not evidence:
                    raise HypothesisError("branch evidence payload is malformed.")
                try:
                    evidence = _plain_json_value(dict(evidence))
                    encoded = json.dumps(
                        evidence, ensure_ascii=False, sort_keys=True,
                        separators=(",", ":"), allow_nan=False,
                    )
                except (TypeError, ValueError, RecursionError) as exc:
                    raise HypothesisError(f"branch evidence payload is malformed: {exc}") from exc
                if len(encoded.encode("utf-8")) > 8192:
                    raise HypothesisError("branch evidence payload exceeds its byte budget.")
                expected_id = "evidence_" + hashlib.sha256(
                    f"{identifier}:{encoded}".encode("utf-8")
                ).hexdigest()[:32]
                evidence_id = payload.get("evidence_id")
                if evidence_id != expected_id or evidence_id in current["evidence_ids"]:
                    raise HypothesisError("branch evidence identity is invalid or duplicated.")
                if current["status"] not in {"open", "running", "inconclusive"}:
                    raise HypothesisError("branch evidence was appended after a terminal transition.")
                expected_type = str(evidence.get("kind", "algorithmic_evidence"))[:64]
                expected_decision = str(evidence.get("decision", "unclassified"))[:32]
                expected_reason = str(evidence.get("reason", "Причина не указана"))[:512]
                if (
                    payload.get("evidence_type") != expected_type
                    or payload.get("decision") != expected_decision
                    or payload.get("reason") != expected_reason
                ):
                    raise HypothesisError("branch evidence summary does not match its payload.")
                _require_provenance_lineage(
                    self.store, provenance, tuple(current["provenance_ids"]), "branch evidence",
                )
                if provenance.subject_id != evidence_id:
                    raise HypothesisError("branch evidence provenance subject is mismatched.")
                current["evidence_ids"].append(evidence_id)

            current["updated_at"] = event.occurred_at
            current["provenance_ids"].extend(event.provenance_ids)

        return tuple(
            BranchRecord(**{**item, "provenance_ids": tuple(item["provenance_ids"]),
                            "evidence_ids": tuple(item["evidence_ids"])})
            for item in state.values()
        )

    def _validated_parent_ids(self, values: tuple[str, ...]) -> tuple[str, ...]:
        if not isinstance(values, (tuple, list)) or len(values) > 32:
            raise HypothesisError("parent_provenance_ids must contain at most 32 identifiers.")
        identifiers = tuple(_identifier(item, "parent_provenance_id") for item in values)
        if len(set(identifiers)) != len(identifiers):
            raise HypothesisError("parent_provenance_ids must be unique.")
        if any(self.store.get_provenance(item) is None for item in identifiers):
            raise HypothesisError("Every parent provenance ID must reference an existing record.")
        return identifiers

    def _task(self, task_id: str):
        task = self.store.get_task(task_id)
        if task is None:
            raise HypothesisError(f"task {task_id!r} does not exist.")
        return task

    def _publish(
        self, task_id: str, correlation_id: str, event_type: str, message: str,
        payload: Mapping[str, Any], *, subject_type: str, subject_id: str,
        method: str, parent_ids: tuple[str, ...] = (),
    ) -> None:
        provenance = ProvenanceRecord(
            subject_type=subject_type, subject_id=subject_id,
            origin_type=ProvenanceType.DERIVED_VALUE,
            source="ORIGIN explicit hypothesis/branch registry",
            method=method, method_version="0.1.0", parent_ids=parent_ids,
            details={"event_type": event_type, "task_id": task_id},
        )
        event = EventRecord(
            component="reasoning_hypotheses", event_type=event_type,
            task_id=task_id, correlation_id=correlation_id, message=message,
            payload={**dict(payload), "task_id": task_id},
            provenance_ids=(provenance.provenance_id,),
        )
        with self.store.transaction():
            self.store.save_provenance(provenance)
            receipt = self.runtime.events.publish(event)
        if self.on_event is not None:
            try:
                self.on_event(StreamEvent(receipt.sequence, event))
            except Exception:
                # Presentation callbacks must never invalidate durable reasoning state.
                pass


__all__ = ["BranchRecord", "HypothesisError", "HypothesisManager", "HypothesisRecord"]
