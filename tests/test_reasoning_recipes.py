from __future__ import annotations

import unittest

from origin.agents.planner import AgentPlannerError, _normalise_request
from origin.agents.recipes import ReasoningRecipeError, compile_reasoning_recipe
from origin.core import ReasoningEngine, SQLiteStore, TaskStatus


SCENARIOS = [
    ("equation", {"equation": "2*x + 3 = 7"}, "math.solve_equation"),
    ("propositional_logic", {"formula": "(p&q)->p", "question": "tautology"}, "logic.propositional"),
    ("horn_deduction", {
        "facts": [{"predicate": "parent", "arguments": ["alice", "bob"]}],
        "rules": [{
            "rule_id": "r1",
            "premises": [{"predicate": "parent", "arguments": ["?x", "?y"]}],
            "conclusion": {"predicate": "known_parent", "arguments": ["?x", "?y"]},
        }],
    }, "logic.horn_deduction"),
    ("graph_path", {
        "graph": {
            "nodes": ["a", "b", "c"],
            "edges": [
                {"edge_id": "ab", "source": "a", "target": "b"},
                {"edge_id": "bc", "source": "b", "target": "c"},
            ],
            "directed": True,
        },
        "source": "a",
        "target": "c",
    }, "graph.shortest_path"),
]


