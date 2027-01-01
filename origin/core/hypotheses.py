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
        provenance_parents = self._validated_parent_ids(parent_provenance_ids)
        if parent_hypothesis_id is not None:
            parent_hypothesis_id = _identifier(parent_hypothesis_id, "parent_hypothesis_id")
            if not any(item.hypothesis_id == parent_hypothesis_id for item in self.list_hypotheses(task_id)):
                raise HypothesisError("parent hypothesis must exist in the same task.")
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
            encoded = json.dumps(
                dict(evidence), ensure_ascii=False, sort_keys=True,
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
            "evidence": dict(evidence),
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
        state: dict[str, dict[str, Any]] = {}
        for event in self.store.list_events(task_id=task_id):
            payload = dict(event.payload)
            identifier = payload.get("hypothesis_id")
            if not isinstance(identifier, str):
                continue
            if event.event_type == "reasoning.hypothesis_created":
                state[identifier] = {
                    "hypothesis_id": identifier, "task_id": task_id,
                    "statement": payload["statement"], "rationale": payload["rationale"],
                    "parent_hypothesis_id": payload.get("parent_hypothesis_id"),
                    "status": payload["status"], "created_at": event.occurred_at,
                    "updated_at": event.occurred_at, "provenance_ids": list(event.provenance_ids),
                }
            elif event.event_type == "reasoning.hypothesis_status_changed" and identifier in state:
                state[identifier]["status"] = payload["status"]
                state[identifier]["updated_at"] = event.occurred_at
                state[identifier]["provenance_ids"].extend(event.provenance_ids)
        return tuple(HypothesisRecord(**{**item, "provenance_ids": tuple(item["provenance_ids"])})
                     for item in state.values())

    def list_branches(self, task_id: str) -> tuple[BranchRecord, ...]:
        task_id = _identifier(task_id, "task_id")
        state: dict[str, dict[str, Any]] = {}
        for event in self.store.list_events(task_id=task_id):
            payload = dict(event.payload)
            identifier = payload.get("branch_id")
            if not isinstance(identifier, str):
                continue
            if event.event_type == "reasoning.branch_created":
                state[identifier] = {
                    "branch_id": identifier, "task_id": task_id,
                    "hypothesis_id": payload["hypothesis_id"], "title": payload["title"],
                    "condition": payload["condition"], "status": payload["status"],
                    "parent_branch_id": payload.get("parent_branch_id"), "reason": None,
                    "created_at": event.occurred_at, "updated_at": event.occurred_at,
                    "provenance_ids": list(event.provenance_ids), "evidence_ids": [],
                }
            elif event.event_type == "reasoning.branch_status_changed" and identifier in state:
                state[identifier]["status"] = payload["status"]
                state[identifier]["reason"] = payload.get("reason")
                state[identifier]["updated_at"] = event.occurred_at
                state[identifier]["provenance_ids"].extend(event.provenance_ids)
            elif event.event_type == "reasoning.branch_evidence_recorded" and identifier in state:
                evidence_id = payload.get("evidence_id")
                if isinstance(evidence_id, str) and evidence_id not in state[identifier]["evidence_ids"]:
                    state[identifier]["evidence_ids"].append(evidence_id)
                state[identifier]["provenance_ids"].extend(event.provenance_ids)
        return tuple(BranchRecord(**{**item, "provenance_ids": tuple(item["provenance_ids"]),
                                     "evidence_ids": tuple(item["evidence_ids"])})
                     for item in state.values())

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
