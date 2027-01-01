from __future__ import annotations

import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import main as origin_main


def spec():
    return {
        "format_version": "1.0.0",
        "agent_id": "arithmetic-helper",
        "name": "Агент точной арифметики",
        "version": "0.1.0",
        "description": "CLI smoke-test agent.",
        "purpose": "Вычислять точные арифметические выражения.",
        "autonomy_level": "A0",
        "memory_policy": {"mode": "none", "max_bytes": 0, "retention_seconds": 0},
        "capabilities": [{
            "capability_id": "math.evaluate", "version": "0.1.0",
            "scope": ["typed_json_request"],
        }],
        "skill_refs": [],
        "input_contract": {
            "type": "object", "required": ["expression"],
            "properties": {"expression": {"type": "string"}},
        },
        "output_contract": {
            "type": "object", "required": ["numerator", "denominator", "canonical"],
            "properties": {
                "numerator": {"type": "integer"},
                "denominator": {"type": "integer", "minimum": 1},
                "canonical": {"type": "string"},
            },
        },
        "budgets": {
            "max_operations": 2, "max_input_bytes": 4096, "max_output_bytes": 4096,
        },
    }


def successful_regression():
    suites = [
        {"suite_id": name, "passed": 1, "total": 1, "deterministic": 1, "success": True}
        for name in ("exact_math", "linear_equations", "propositional_logic", "horn_deduction", "graph_path", "reasoning_integration")
    ]
    return {"suite_count": 6, "passed_suites": 6, "success": True, "suites": suites}


class AgentRuntimeCliTests(unittest.TestCase):
    def test_agent_execute_command_runs_reasoning_and_outputs_contract_verified_result(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            root.mkdir(exist_ok=True)
            spec_path = root / "agent.json"
            spec_path.write_text(json.dumps(spec(), ensure_ascii=False), encoding="utf-8")

            with redirect_stdout(StringIO()):
                created = origin_main.main([
                    "--root", str(root), "agents", "create", str(spec_path),
                ])
            self.assertEqual(created, 0)

            candidate_id = next(
                item.name for item in (root / "agents" / "candidates").iterdir()
                if item.is_dir()
            )
            with patch("origin.agents.factory.run_regression_suite", return_value=successful_regression()):
                with redirect_stdout(StringIO()):
                    validated = origin_main.main([
                        "--root", str(root), "agents", "validate", candidate_id,
                    ])
            self.assertEqual(validated, 0)
            with redirect_stdout(StringIO()):
                approved = origin_main.main([
                    "--root", str(root), "agents", "approve", candidate_id,
                    "--approved-by", "cli-reviewer", "--note", "Approved for runtime smoke.",
                ])
            self.assertEqual(approved, 0)
            with redirect_stdout(StringIO()):
                activated = origin_main.main([
                    "--root", str(root), "agents", "activate", candidate_id,
                    "--activated-by", "cli-operator",
                ])
            self.assertEqual(activated, 0)

            inputs_path = root / "inputs.json"
            inputs_path.write_text(json.dumps({"expression": "10/4"}), encoding="utf-8")
            operations_path = root / "operations.json"
            operations_path.write_text(json.dumps([{
                "node_id": "evaluate", "capability": "math.evaluate",
                "arguments": {"expression": {"$input": "expression"}},
            }]), encoding="utf-8")
            bindings_path = root / "bindings.json"
            bindings_path.write_text(json.dumps({
                "numerator": {"$ref": "evaluate", "path": ["numerator"]},
                "denominator": {"$ref": "evaluate", "path": ["denominator"]},
                "canonical": {"$ref": "evaluate", "path": ["canonical"]},
            }), encoding="utf-8")

            output = StringIO()
            with redirect_stdout(output):
                result_code = origin_main.main([
                    "--root", str(root), "agents", "execute",
                    "arithmetic-helper", str(inputs_path), str(operations_path),
                    str(bindings_path),
                ])
            self.assertEqual(result_code, 0)
            lines = output.getvalue().splitlines()
            json_start = next(index for index, line in enumerate(lines) if line == "{")
            result = json.loads("\n".join(lines[json_start:]))
            self.assertEqual(result["status"], "succeeded")
            self.assertEqual(result["verification_status"], "passed")
            self.assertEqual(result["output"], {
                "numerator": 5, "denominator": 2, "canonical": "5/2",
            })


if __name__ == "__main__":
    unittest.main()