class ReasoningRecipeTests(unittest.TestCase):
    def test_compiles_all_four_typed_recipe_families(self):
        for task_type, inputs, capability in SCENARIOS:
            with self.subTest(task_type=task_type):
                compiled = compile_reasoning_recipe({
                    "request_id": "scenario-ru-01",
                    "task_type": task_type,
                    "title": "Проверочный сценарий",
                    "inputs": inputs,
                })
                self.assertEqual(compiled["request_id"], "scenario-ru-01")
                self.assertNotIn("inputs", compiled)
                self.assertEqual(len(compiled["operations"]), 1)
                self.assertEqual(compiled["operations"][0]["capability"], capability)
                self.assertEqual(compiled["operations"][0]["node_id"], "reason")

    def test_compiled_recipes_execute_with_independent_audit_records(self):
        for task_type, inputs, capability in SCENARIOS:
            with self.subTest(task_type=task_type):
                compiled = compile_reasoning_recipe({
                    "task_type": task_type,
                    "title": "Интеграционная проверка",
                    "inputs": inputs,
                })
                self.assertEqual(compiled["operations"][0]["capability"], capability)
                with SQLiteStore(":memory:") as store:
                    result = ReasoningEngine(store).execute(compiled)
                self.assertEqual(result.status, TaskStatus.SUCCEEDED)
                self.assertEqual(len(result.operations), 1)
                self.assertEqual(len(result.verifications), 1)
                self.assertTrue(result.verifications[0].independent)
                self.assertEqual(result.verifications[0].status.value, "passed")

    def test_planner_accepts_all_four_typed_recipe_requests(self):
        for task_type, inputs, _capability in SCENARIOS:
            with self.subTest(task_type=task_type):
                normalized = _normalise_request({
                    "task_type": task_type,
                    "title": "Задача для Planner",
                    "inputs": inputs,
                })
                self.assertEqual(normalized["task_type"], task_type)
                self.assertTrue(normalized["requires_verification"])


    def test_entailment_compiles_to_implication_and_keeps_counterexample_table(self):
        compiled = compile_reasoning_recipe({
            "task_type": "propositional_logic",
            "title": "Проверить следование",
            "inputs": {
                "question": "entailment",
                "premises": ["p", "p -> q"],
                "conclusion": "q",
                "variables": ["p", "q"],
            },
        })
        operation = compiled["operations"][0]
        self.assertEqual(operation["arguments"]["formula"], "((p) & (p -> q)) -> (q)")
        self.assertIn("логического следования", compiled["title"])
        with SQLiteStore(":memory:") as store:
            result = ReasoningEngine(store).execute(compiled)
        self.assertEqual(result.status, TaskStatus.SUCCEEDED)
        artifact = result.outputs["reason"]
        self.assertEqual(artifact["variables"], ["p", "q"])
        self.assertTrue(all(row["value"] for row in artifact["truth_table"]))

    def test_entailment_counterexample_is_present_for_invalid_consequence(self):
        compiled = compile_reasoning_recipe({
            "task_type": "propositional_logic",
            "title": "Проверить неверное следование",
            "inputs": {
                "question": "entailment",
                "premises": ["p"],
                "conclusion": "q",
                "variables": ["p", "q"],
            },
        })
        with SQLiteStore(":memory:") as store:
            result = ReasoningEngine(store).execute(compiled)
        artifact = result.outputs["reason"]
        counterexamples = [row for row in artifact["truth_table"] if not row["value"]]
        self.assertEqual(len(counterexamples), 1)
        self.assertEqual(counterexamples[0]["assignment"], {"p": True, "q": False})

    def test_entailment_rejects_missing_or_inconsistent_variables(self):
        requests = [
            {"question": "entailment", "premises": [], "conclusion": "q"},
            {"question": "entailment", "premises": ["p"], "conclusion": "q", "variables": ["p"]},
        ]
        for inputs in requests:
            with self.subTest(inputs=inputs), self.assertRaises(ReasoningRecipeError):
                compile_reasoning_recipe({
                    "task_type": "propositional_logic", "title": "Проверка",
                    "inputs": inputs,
                })

    def test_recipe_compilation_is_deterministic(self):
        request = {
            "task_type": "equation",
            "title": "Решить уравнение",
            "inputs": {"equation": "2*x + 3 = 7"},
        }
        self.assertEqual(compile_reasoning_recipe(request), compile_reasoning_recipe(request))

    def test_rejects_malformed_or_out_of_scope_recipe_requests(self):
        requests = [
            {"task_type": "unknown", "title": "x", "inputs": {}},
            {"task_type": "equation", "title": "x", "inputs": {"equation": "x=1", "extra": True}},
            {"task_type": "propositional_logic", "title": "x", "inputs": {"formula": "p", "question": "unknown"}},
            {"task_type": "propositional_logic", "title": "x", "inputs": {
                "formula": "p", "variables": ["q"],
            }},
            {"task_type": "horn_deduction", "title": "x", "inputs": {"facts": [], "rules": [], "extra": 1}},
            {"task_type": "graph_path", "title": "x", "inputs": {
                "graph": {"nodes": [], "edges": [], "directed": True},
                "source": "a",
                "target": "b",
                "extra": 1,
            }},
        ]
        for request in requests:
            with self.subTest(request=request):
                with self.assertRaises(ReasoningRecipeError):
                    compile_reasoning_recipe(request)

    def test_equation_integer_domain_filters_fractional_root(self):
        compiled = compile_reasoning_recipe({
            "task_type": "equation", "title": "Решить в целых числах",
            "inputs": {"equation": "2*x = 3", "declared_variables": ["x"],
                       "domain": {"kind": "integer", "excluded_values": []}},
        })
        with SQLiteStore(":memory:") as store:
            result = ReasoningEngine(store).execute(compiled)
        artifact = result.outputs["reason"]
        self.assertEqual(artifact["declared_variables"], ["x"])
        self.assertEqual(artifact["domain_check"]["status"], "outside_domain")
        self.assertFalse(artifact["domain_check"]["accepted"])

    def test_equation_excluded_value_is_not_accepted(self):
        compiled = compile_reasoning_recipe({
            "task_type": "equation", "title": "Исключить значение",
            "inputs": {"equation": "x = 2",
                       "domain": {"kind": "rational", "excluded_values": ["2"]}},
        })
        with SQLiteStore(":memory:") as store:
            result = ReasoningEngine(store).execute(compiled)
        self.assertEqual(result.outputs["reason"]["domain_check"]["status"], "excluded_value")

    def test_propositional_query_exposes_counterexample(self):
        compiled = compile_reasoning_recipe({
            "task_type": "propositional_logic", "title": "Тавтология",
            "inputs": {"formula": "p -> q", "question": "tautology", "variables": ["p", "q"]},
        })
        with SQLiteStore(":memory:") as store:
            result = ReasoningEngine(store).execute(compiled)
        query = result.outputs["reason"]["query"]
        self.assertFalse(query["satisfied"])
        self.assertEqual(query["counterexamples"][0]["assignment"], {"p": True, "q": False})

    def test_horn_goal_query_includes_verified_proof_chain(self):
        inputs = {
            "facts": [{"predicate": "parent", "arguments": ["alice", "bob"]}],
            "rules": [{"rule_id": "r1",
                       "premises": [{"predicate": "parent", "arguments": ["?x", "?y"]}],
                       "conclusion": {"predicate": "known_parent", "arguments": ["?x", "?y"]}}],
            "goals": [{"predicate": "known_parent", "arguments": ["alice", "bob"]}],
        }
        compiled = compile_reasoning_recipe({
            "task_type": "horn_deduction", "title": "Цель", "inputs": inputs,
        })
        with SQLiteStore(":memory:") as store:
            result = ReasoningEngine(store).execute(compiled)
        goal = result.outputs["reason"]["goal_queries"][0]
        self.assertTrue(goal["entailed"])
        self.assertEqual([step["rule_id"] for step in goal["proof_chain"]], ["r1"])
        self.assertGreater(len(result.outputs["reason"]["rule_match_trace"]), 0)
        self.assertEqual(
            result.outputs["reason"]["rule_match_trace_total_count"],
            len(result.outputs["reason"]["rule_match_trace"])
            + result.outputs["reason"]["rule_match_trace_omitted_count"],
        )

    def test_graph_blocked_node_and_cost_limit_are_reported(self):
        inputs = {
            "graph": {"nodes": ["a", "b", "c", "d"],
                      "edges": [{"edge_id": "ab", "source": "a", "target": "b", "weight": 1},
                                {"edge_id": "bd", "source": "b", "target": "d", "weight": 1},
                                {"edge_id": "ac", "source": "a", "target": "c", "weight": 3},
                                {"edge_id": "cd", "source": "c", "target": "d", "weight": 3}],
                      "directed": True},
            "source": "a", "target": "d",
            "constraints": {"blocked_nodes": ["b"], "max_cost": 5},
        }
        compiled = compile_reasoning_recipe({
            "task_type": "graph_path", "title": "Путь с ограничениями", "inputs": inputs,
        })
        with SQLiteStore(":memory:") as store:
            result = ReasoningEngine(store).execute(compiled)
        artifact = result.outputs["reason"]
        self.assertEqual(artifact["constraint_check"]["status"], "cost_limit_exceeded")
        self.assertFalse(artifact["constraint_check"]["satisfied"])
        self.assertEqual(artifact["constraint_check"]["minimum_cost_before_max_cost"], 6)
        self.assertGreater(len(artifact["route_trace"]), 0)
        self.assertEqual(
            artifact["route_trace_total_count"],
            len(artifact["route_trace"]) + artifact["route_trace_omitted_count"],
        )

    def test_recipe_requires_explicit_typed_fields(self):
        with self.assertRaises(ReasoningRecipeError):
            compile_reasoning_recipe({
                "task_type": "equation",
                "title": "x",
                "inputs": {},
            })

    def test_planner_does_not_allow_disabling_recipe_verification(self):
        with self.assertRaises(AgentPlannerError):
            _normalise_request({
                "task_type": "equation",
                "title": "Проверить уравнение",
                "inputs": {"equation": "x=1"},
                "requires_verification": False,
            })


if __name__ == "__main__":
    unittest.main()
