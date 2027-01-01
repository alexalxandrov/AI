from __future__ import annotations

import unittest

from origin.agents.recipes import ReasoningRecipeError, compile_reasoning_recipe


class ReasoningRecipeTests(unittest.TestCase):
    def test_compiles_all_four_typed_recipe_families(self):
        scenarios = [
            ("equation", {"equation": "2*x + 3 = 7"}, "math.solve_equation"),
            ("propositional_logic", {"formula": "p -> q", "question": "tautology"}, "logic.propositional"),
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
                    "nodes": ["a", "b"],
                    "edges": [{"edge_id": "e1", "source": "a", "target": "b"}],
                    "directed": True,
                },
                "source": "a",
                "target": "b",
            }, "graph.shortest_path"),
        ]
        for task_type, inputs, capability in scenarios:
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
            {"task_type": "propositional_logic", "title": "x", "inputs": {"formula": "p", "question": "entailment"}},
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


if __name__ == "__main__":
    unittest.main()
