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

from tests.test_agent_factory import passed_regression, spec


class AgentFactoryCliTests(unittest.TestCase):
    def test_create_validate_approve_activate_and_list_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            spec_path = root / "agent.json"
            spec_path.write_text(json.dumps(spec(), ensure_ascii=False), encoding="utf-8")

            output = io.StringIO()
            with redirect_stdout(output):
                create_code = origin_main.main([
                    "--root", str(root), "agents", "create", str(spec_path),
                ])
            self.assertEqual(create_code, 0)
            match = re.search(r"Кандидат: (candidate_[0-9a-f]{24})", output.getvalue())
            self.assertIsNotNone(match)
            candidate_id = match.group(1)

            with patch("origin.agents.factory.run_regression_suite", return_value=passed_regression()):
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


if __name__ == "__main__":
    unittest.main()
