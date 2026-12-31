"""Bounded in-process event dispatch for typed ORIGIN events.

Publishing only enqueues an immutable EventRecord. Subscribers run only when
an application loop explicitly calls dispatch_pending(), so their execution
cannot block the computation that emitted the event.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from threading import Lock, RLock
from typing import Callable
from uuid import uuid4

from .models import EventRecord


EventHandler = Callable[[EventRecord], None]


class EventBusError(RuntimeError):
    """Base error for EventBus lifecycle and delivery operations."""


class EventBusClosedError(EventBusError):
    """Raised when a closed bus is asked to accept new work."""


class EventQueueFullError(EventBusError):
    """Raised rather than silently dropping an event when the queue is full."""


class EventBusBusyError(EventBusError):
    """Raised when another caller is already draining the queue."""


@dataclass(frozen=True, slots=True)
class EventPublishReceipt:
    event_id: str
    pending_count: int


@dataclass(frozen=True, slots=True)
class EventDispatchFailure:
    event_id: str
    subscription_id: str
    exception_type: str
    message: str


@dataclass(frozen=True, slots=True)
class EventDispatchReport:
    processed_events: int
    delivered_callbacks: int
    failures: tuple[EventDispatchFailure, ...]
    remaining_events: int


@dataclass(frozen=True, slots=True)
class _Subscription:
    subscription_id: str
    handler: EventHandler
    event_type: str | None = None
    component: str | None = None
    task_id: str | None = None
    correlation_id: str | None = None

    def matches(self, event: EventRecord) -> bool:
        return (
            (self.event_type is None or self.event_type == event.event_type)
            and (self.component is None or self.component == event.component)
            and (self.task_id is None or self.task_id == event.task_id)
            and (self.correlation_id is None or self.correlation_id == event.correlation_id)
        )


def _optional_filter(value: str | None, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{field_name} must be a non-empty string or None.")
    return value


def _positive_limit(value: int, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field_name} must be a positive integer.")
    return value


def _history_limit(value: int | None) -> int | None:
    if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
        raise ValueError("limit must be a non-negative integer or None.")
    return value


class EventBus:
    """FIFO in-process event queue with explicit, synchronous dispatch.

    publish() is bounded enqueue-only work. It never invokes subscribers.
    dispatch_pending() invokes matching subscribers in registration order.
    The bus has no worker thread, network listener, broker, or persistence.
    """

    def __init__(self, *, queue_limit: int = 4096, history_limit: int = 2048) -> None:
        self._queue_limit = _positive_limit(queue_limit, "queue_limit")
        self._history_limit = _positive_limit(history_limit, "history_limit")
        self._queue: deque[EventRecord] = deque()
        self._history: deque[EventRecord] = deque(maxlen=self._history_limit)
        self._subscriptions: dict[str, _Subscription] = {}
        self._lock = RLock()
        self._dispatch_lock = Lock()
        self._closed = False

    @property
    def pending_count(self) -> int:
        with self._lock:
            return len(self._queue)

    @property
    def is_closed(self) -> bool:
        with self._lock:
            return self._closed

    def subscribe(
        self,
        handler: EventHandler,
        *,
        event_type: str | None = None,
        component: str | None = None,
        task_id: str | None = None,
        correlation_id: str | None = None,
    ) -> str:
        if not callable(handler):
            raise TypeError("handler must be callable.")
        filters = {
            "event_type": _optional_filter(event_type, "event_type"),
            "component": _optional_filter(component, "component"),
            "task_id": _optional_filter(task_id, "task_id"),
            "correlation_id": _optional_filter(correlation_id, "correlation_id"),
        }
        subscription_id = str(uuid4())
        subscription = _Subscription(subscription_id=subscription_id, handler=handler, **filters)
        with self._lock:
            if self._closed:
                raise EventBusClosedError("Cannot subscribe to a closed EventBus.")
            self._subscriptions[subscription_id] = subscription
        return subscription_id

    def unsubscribe(self, subscription_id: str) -> bool:
        subscription_id = _optional_filter(subscription_id, "subscription_id")
        if subscription_id is None:
            raise ValueError("subscription_id is required.")
        with self._lock:
            return self._subscriptions.pop(subscription_id, None) is not None

    def publish(self, event: EventRecord) -> EventPublishReceipt:
        if not isinstance(event, EventRecord):
            raise TypeError("publish() accepts only EventRecord instances.")
        with self._lock:
            if self._closed:
                raise EventBusClosedError("Cannot publish to a closed EventBus.")
            if len(self._queue) >= self._queue_limit:
                raise EventQueueFullError(
                    f"Event queue is full ({self._queue_limit}); event was not accepted."
                )
            self._queue.append(event)
            self._history.append(event)
            return EventPublishReceipt(event_id=event.event_id, pending_count=len(self._queue))

    def dispatch_pending(self, *, limit: int | None = 1000) -> EventDispatchReport:
        """Deliver queued events in FIFO order; callbacks run outside internal locks."""
        if limit is not None:
            if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
                raise ValueError("limit must be a non-negative integer or None.")
        if not self._dispatch_lock.acquire(blocking=False):
            raise EventBusBusyError("Another dispatch_pending() call is already active.")
        failures: list[EventDispatchFailure] = []
        processed = 0
        delivered = 0
        try:
            while limit is None or processed < limit:
                with self._lock:
                    if not self._queue:
                        break
                    event = self._queue.popleft()
                    subscriptions = tuple(self._subscriptions.values())
                for subscription in subscriptions:
                    if not subscription.matches(event):
                        continue
                    try:
                        subscription.handler(event)
                    except Exception as exc:
                        failures.append(EventDispatchFailure(
                            event_id=event.event_id,
                            subscription_id=subscription.subscription_id,
                            exception_type=type(exc).__name__,
                            message=str(exc)[:500],
                        ))
                    else:
                        delivered += 1
                processed += 1
        finally:
            self._dispatch_lock.release()
        with self._lock:
            remaining = len(self._queue)
        return EventDispatchReport(
            processed_events=processed,
            delivered_callbacks=delivered,
            failures=tuple(failures),
            remaining_events=remaining,
        )

    def history(
        self,
        *,
        limit: int | None = None,
        event_type: str | None = None,
        component: str | None = None,
        task_id: str | None = None,
        correlation_id: str | None = None,
    ) -> tuple[EventRecord, ...]:
        """Return a snapshot of the bounded in-memory history."""
        limit = _history_limit(limit)
        filters = (
            _optional_filter(event_type, "event_type"),
            _optional_filter(component, "component"),
            _optional_filter(task_id, "task_id"),
            _optional_filter(correlation_id, "correlation_id"),
        )
        with self._lock:
            snapshot = tuple(self._history)
        selected = tuple(
            event for event in snapshot
            if (filters[0] is None or filters[0] == event.event_type)
            and (filters[1] is None or filters[1] == event.component)
            and (filters[2] is None or filters[2] == event.task_id)
            and (filters[3] is None or filters[3] == event.correlation_id)
        )
        return selected if limit is None else selected[-limit:] if limit else ()

    def close(self) -> None:
        """Stop accepting work; already queued events remain drainable."""
        with self._lock:
            self._closed = True


__all__ = [
    "EventBus",
    "EventBusBusyError",
    "EventBusClosedError",
    "EventBusError",
    "EventDispatchFailure",
    "EventDispatchReport",
    "EventPublishReceipt",
    "EventQueueFullError",
]
