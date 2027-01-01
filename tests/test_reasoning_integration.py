from __future__ import annotations

import hashlib
import json
import unittest

from origin.core import CapabilityRegistry, ReasoningEngine, ReasoningExecutionError, ReasoningRequestError, SQLiteStore, TaskStatus


class CapabilityRegistryTests(unittest.TestCase):
    def test_registry_is_closed_and_lists_ten_capabilities(self):
        registry = CapabilityRegistry()
        self.assertEqual(len(registry.list()), 10)
        self.assertEqual(
            [item.capability_id for item in registry.list()],
            ["graph.shortest_path", "graph.verify_shortest_path",
             "logic.horn_deduction", "logic.propositional", "logic.verify_horn",
             "logic.verify_propositional", "math.evaluate", "math.solve_equation",
             "math.verify_equation", "math.verify_rational"],
        )

    def test_unknown_capability_is_rejected_before_task_creation(self):
        with SQLiteStore(":memory:") as store:
            with self.assertRaises(ReasoningRequestError):
                ReasoningEngine(store).execute({
                    "operations": [{
                        "node_id": "x", "capability": "model.fallback",
                        "arguments": {},
                    }]
                })


class ReasoningExecutionTests(unittest.TestCase):
    def test_end_to_end_all_five_capabilities_are_verified_and_persisted(self):
        request = {
            "request_id": "baseline-all-capabilities",
            "title": "Проверка всех вычислительных механизмов",
            "operations": [
                {"node_id": "arithmetic", "capability": "math.evaluate",
                 "arguments": {"expression": "(2+3)*4"}},
                {"node_id": "equation", "capability": "math.solve_equation",
                 "arguments": {"equation": "2*x+3=11"}},
                {"node_id": "logic", "capability": "logic.propositional",
                 "arguments": {"formula": "(p&q)->p"}},
                {"node_id": "deduction", "capability": "logic.horn_deduction",
                 "arguments": {
                     "facts": [{"predicate": "parent", "arguments": ["ann", "bob"]}],
                     "rules": [{
                         "rule_id": "r1",
                         "premises": [{"predicate": "parent", "arguments": ["?x", "?y"]}],
                         "conclusion": {"predicate": "known_parent", "arguments": ["?x", "?y"]},
                     }],
                 }},
                {"node_id": "path", "capability": "graph.shortest_path",
                 "arguments": {
                     "graph": {"nodes": ["a", "b", "c"],
                               "edges": [{"edge_id": "ab", "source": "a", "target": "b"},
                                         {"edge_id": "bc", "source": "b", "target": "c"}],
                               "directed": True},
                     "source": "a", "target": "c",
                 }},
            ],
        }
        streamed = []
        with SQLiteStore(":memory:") as store:
            result = ReasoningEngine(store).execute(request, on_event=streamed.append)
            self.assertEqual(result.status, TaskStatus.SUCCEEDED)
            self.assertEqual(len(result.operations), 5)
            self.assertEqual(len(result.verifications), 5)
            self.assertTrue(all(item.status.value == "passed" for item in result.verifications))
            self.assertEqual(result.outputs["arithmetic"], {"numerator": 20, "denominator": 1, "canonical": "20"})
            self.assertEqual(result.outputs["equation"]["value"], "4")
            self.assertTrue(result.outputs["logic"]["tautology"])
            self.assertEqual(result.outputs["path"]["path"], ["a", "b", "c"])
            self.assertEqual(len(streamed), len(result.events))
            self.assertEqual([item.sequence for item in streamed], sorted(item.sequence for item in streamed))
            task = store.get_task(result.task_id)
            self.assertEqual(task.status, TaskStatus.SUCCEEDED)
            self.assertEqual(len(store.list_operations(task_id=result.task_id)), 5)
            self.assertEqual(len(store.list_verifications(task_id=result.task_id)), 5)
            self.assertEqual(len(store.list_task_graphs(result.task_id)), 1)
            self.assertTrue(all(op.result_hash for op in result.operations))

    def test_reference_dependency_is_resolved_in_topological_order(self):
        request = {
            "title": "Передача результата между узлами",
            "operations": [
                {"node_id": "second", "capability": "graph.shortest_path",
                 "depends_on": ["first"],
                 "arguments": {
                     "graph": {"nodes": ["b", "c"],
                               "edges": [{"edge_id": "bc", "source": "b", "target": "c"}],
                               "directed": True},
                     "source": {"$ref": "first", "path": ["path", 1]},
                     "target": "c",
                 }},
                {"node_id": "first", "capability": "graph.shortest_path",
                 "arguments": {
                     "graph": {"nodes": ["a", "b"],
                               "edges": [{"edge_id": "ab", "source": "a", "target": "b"}],
                               "directed": True},
                     "source": "a", "target": "b",
                 }},
            ],
        }
        with SQLiteStore(":memory:") as store:
            result = ReasoningEngine(store).execute(request)
            self.assertEqual(result.outputs["second"]["path"], ["b", "c"])
            started = [event.payload["node_id"] for event in result.events
                       if event.event_type == "reasoning.operation_started"]
            self.assertEqual(started, ["first", "second"])

    def test_independent_rational_verifier_checks_agent_claim_and_persists_evidence(self):
        request = {
            "title": "Независимая проверка результата агента",
            "operations": [
                {
                    "node_id": "calculate",
                    "capability": "math.evaluate",
                    "arguments": {"expression": "(2+3)*4"},
                },
                {
                    "node_id": "verify",
                    "capability": "math.verify_rational",
                    "depends_on": ["calculate"],
                    "arguments": {
                        "expression": "(2+3)*4",
                        "numerator": {"$ref": "calculate", "path": ["numerator"]},
                        "denominator": {"$ref": "calculate", "path": ["denominator"]},
                        "output_sha256": "a" * 64,
                    },
                },
            ],
        }
        with SQLiteStore(":memory:") as store:
            result = ReasoningEngine(store).execute(request)
            verified = result.outputs["verify"]
            self.assertEqual(verified["verdict"], "passed")
            self.assertEqual(verified["checked_output_sha256"], "a" * 64)
            self.assertEqual(verified["expected_numerator"], 20)
            self.assertEqual(verified["expected_denominator"], 1)
            verification = next(
                item for item in result.verifications
                if item.subject_type == "math_verifier_execution"
            )
            self.assertEqual(verification.status.value, "passed")
            self.assertTrue(verification.independent)
            self.assertIn("method=stdlib_fraction_oracle.v1", verification.evidence[-1])
            self.assertEqual(result.status, TaskStatus.SUCCEEDED)

    def test_failed_operation_blocks_dependents_and_persists_trace(self):
        request = {
            "title": "Проверка блокировки зависимых операций",
            "operations": [
                {"node_id": "bad", "capability": "math.evaluate",
                 "arguments": {"expression": "1/0"}},
                {"node_id": "dependent", "capability": "math.evaluate",
                 "depends_on": ["bad"], "arguments": {"expression": "2+2"}},
            ],
        }
        with SQLiteStore(":memory:") as store:
            with self.assertRaises(ReasoningExecutionError):
                ReasoningEngine(store).execute(request)
            tasks = store._connection.execute("SELECT task_id FROM tasks").fetchall()
            self.assertEqual(len(tasks), 1)
            task_id = tasks[0]["task_id"]
            task = store.get_task(task_id)
            self.assertEqual(task.status, TaskStatus.FAILED)
            operations = store.list_operations(task_id=task_id)
            self.assertEqual(len(operations), 2)
            self.assertEqual(operations[0].status.value, "failed")
            self.assertEqual(operations[1].status.value, "blocked")
            events = store.list_task_event_snapshots(task_id)
            self.assertTrue(any(item.event.event_type == "reasoning.operation_blocked" for item in events))

    def test_request_rejects_missing_dependency_and_cycle(self):
        base = {"operations": [
            {"node_id": "a", "capability": "math.evaluate", "arguments": {"expression": "1+1"},
             "depends_on": ["b"]},
            {"node_id": "b", "capability": "math.evaluate", "arguments": {"expression": "2+2"},
             "depends_on": ["a"]},
        ]}
        with SQLiteStore(":memory:") as store:
            with self.assertRaises(ValueError):
                ReasoningEngine(store).execute(base)

    def test_successful_replay_is_idempotent(self):
        request = {"request_id": "replay-test", "operations": [
            {"node_id": "sum", "capability": "math.evaluate", "arguments": {"expression": "6*7"}}
        ]}
        with SQLiteStore(":memory:") as store:
            engine = ReasoningEngine(store)
            first = engine.execute(request)
            second = engine.execute(request)
            self.assertEqual(first.task_id, second.task_id)
            self.assertTrue(second.duplicate)
            self.assertEqual(len(store.list_operations(task_id=first.task_id)), 1)

    def test_arguments_are_strict_and_unknown_fields_rejected(self):
        request = {"operations": [{
            "node_id": "sum", "capability": "math.evaluate",
            "arguments": {"expression": "1+2", "execute": "no"},
        }]}
        with SQLiteStore(":memory:") as store:
            with self.assertRaises(ReasoningRequestError):
                ReasoningEngine(store).execute(request)


class IndependentRecipeVerifierTests(unittest.TestCase):
    def test_verifier_returns_failed_verdict_for_a_hash_consistent_wrong_artifact(self):
        claimed = {"result": {"status": "forged", "value": "999"}}
        digest = hashlib.sha256(json.dumps(
            claimed, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        ).encode("utf-8")).hexdigest()
        request = {
            "title": "Негативная проверка verifier",
            "operations": [{
                "node_id": "verify",
                "capability": "math.verify_equation",
                "arguments": {
                    "equation": "2*x+3=7",
                    "claimed_output": claimed,
                    "output_sha256": digest,
                },
            }],
        }
        with SQLiteStore(":memory:") as store:
            result = ReasoningEngine(store).execute(request)
            self.assertEqual(result.status, TaskStatus.SUCCEEDED)
            self.assertEqual(result.outputs["verify"]["verdict"], "failed")
            self.assertEqual(result.outputs["verify"]["checked_output_sha256"], digest)
            self.assertTrue(result.verifications[0].independent)
            self.assertEqual(result.verifications[0].status.value, "passed")



if __name__ == "__main__":
    unittest.main()
