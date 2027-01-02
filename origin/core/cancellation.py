"""Independent host-level cancellation tokens and durable workflow STOP requests."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from threading import Event, RLock
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from .events import DurableEventBus
from .models import EventRecord, ProvenanceRecord, ProvenanceType
from .storage import SQLiteStore


_IDENTIFIER = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_TERMINAL_EVENTS = {
    "agent.workflow_completed",
    "agent.workflow_failed",
    "agent.workflow_cancelled",
}


class CancellationRequested(RuntimeError):
    """Raised at a safe execution boundary after STOP has been requested."""

    def __init__(self, reason: str, requested_by: str = "local_stop") -> None:
        self.reason = reason
        self.requested_by = requested_by
        super().__init__(reason)


class CancellationToken:
    """Thread-safe in-process STOP flag with optional independent state checkers."""

    def __init__(self) -> None:
        self._event = Event()
        self._lock = RLock()
        self._requested_by: str | None = None
        self._reason: str | None = None
        self._checkers: list[Callable[[], bool]] = []

    @property
    def requested_by(self) -> str:
        with self._lock:
            return self._requested_by or "local_stop"

    @property
    def reason(self) -> str:
        with self._lock:
            return self._reason or "STOP requested."

    def request_stop(self, *, requested_by: str = "local_stop", reason: str = "STOP requested.") -> bool:
        actor = _validate_text(requested_by, "requested_by", 128)
        detail = _validate_text(reason, "reason", 500)
        with self._lock:
            if self._event.is_set():
                return False
            self._requested_by = actor
            self._reason = detail
            self._event.set()
            return True

    def add_checker(self, checker: Callable[[], bool]) -> None:
        if not callable(checker):
            raise TypeError("checker must be callable.")
        with self._lock:
            self._checkers.append(checker)

    def is_cancelled(self) -> bool:
        if self._event.is_set():
            return True
        with self._lock:
            checkers = tuple(self._checkers)
        for checker in checkers:
            try:
                if checker():
                    self.request_stop(
                        requested_by="external_stop",
                        reason="An external durable STOP request was detected.",
                    )
                    return True
            except Exception:
                self.request_stop(
                    requested_by="stop_state_check",
                    reason="STOP state could not be checked; execution is blocked fail-closed.",
                )
                return True
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self.is_cancelled():
            raise CancellationRequested(self.reason, self.requested_by)


@dataclass(frozen=True, slots=True)
class StopRequestResult:
    workflow_id: str
    accepted: bool
    duplicate: bool
    event_id: str | None
    terminal_event_type: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "workflow_id": self.workflow_id,
            "accepted": self.accepted,
            "duplicate": self.duplicate,
            "event_id": self.event_id,
            "terminal_event_type": self.terminal_event_type,
        }


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _validate_text(value: Any, field: str, maximum: int) -> str:
    if (
        not isinstance(value, str) or not value.strip()
        or value != value.strip() or len(value) > maximum
        or any(ord(character) < 32 or ord(character) == 127 for character in value)
    ):
        raise ValueError(f"{field} must be a non-empty trimmed string (max {maximum}).")
    return value


def _validate_workflow_id(value: Any) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError("workflow_id must be a 1–64 character identifier.")
    return value


def _stop_event_id(workflow_id: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"origin:stop-controller:workflow-stop:{workflow_id}"))


def _find_terminal_workflow_event(events: Iterable[EventRecord]) -> EventRecord | None:
    terminal_events = tuple(event for event in events if event.event_type in _TERMINAL_EVENTS)
    if len(terminal_events) > 1:
        raise ValueError(
            "Multiple terminal workflow events exist; workflow history is inconsistent."
        )
    return terminal_events[0] if terminal_events else None


class StopController:
    """Durable STOP plane. It never calls reasoning, agent code or stream callbacks."""

    def __init__(self, store: SQLiteStore) -> None:
        if not isinstance(store, SQLiteStore):
            raise TypeError("store must be SQLiteStore.")
        self.store = store
        self.events = DurableEventBus(store)

    def request_stop(
        self,
        workflow_id: str,
        *,
        requested_by: str,
        reason: str,
    ) -> StopRequestResult:
        workflow_id = _validate_workflow_id(workflow_id)
        actor = _validate_text(requested_by, "requested_by", 128)
        detail = _validate_text(reason, "reason", 500)
        with self.store.transaction():
            prior = self.store.list_events(correlation_id=workflow_id)
            terminal = _find_terminal_workflow_event(prior)
            existing = next(
                (event for event in prior if event.event_type == "agent.workflow_stop_requested"),
                None,
            )
            if existing is not None:
                return StopRequestResult(workflow_id, True, True, existing.event_id)
            if terminal is not None:
                return StopRequestResult(
                    workflow_id, False, False, None, terminal.event_type,
                )
            provenance_id = str(uuid5(
                NAMESPACE_URL, f"origin:stop-controller:provenance:{workflow_id}",
            ))
            provenance = ProvenanceRecord(
                subject_type="workflow_stop_request",
                subject_id=workflow_id,
                origin_type=ProvenanceType.USER_INPUT,
                source=f"stop_request:{actor}",
                provenance_id=provenance_id,
                method="StopController.request_stop",
                method_version="0.1.0",
                details={"requested_by": actor, "reason": detail},
                created_at=_now(),
            )
            self.store.save_provenance(provenance)
            event = EventRecord(
                component="stop_controller",
                event_type="agent.workflow_stop_requested",
                event_id=_stop_event_id(workflow_id),
                occurred_at=_now(),
                correlation_id=workflow_id,
                message=f"Внешний STOP запрошен: {actor}.",
                payload={
                    "workflow_id": workflow_id,
                    "requested_by": actor,
                    "reason": detail,
                    "status": "stop_requested",
                },
                provenance_ids=(provenance_id,),
            )
            self.events.publish(event)
            return StopRequestResult(workflow_id, True, False, event.event_id)

    def get_terminal_event(self, workflow_id: str) -> EventRecord | None:
        """Return the sole durable workflow terminal event or reject inconsistent history."""
        workflow_id = _validate_workflow_id(workflow_id)
        return _find_terminal_workflow_event(
            self.store.list_events(correlation_id=workflow_id),
        )

    def is_stop_requested(self, workflow_id: str) -> bool:
        workflow_id = _validate_workflow_id(workflow_id)
        return any(
            event.event_type == "agent.workflow_stop_requested"
            for event in self.store.list_events(correlation_id=workflow_id)
        )

    def get_stop_request(self, workflow_id: str) -> EventRecord | None:
        workflow_id = _validate_workflow_id(workflow_id)
        return next(
            (
                event for event in self.store.list_events(correlation_id=workflow_id)
                if event.event_type == "agent.workflow_stop_requested"
            ),
            None,
        )


__all__ = [
    "CancellationRequested",
    "CancellationToken",
    "StopController",
    "StopRequestResult",
]
