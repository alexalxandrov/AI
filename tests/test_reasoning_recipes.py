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
