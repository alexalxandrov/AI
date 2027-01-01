import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from origin.core.storage import SCHEMA_VERSION
from origin.core import (
    DurableEventBus, EventBusClosedError, EventRecord, SQLiteStore,
    StorageConflictError, StorageIntegrityError,
)


def make_event(name, *, event_id=None, component="engine", task_id=None, message=None):
    values = {
        "component": component,
        "event_type": name,
        "task_id": task_id,
        "message": message or name,
    }
    if event_id is not None:
        values["event_id"] = event_id
    return EventRecord(**values)


class DurableEventBusTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "origin.sqlite3"
        self.store = SQLiteStore(self.path)
        self.bus = DurableEventBus(self.store)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_commit_precedes_callback_and_success_is_acknowledged(self):
        received = []
        self.bus.subscribe(lambda event: received.append(event.event_id), consumer_id="audit")
        item = make_event("task.received")
        receipt = self.bus.publish(item)
        self.assertEqual(receipt.event_id, item.event_id)
        self.assertEqual(receipt.sequence, 1)
        self.assertFalse(receipt.duplicate)
        self.assertEqual(receipt.pending_deliveries, 1)
        self.assertEqual(self.store.get_event(item.event_id), item)
        self.assertEqual(received, [])
        report = self.bus.dispatch_pending()
        self.assertEqual(received, [item.event_id])
        self.assertEqual((report.processed_events, report.delivered_callbacks), (1, 1))
        self.assertEqual(report.remaining_events, 0)

    def test_pending_delivery_recovers_after_reopen(self):
        received = []
        self.bus.subscribe(lambda event: received.append(event.event_type), consumer_id="worker")
        self.bus.publish(make_event("operation.completed"))
        self.bus.close()
        self.store.close()
        self.store = SQLiteStore(self.path)
        self.bus = DurableEventBus(self.store)
        self.bus.subscribe(lambda event: received.append(event.event_type), consumer_id="worker")
        result = self.bus.dispatch_pending()
        self.assertEqual(received, ["operation.completed"])
        self.assertEqual(result.processed_events, 1)
        self.assertEqual(result.remaining_events, 0)

    def test_acknowledged_delivery_does_not_repeat_after_reopen(self):
        received = []
        self.bus.subscribe(lambda event: received.append(event.event_id), consumer_id="worker")
        item = make_event("verification.passed")
        self.bus.publish(item)
        self.bus.dispatch_pending()
        self.store.close()
        self.store = SQLiteStore(self.path)
        self.bus = DurableEventBus(self.store)
        self.bus.subscribe(lambda event: received.append(event.event_id), consumer_id="worker")
        result = self.bus.dispatch_pending()
        self.assertEqual(received, [item.event_id])
        self.assertEqual(result.processed_events, 0)
        self.assertEqual(self.bus.pending_count, 0)

    def test_failed_consumer_retries_oldest_before_later_events(self):
        self.bus.subscribe(
            lambda event: (_ for _ in ()).throw(RuntimeError("temporary")),
            consumer_id="ordered",
        )
        first, second = make_event("first"), make_event("second")
        self.bus.publish(first)
        self.bus.publish(second)
        failed = self.bus.dispatch_pending()
        self.assertEqual(failed.processed_events, 1)
        self.assertEqual(failed.failures[0].event_id, first.event_id)
        self.assertEqual(failed.remaining_events, 2)
        self.bus.unsubscribe("ordered")
        received = []
        self.bus.subscribe(lambda event: received.append(event.event_type), consumer_id="ordered")
        success = self.bus.dispatch_pending()
        self.assertEqual(received, ["first", "second"])
        self.assertEqual(success.delivered_callbacks, 2)
        self.assertEqual(success.remaining_events, 0)

    def test_other_consumers_continue_when_one_consumer_fails(self):
        self.bus.subscribe(
            lambda event: (_ for _ in ()).throw(ValueError("bad")),
            consumer_id="broken",
        )
        received = []
        self.bus.subscribe(lambda event: received.append(event.event_id), consumer_id="healthy")
        item = make_event("shared")
        self.bus.publish(item)
        report = self.bus.dispatch_pending()
        self.assertEqual(report.processed_events, 2)
        self.assertEqual(report.delivered_callbacks, 1)
        self.assertEqual(len(report.failures), 1)
        self.assertEqual(received, [item.event_id])
        self.assertEqual(self.store.count_pending_event_deliveries(consumer_id="broken"), 1)
        self.assertEqual(self.store.count_pending_event_deliveries(consumer_id="healthy"), 0)

    def test_filters_and_explicit_historical_replay(self):
        self.store.append_event(make_event("alpha", component="math"))
        self.store.append_event(make_event("beta", component="math"))
        received = []
        self.bus.subscribe(
            lambda event: received.append(event.event_type),
            consumer_id="math-audit", event_type="alpha",
            component="math", replay_existing=True,
        )
        self.bus.publish(make_event("beta", component="math"))
        self.bus.publish(make_event("alpha", component="other"))
        self.bus.publish(make_event("alpha", component="math"))
        result = self.bus.dispatch_pending()
        self.assertEqual(received, ["alpha", "alpha"])
        self.assertEqual(result.processed_events, 2)
        self.assertEqual(result.remaining_events, 0)

    def test_duplicate_is_idempotent_and_conflicting_content_rejected(self):
        self.bus.subscribe(lambda event: None, consumer_id="audit")
        item = make_event("same")
        first = self.bus.publish(item)
        duplicate = self.bus.publish(item)
        self.assertEqual(first.sequence, duplicate.sequence)
        self.assertFalse(first.duplicate)
        self.assertTrue(duplicate.duplicate)
        self.assertEqual(self.bus.pending_count, 1)
        with self.assertRaises(StorageConflictError):
            self.bus.publish(replace(item, message="different"))
        self.assertEqual(len(self.store.list_events()), 1)
        self.assertEqual(self.bus.pending_count, 1)

    def test_database_failure_rejects_publish_without_memory_fallback(self):
        self.bus.subscribe(lambda event: self.fail("callback must not run"), consumer_id="audit")
        item = make_event("db.failure")
        with patch.object(self.store, "publish_event", side_effect=OSError("disk unavailable")):
            with self.assertRaisesRegex(OSError, "disk unavailable"):
                self.bus.publish(item)
        self.assertEqual(self.bus.pending_count, 0)
        self.assertIsNone(self.store.get_event(item.event_id))

    def test_foreign_key_failure_rolls_back_event_and_delivery(self):
        self.bus.subscribe(lambda event: None, consumer_id="audit")
        item = make_event("invalid.task.ref", task_id="missing-task")
        with self.assertRaises(StorageIntegrityError):
            self.bus.publish(item)
        self.assertIsNone(self.store.get_event(item.event_id))
        self.assertEqual(self.bus.pending_count, 0)

    def test_unsubscribe_preserves_and_replay_can_recover_events_during_gap(self):
        received = []
        self.bus.subscribe(lambda event: received.append(event.event_type), consumer_id="temporary")
        self.assertTrue(self.bus.unsubscribe("temporary"))
        self.assertFalse(self.bus.unsubscribe("temporary"))
        self.bus.publish(make_event("during.gap"))
        self.assertEqual(self.bus.pending_count, 0)
        self.bus.subscribe(
            lambda event: received.append(event.event_type),
            consumer_id="temporary", replay_existing=True,
        )
        self.bus.dispatch_pending()
        self.assertEqual(received, ["during.gap"])

    def test_dispatch_limit_leaves_remaining_rows_pending(self):
        self.bus.subscribe(lambda event: None, consumer_id="limited")
        for name in ("one", "two", "three"):
            self.bus.publish(make_event(name))
        first = self.bus.dispatch_pending(limit=1)
        self.assertEqual(first.processed_events, 1)
        self.assertEqual(first.remaining_events, 2)
        second = self.bus.dispatch_pending()
        self.assertEqual(second.processed_events, 2)
        self.assertEqual(second.remaining_events, 0)

    def test_close_rejects_new_publish_but_existing_delivery_can_drain(self):
        received = []
        self.bus.subscribe(lambda event: received.append(event.event_type), consumer_id="close")
        self.bus.publish(make_event("before.close"))
        self.bus.close()
        self.assertTrue(self.bus.is_closed)
        with self.assertRaises(EventBusClosedError):
            self.bus.publish(make_event("after.close"))
        report = self.bus.dispatch_pending()
        self.assertEqual(received, ["before.close"])
        self.assertEqual(report.remaining_events, 0)

    def test_consumer_filters_cannot_change_under_existing_id(self):
        self.bus.subscribe(lambda event: None, consumer_id="fixed", event_type="alpha")
        self.bus.unsubscribe("fixed")
        with self.assertRaises(StorageConflictError):
            self.bus.subscribe(lambda event: None, consumer_id="fixed", event_type="beta")

    def test_schema_v1_migrates_through_latest_schema(self):
        with self.store.transaction():
            self.store._connection.execute("DROP TABLE event_deliveries")
            self.store._connection.execute("DROP TABLE event_consumers")
            self.store._connection.execute("DELETE FROM schema_migrations WHERE version IN (2, 3)")
        self.store.close()
        self.store = SQLiteStore(self.path)
        self.assertEqual(self.store.schema_version, SCHEMA_VERSION)
        self.assertEqual(self.store.migrate(), SCHEMA_VERSION)
        with self.store._lock:
            rows = self.store._connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name IN ('event_consumers', 'event_deliveries') ORDER BY name"
            ).fetchall()
        self.assertEqual(tuple(row["name"] for row in rows), ("event_consumers", "event_deliveries"))


if __name__ == "__main__":
    unittest.main()
