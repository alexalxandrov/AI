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
from .storage import SQLiteStore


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


@dataclass(frozen=True, slots=True)
class DurableEventPublishReceipt:
    event_id: str
    sequence: int
    duplicate: bool
    pending_deliveries: int


class DurableEventBus:
    """SQLite-backed event bus with stable consumers and at-least-once delivery."""

    def __init__(self, store: SQLiteStore) -> None:
        if not isinstance(store, SQLiteStore):
            raise TypeError("store must be a SQLiteStore instance.")
        self._store = store
        self._subscriptions: dict[str, _Subscription] = {}
        self._lock = RLock()
        self._dispatch_lock = Lock()
        self._closed = False

    @property
    def is_closed(self) -> bool:
        with self._lock:
            return self._closed

    @property
    def pending_count(self) -> int:
        return self._store.count_pending_event_deliveries()

    def subscribe(
        self,
        handler: EventHandler,
        *,
        consumer_id: str,
        event_type: str | None = None,
        component: str | None = None,
        task_id: str | None = None,
        correlation_id: str | None = None,
        replay_existing: bool = False,
    ) -> str:
        if not callable(handler):
            raise TypeError("handler must be callable.")
        if (
            not isinstance(consumer_id, str) or not consumer_id
            or consumer_id != consumer_id.strip() or len(consumer_id) > 128
            or any(character.isspace() for character in consumer_id)
        ):
            raise ValueError("consumer_id must be a non-empty identifier of at most 128 characters.")
        filters = {
            "event_type": _optional_filter(event_type, "event_type"),
            "component": _optional_filter(component, "component"),
            "task_id": _optional_filter(task_id, "task_id"),
            "correlation_id": _optional_filter(correlation_id, "correlation_id"),
        }
        if not isinstance(replay_existing, bool):
            raise TypeError("replay_existing must be bool.")
        with self._lock:
            if self._closed:
                raise EventBusClosedError("Cannot subscribe to a closed DurableEventBus.")
            if consumer_id in self._subscriptions:
                raise ValueError(f"Consumer {consumer_id!r} is already active in this bus.")
            self._store.register_event_consumer(
                consumer_id,
                event_type=filters["event_type"],
                component=filters["component"],
                task_id=filters["task_id"],
                correlation_id=filters["correlation_id"],
                replay_existing=replay_existing,
            )
            self._subscriptions[consumer_id] = _Subscription(
                subscription_id=consumer_id, handler=handler, **filters
            )
        return consumer_id

    def unsubscribe(self, consumer_id: str) -> bool:
        consumer_id = _optional_filter(consumer_id, "consumer_id")
        if consumer_id is None:
            raise ValueError("consumer_id is required.")
        with self._lock:
            if consumer_id not in self._subscriptions:
                return False
            self._store.deactivate_event_consumer(consumer_id)
            del self._subscriptions[consumer_id]
            return True

    def publish(self, event: EventRecord) -> DurableEventPublishReceipt:
        if not isinstance(event, EventRecord):
            raise TypeError("publish() accepts only EventRecord instances.")
        with self._lock:
            if self._closed:
                raise EventBusClosedError("Cannot publish to a closed DurableEventBus.")
            sequence, duplicate, pending = self._store.publish_event(event)
        return DurableEventPublishReceipt(
            event_id=event.event_id,
            sequence=sequence,
            duplicate=duplicate,
            pending_deliveries=pending,
        )

    def dispatch_pending(self, *, limit: int | None = 1000) -> EventDispatchReport:
        """Dispatch fairly; a failed consumer retries its oldest event next call."""
        if limit is not None and (
            isinstance(limit, bool) or not isinstance(limit, int) or limit < 0
        ):
            raise ValueError("limit must be a non-negative integer or None.")
        if not self._dispatch_lock.acquire(blocking=False):
            raise EventBusBusyError("Another durable dispatch_pending() call is active.")
        failures: list[EventDispatchFailure] = []
        processed = 0
        delivered = 0
        blocked_consumers: set[str] = set()
        try:
            with self._lock:
                subscriptions = tuple(self._subscriptions.values())
            while limit is None or processed < limit:
                progressed = False
                for subscription in subscriptions:
                    consumer_id = subscription.subscription_id
                    if consumer_id in blocked_consumers:
                        continue
                    pending = self._store.pending_event_deliveries(consumer_id, limit=1)
                    if not pending:
                        continue
                    progressed = True
                    delivery = pending[0]
                    try:
                        subscription.handler(delivery.event)
                    except Exception as exc:
                        self._store.fail_event_delivery(
                            consumer_id, delivery.event.event_id,
                            exception_type=type(exc).__name__, message=str(exc),
                        )
                        failures.append(EventDispatchFailure(
                            event_id=delivery.event.event_id,
                            subscription_id=consumer_id,
                            exception_type=type(exc).__name__,
                            message=str(exc)[:500],
                        ))
                        blocked_consumers.add(consumer_id)
                    else:
                        self._store.acknowledge_event_delivery(
                            consumer_id, delivery.event.event_id
                        )
                        delivered += 1
                    processed += 1
                    if limit is not None and processed >= limit:
                        break
                if not progressed:
                    break
        finally:
            self._dispatch_lock.release()
        remaining = self._store.count_pending_event_deliveries()
        return EventDispatchReport(processed, delivered, tuple(failures), remaining)

    def close(self) -> None:
        """Reject new publish/subscribe calls; persisted deliveries remain recoverable."""
        with self._lock:
            self._closed = True


__all__ = [
    "DurableEventBus",
    "DurableEventPublishReceipt",
    "EventBus",
    "EventBusBusyError",
    "EventBusClosedError",
    "EventBusError",
    "EventDispatchFailure",
    "EventDispatchReport",
    "EventPublishReceipt",
    "EventQueueFullError",
]
