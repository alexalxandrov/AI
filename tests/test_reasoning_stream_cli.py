from __future__ import annotations

import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import main as origin_main


class ReasoningStreamCliTests(unittest.TestCase):
    def test_reason_and_trace_cli_use_shared_renderer(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            request = root / "request.json"
            request.write_text(json.dumps({
                "title": "Проверка CLI",
                "operations": [{
                    "node_id": "sum", "capability": "math.evaluate",
                    "arguments": {"expression": "2+2"},
                }],
            }, ensure_ascii=False), encoding="utf-8")

            reason_output = io.StringIO()
            with redirect_stdout(reason_output):
                result = origin_main.main(["--root", str(root), "reason", str(request)])
            self.assertEqual(result, 0)
            rendered = reason_output.getvalue()
            self.assertIn("[ЗАДАЧА]", rendered)
            self.assertIn("[РЕЗУЛЬТАТ]", rendered)
            self.assertIn("механизм=math.evaluate v0.1.0", rendered)
            self.assertIn("проверка=ПРОВЕРЕНО", rendered)
            self.assertIn("ГРАФ", rendered)
            match = re.search(r"Задача (task_[a-f0-9]{32}): succeeded", rendered)
            self.assertIsNotNone(match)

            trace_output = io.StringIO()
            with redirect_stdout(trace_output):
                trace_result = origin_main.main([
                    "--root", str(root), "trace", match.group(1), "--details",
                ])
            self.assertEqual(trace_result, 0)
            trace = trace_output.getvalue()
            self.assertIn("ЖУРНАЛ СОБЫТИЙ", trace)
            self.assertIn("PROVENANCE", trace)
            self.assertIn("метод=origin.math.evaluate_expression", trace)


if __name__ == "__main__":
    unittest.main()
