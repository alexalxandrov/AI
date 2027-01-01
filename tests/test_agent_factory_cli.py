from __future__ import annotations

import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import main as origin_main

def cli_spec():
    return {
        "format_version": "1.0.0",
        "agent_id": "arithmetic-helper",
        "name": "Агент точной арифметики",
        "version": "0.1.0",
        "description": "Декларативный тестовый агент.",
        "purpose": "Вычислять точные арифметические выражения.",
        "autonomy_level": "A0",
        "memory_policy": {"mode": "none", "max_bytes": 0, "retention_seconds": 0},
        "capabilities": [{
            "capability_id": "math.evaluate", "version": "0.1.0",
            "scope": ["typed_json_request"],
        }],
        "skill_refs": [],
        "input_contract": {"type": "object", "required": ["expression"],
                            "properties": {"expression": {"type": "string"}}},
        "output_contract": {"type": "object", "required": ["numerator", "denominator", "canonical"],\n                             "properties": {"numerator": {"type": "integer"}, "denominator": {"type": "integer"}, "canonical": {"type": "string"}}},
        "budgets": {"max_operations": 1, "max_input_bytes": 4096, "max_output_bytes": 4096},
    }


def cli_regression():
    suites = [
        {"suite_id": name, "passed": 1, "total": 1, "deterministic": 1, "success": True}
        for name in ("math", "equations", "logic", "deduction", "graph", "reasoning")
    ]
    return {"suite_count": 6, "passed_suites": 6, "success": True, "suites": suites}


class AgentFactoryCliTests(unittest.TestCase):
    def test_create_validate_approve_activate_and_list_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            spec_path = root / "agent.json"
            spec_path.write_text(json.dumps(cli_spec(), ensure_ascii=False), encoding="utf-8")

            output = io.StringIO()
            with redirect_stdout(output):
                create_code = origin_main.main([
                    "--root", str(root), "agents", "create", str(spec_path),
                ])
            self.assertEqual(create_code, 0)
            match = re.search(r"Кандидат: (candidate_[0-9a-f]{24})", output.getvalue())
            self.assertIsNotNone(match)
            candidate_id = match.group(1)

            with patch("origin.agents.factory.run_regression_suite", return_value=cli_regression()):
                validated = io.StringIO()
                with redirect_stdout(validated):
                    validate_code = origin_main.main([
                        "--root", str(root), "agents", "validate", candidate_id,
                    ])
            self.assertEqual(validate_code, 0)
            self.assertIn('"status": "tested"', validated.getvalue())

            with redirect_stdout(io.StringIO()):
                approved = origin_main.main([
                    "--root", str(root), "agents", "approve", candidate_id,
                    "--approved-by", "operator", "--note", "Проверено.",
                ])
            self.assertEqual(approved, 0)

            activated_output = io.StringIO()
            with redirect_stdout(activated_output):
                activated = origin_main.main([
                    "--root", str(root), "agents", "activate", candidate_id,
                    "--activated-by", "operator",
                ])
            self.assertEqual(activated, 0)
            self.assertIn("Активирован: arithmetic-helper v0.1.0", activated_output.getvalue())

            listed = io.StringIO()
            with redirect_stdout(listed):
                list_code = origin_main.main(["--root", str(root), "agents", "list"])
            self.assertEqual(list_code, 0)
            self.assertIn(candidate_id, listed.getvalue())
            self.assertIn("active", listed.getvalue())

            inputs_path = root / "inputs.json"
            inputs_path.write_text(json.dumps({"expression": "2+2"}), encoding="utf-8")
            operations_path = root / "operations.json"
            operations_path.write_text(json.dumps([{
                "node_id": "sum", "capability": "math.evaluate",
                "arguments": {"expression": {"$input": "expression"}},
            }]), encoding="utf-8")
            prepared = io.StringIO()
            with redirect_stdout(prepared):
                prepare_code = origin_main.main([
                    "--root", str(root), "agents", "prepare", "arithmetic-helper",
                    str(inputs_path), str(operations_path),
                ])
            self.assertEqual(prepare_code, 0)
            prepared_request = json.loads(prepared.getvalue())
            self.assertEqual(prepared_request["operations"][0]["arguments"]["expression"], "2+2")

            output_path = root / "output.json"
            output_path.write_text(json.dumps({
                "numerator": 4, "denominator": 1, "canonical": "4",
            }), encoding="utf-8")
            checked = io.StringIO()
            with redirect_stdout(checked):
                check_code = origin_main.main([
                    "--root", str(root), "agents", "check-output",
                    "arithmetic-helper", str(output_path),
                ])
            self.assertEqual(check_code, 0)
            self.assertIn('"valid": true', checked.getvalue())


if __name__ == "__main__":
    unittest.main()
