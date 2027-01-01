import unittest

from origin.core.events import (
    EventBus,
    EventBusBusyError,
    EventBusClosedError,
    EventDispatchReport,
    EventQueueFullError,
)
from origin.core.models import EventRecord


def event(event_type, *, task_id="task-1", correlation_id="corr-1", component="engine"):
    return EventRecord(
        component=component,
        event_type=event_type,
        task_id=task_id,
        correlation_id=correlation_id,
        message=event_type,
    )


class EventBusTests(unittest.TestCase):
    def test_publish_only_enqueues_and_dispatch_preserves_fifo_order(self):
        bus = EventBus()
        received = []
        bus.subscribe(lambda item: received.append(item.event_type))
        first = event("task.started")
        second = event("operation.completed")
        bus.publish(first)
        bus.publish(second)
        self.assertEqual(received, [])
        report = bus.dispatch_pending()
        self.assertEqual(received, ["task.started", "operation.completed"])
        self.assertEqual(report, EventDispatchReport(2, 2, (), 0))

    def test_task_and_correlation_filters_prevent_cross_task_delivery(self):
        bus = EventBus()
        received = []
        bus.subscribe(
            lambda item: received.append(item.event_id),
            task_id="task-1",
            correlation_id="corr-1",
        )
        first = event("task.started", task_id="task-1", correlation_id="corr-1")
        second = event("task.started", task_id="task-2", correlation_id="corr-2")
        third = event("task.started", task_id="task-1", correlation_id="corr-other")
        bus.publish(first)
        bus.publish(second)
        bus.publish(third)
        report = bus.dispatch_pending()
        self.assertEqual(received, [first.event_id])
        self.assertEqual(report.processed_events, 3)
        self.assertEqual(report.delivered_callbacks, 1)

    def test_event_type_and_component_filters_are_exact(self):
        bus = EventBus()
        received = []
        bus.subscribe(
            lambda item: received.append(item.event_type),
            event_type="verification.passed",
            component="verifier",
        )
        bus.publish(event("verification.passed", component="verifier"))
        bus.publish(event("verification.failed", component="verifier"))
        bus.publish(event("verification.passed", component="other"))
        bus.dispatch_pending()
        self.assertEqual(received, ["verification.passed"])

    def test_subscriber_failure_is_reported_and_other_subscribers_continue(self):
        bus = EventBus()
        received = []

        def broken(_item):
            raise RuntimeError("subscriber fault")

        bus.subscribe(broken)
        bus.subscribe(lambda item: received.append(item.event_id))
        item = event("operation.completed")
        bus.publish(item)
        report = bus.dispatch_pending()
        self.assertEqual(received, [item.event_id])
        self.assertEqual(report.processed_events, 1)
        self.assertEqual(report.delivered_callbacks, 1)
        self.assertEqual(len(report.failures), 1)
        self.assertEqual(report.failures[0].event_id, item.event_id)
        self.assertEqual(report.failures[0].exception_type, "RuntimeError")
        self.assertEqual(report.failures[0].message, "subscriber fault")

    def test_unsubscribe_is_idempotent_and_affects_future_events(self):
        bus = EventBus()
        received = []
        token = bus.subscribe(lambda item: received.append(item.event_id))
        bus.publish(event("first"))
        self.assertTrue(bus.unsubscribe(token))
        self.assertFalse(bus.unsubscribe(token))
        bus.publish(event("second"))
        bus.dispatch_pending()
        self.assertEqual(received, [])

    def test_close_rejects_new_work_but_existing_queue_can_be_drained(self):
        bus = EventBus()
        received = []
        bus.subscribe(lambda item: received.append(item.event_type))
        bus.publish(event("accepted.before.close"))
        bus.close()
        self.assertTrue(bus.is_closed)
        with self.assertRaises(EventBusClosedError):
            bus.publish(event("rejected.after.close"))
        with self.assertRaises(EventBusClosedError):
            bus.subscribe(lambda _item: None)
        report = bus.dispatch_pending()
        self.assertEqual(received, ["accepted.before.close"])
        self.assertEqual(report.remaining_events, 0)
        bus.close()  # idempotent

    def test_queue_limit_rejects_without_silent_drop(self):
        bus = EventBus(queue_limit=1, history_limit=5)
        first = event("first")
        second = event("second")
        bus.publish(first)
        with self.assertRaises(EventQueueFullError):
            bus.publish(second)
        self.assertEqual(bus.pending_count, 1)
        self.assertEqual(tuple(item.event_id for item in bus.history()), (first.event_id,))

    def test_history_is_bounded_and_filterable(self):
        bus = EventBus(history_limit=2)
        first = event("event.one", task_id="task-1")
        second = event("event.two", task_id="task-2")
        third = event("event.three", task_id="task-2")
        for item in (first, second, third):
            bus.publish(item)
        self.assertEqual(tuple(item.event_id for item in bus.history()), (second.event_id, third.event_id))
        self.assertEqual(tuple(item.event_id for item in bus.history(task_id="task-2")), (second.event_id, third.event_id))
        self.assertEqual(bus.history(limit=1), (third,))

    def test_dispatch_limit_leaves_remaining_events_pending(self):
        bus = EventBus()
        received = []
        bus.subscribe(lambda item: received.append(item.event_type))
        for number in range(3):
            bus.publish(event(f"event.{number}"))
        report = bus.dispatch_pending(limit=2)
        self.assertEqual(received, ["event.0", "event.1"])
        self.assertEqual(report.processed_events, 2)
        self.assertEqual(report.remaining_events, 1)
        second_report = bus.dispatch_pending()
        self.assertEqual(second_report.processed_events, 1)
        self.assertEqual(bus.pending_count, 0)

    def test_handler_can_publish_followup_event_without_reordering(self):
        bus = EventBus()
        received = []

        def handler(item):
            received.append(item.event_type)
            if item.event_type == "first":
                bus.publish(event("third"))

        bus.subscribe(handler)
        bus.publish(event("first"))
        bus.publish(event("second"))
        report = bus.dispatch_pending()
        self.assertEqual(received, ["first", "second", "third"])
        self.assertEqual(report.processed_events, 3)

    def test_history_records_event_even_when_subscribers_fail(self):
        bus = EventBus()
        bus.subscribe(lambda _item: (_ for _ in ()).throw(RuntimeError("bad")))
        item = event("accepted")
        bus.publish(item)
        report = bus.dispatch_pending()
        self.assertEqual(len(report.failures), 1)
        self.assertEqual(bus.history(), (item,))

    def test_invalid_subscriber_and_filters_are_rejected(self):
        bus = EventBus()
        with self.assertRaises(TypeError):
            bus.subscribe("not-callable")
        with self.assertRaises(ValueError):
            bus.subscribe(lambda _item: None, task_id=" ")
        with self.assertRaises(TypeError):
            bus.publish("not-an-event")

    def test_invalid_queue_and_dispatch_limits_are_rejected(self):
        with self.assertRaises(ValueError):
            EventBus(queue_limit=0)
        bus = EventBus()
        with self.assertRaises(ValueError):
            bus.dispatch_pending(limit=-1)
        with self.assertRaises(ValueError):
            bus.dispatch_pending(limit=True)

    def test_dispatch_lock_prevents_competing_drainers(self):
        bus = EventBus()
        bus._dispatch_lock.acquire()
        try:
            with self.assertRaises(EventBusBusyError):
                bus.dispatch_pending()
        finally:
            bus._dispatch_lock.release()


if __name__ == "__main__":
    unittest.main()
