import hashlib
import json
import unittest
from datetime import datetime, timedelta, timezone

from origin.core.models import (
    EventRecord,
    ModelValidationError,
    OperationRecord,
    OperationStatus,
    ProvenanceRecord,
    ProvenanceType,
    TaskEnvelope,
    TaskGraph,
    TaskNode,
    TaskNodeStatus,
    TaskStatus,
    VerificationRecord,
    VerificationStatus,
)


class JsonRoundTripTests(unittest.TestCase):
    def assert_round_trip(self, record):
        encoded = record.to_json()
        decoded = type(record).from_json(encoded)
        self.assertEqual(decoded, record)
        self.assertEqual(decoded.to_json(), encoded)
        self.assertEqual(json.loads(encoded), record.to_dict())

    def test_task_envelope_round_trip_and_hash(self):
        record = TaskEnvelope(
            source_text="Решить 2 + 2",
            task_id="task-1",
            correlation_id="corr-1",
            inputs={"values": [2, 2]},
            constraints=("use_exact_arithmetic",),
            budget={"operations": 100},
        )
        self.assertEqual(record.input_sha256, hashlib.sha256("Решить 2 + 2".encode()).hexdigest())
        self.assert_round_trip(record)

    def test_task_node_round_trip(self):
        self.assert_round_trip(TaskNode(
            node_id="node-1",
            node_type="operation",
            title="Сложить числа",
            status=TaskNodeStatus.RUNNING,
            metadata={"precision": "integer", "flags": [True, False]},
        ))

    def test_task_graph_round_trip_and_topological_order(self):
        graph = TaskGraph(
            task_id="task-1",
            graph_id="graph-1",
            nodes=(
                TaskNode(node_id="n1", node_type="input", title="Вход"),
                TaskNode(node_id="n2", node_type="operation", title="Вычисление", dependencies=("n1",)),
                TaskNode(node_id="n3", node_type="verification", title="Проверка", dependencies=("n2",)),
            ),
        )
        self.assertEqual(graph.topological_order(), ("n1", "n2", "n3"))
        self.assert_round_trip(graph)

    def test_operation_round_trip(self):
        now = datetime.now(timezone.utc)
        record = OperationRecord(
            task_id="task-1",
            engine_id="math",
            engine_version="0.1.0",
            algorithm="integer_addition",
            operation_id="op-1",
            status=OperationStatus.SUCCEEDED,
            created_at=now,
            started_at=now + timedelta(milliseconds=1),
            finished_at=now + timedelta(milliseconds=2),
            input_hashes=("a" * 64,),
            result_hash="b" * 64,
            arguments={"left": 2, "right": 2},
            counters={"steps": 1},
            output={"value": 4},
        )
        self.assert_round_trip(record)

    def test_verification_round_trip(self):
        self.assert_round_trip(VerificationRecord(
            subject_type="operation",
            subject_id="op-1",
            verifier="exact-arithmetic-checker",
            method="recompute",
            status=VerificationStatus.PASSED,
            independent=True,
            evidence=("same-result",),
        ))

    def test_provenance_round_trip(self):
        self.assert_round_trip(ProvenanceRecord(
            subject_type="parameter",
            subject_id="precision",
            origin_type=ProvenanceType.ALGORITHM_CONSTANT,
            source="origin.math.integer",
            method="constant_definition",
            method_version="1.0",
            artifact_sha256="c" * 64,
        ))

    def test_event_round_trip(self):
        self.assert_round_trip(EventRecord(
            component="math_engine",
            event_type="operation.completed",
            event_id="event-1",
            task_id="task-1",
            correlation_id="corr-1",
            payload={"result": 4, "trace": ["add", "verify"]},
            provenance_ids=("prov-1",),
        ))

    def test_timestamps_are_normalised_to_utc_and_explicit(self):
        record = EventRecord(
            component="test",
            event_type="clock.checked",
            occurred_at="2026-12-31T15:00:00+03:00",
        )
        self.assertEqual(record.occurred_at, datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc))
        self.assertIn('"occurred_at":"2026-12-31T12:00:00.000000Z"', record.to_json())

    def test_records_generate_stable_ids_at_construction(self):
        record = TaskEnvelope(source_text="task")
        first_id = record.task_id
        first_json = record.to_json()
        self.assertEqual(record.task_id, first_id)
        self.assertEqual(record.to_json(), first_json)
        self.assertEqual(TaskEnvelope.from_json(first_json).task_id, first_id)

    def test_nested_json_data_is_copied_and_immutable(self):
        source = {"nested": {"values": [1, 2]}}
        record = EventRecord(component="test", event_type="data.created", payload=source)
        source["nested"]["values"].append(3)
        self.assertEqual(record.payload["nested"]["values"], (1, 2))
        with self.assertRaises(TypeError):
            record.payload["new"] = "value"


class ValidationTests(unittest.TestCase):
    def test_empty_task_text_rejected(self):
        with self.assertRaises(ModelValidationError):
            TaskEnvelope(source_text="  ")

    def test_unknown_fields_rejected_on_deserialisation(self):
        with self.assertRaises(ModelValidationError):
            TaskEnvelope.from_dict({"source_text": "task", "unexpected": True})

    def test_input_hash_must_match_source_text(self):
        with self.assertRaises(ModelValidationError):
            TaskEnvelope(source_text="actual", input_sha256="0" * 64)

    def test_invalid_status_rejected(self):
        with self.assertRaises(ModelValidationError):
            TaskNode(node_type="step", title="Step", status="imaginary")

    def test_naive_timestamp_rejected(self):
        with self.assertRaises(ModelValidationError):
            EventRecord(component="test", event_type="time.invalid", occurred_at=datetime(2026, 1, 1))

    def test_invalid_json_metadata_rejected(self):
        with self.assertRaises(ModelValidationError):
            EventRecord(component="test", event_type="bad.payload", payload={"number": float("nan")})

    def test_non_string_json_key_rejected(self):
        with self.assertRaises(ModelValidationError):
            EventRecord(component="test", event_type="bad.payload", payload={1: "not allowed"})

    def test_duplicate_graph_nodes_rejected(self):
        first = TaskNode(node_id="n1", node_type="step", title="one")
        second = TaskNode(node_id="n1", node_type="step", title="two")
        with self.assertRaises(ModelValidationError):
            TaskGraph(task_id="task-1", nodes=(first, second))

    def test_missing_graph_dependency_rejected(self):
        node = TaskNode(node_id="n2", node_type="step", title="two", dependencies=("missing",))
        with self.assertRaises(ModelValidationError):
            TaskGraph(task_id="task-1", nodes=(node,))

    def test_dependency_cycle_rejected(self):
        first = TaskNode(node_id="n1", node_type="step", title="one", dependencies=("n2",))
        second = TaskNode(node_id="n2", node_type="step", title="two", dependencies=("n1",))
        with self.assertRaises(ModelValidationError):
            TaskGraph(task_id="task-1", nodes=(first, second))

    def test_parent_cycle_rejected(self):
        first = TaskNode(node_id="n1", node_type="step", title="one", parent_node_id="n2")
        second = TaskNode(node_id="n2", node_type="step", title="two", parent_node_id="n1")
        with self.assertRaises(ModelValidationError):
            TaskGraph(task_id="task-1", nodes=(first, second))

    def test_missing_parent_rejected(self):
        node = TaskNode(node_id="n1", node_type="step", title="one", parent_node_id="missing")
        with self.assertRaises(ModelValidationError):
            TaskGraph(task_id="task-1", nodes=(node,))

    def test_invalid_operation_time_order_rejected(self):
        now = datetime.now(timezone.utc)
        with self.assertRaises(ModelValidationError):
            OperationRecord(
                task_id="task-1",
                engine_id="engine",
                engine_version="1",
                algorithm="sample",
                status=OperationStatus.SUCCEEDED,
                created_at=now,
                started_at=now + timedelta(seconds=2),
                finished_at=now + timedelta(seconds=1),
            )

    def test_running_operation_requires_start_without_finish(self):
        with self.assertRaises(ModelValidationError):
            OperationRecord(
                task_id="task-1", engine_id="engine", engine_version="1", algorithm="sample",
                status=OperationStatus.RUNNING,
            )

    def test_terminal_operation_requires_finish(self):
        with self.assertRaises(ModelValidationError):
            OperationRecord(
                task_id="task-1", engine_id="engine", engine_version="1", algorithm="sample",
                status=OperationStatus.SUCCEEDED,
            )

    def test_negative_seed_rejected(self):
        with self.assertRaises(ModelValidationError):
            OperationRecord(
                task_id="task-1", engine_id="engine", engine_version="1", algorithm="sample", seed=-1
            )

    def test_invalid_hash_rejected(self):
        with self.assertRaises(ModelValidationError):
            ProvenanceRecord(
                subject_type="parameter", subject_id="p1",
                origin_type=ProvenanceType.DERIVED_VALUE, source="test", artifact_sha256="bad"
            )

    def test_provenance_self_parent_rejected(self):
        with self.assertRaises(ModelValidationError):
            ProvenanceRecord(
                subject_type="parameter", subject_id="p1",
                origin_type=ProvenanceType.DERIVED_VALUE, source="test",
                provenance_id="prov-1", parent_ids=("prov-1",)
            )

    def test_empty_verification_subject_rejected(self):
        with self.assertRaises(ModelValidationError):
            VerificationRecord(
                subject_type="operation", subject_id=" ", verifier="checker", method="recompute"
            )

    def test_empty_event_type_rejected(self):
        with self.assertRaises(ModelValidationError):
            EventRecord(component="test", event_type=" ")
    
    def test_wrong_boolean_type_rejected(self):
        with self.assertRaises(ModelValidationError):
            VerificationRecord(
                subject_type="operation", subject_id="op-1",
                verifier="checker", method="recompute", independent="false"
            )


if __name__ == "__main__":
    unittest.main()
