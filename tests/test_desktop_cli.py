from __future__ import annotations
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
import main

class DesktopCLITests(unittest.TestCase):
    def test_desktop_status_and_observe_are_explicit_subcommands(self):
        parser = main.build_parser()
        self.assertEqual(parser.parse_args(["desktop","status"]).desktop_command, "status")
        self.assertEqual(parser.parse_args(["desktop","observe"]).desktop_command, "observe")

    def test_status_reports_read_only_capabilities_without_setup(self):
        with tempfile.TemporaryDirectory() as temp:
            output = io.StringIO()
            with redirect_stdout(output):
                code = main.main(["--root", temp, "desktop", "status"])
            result = json.loads(output.getvalue())
            self.assertEqual(code, 0)
            self.assertTrue(result["read_only"])
            self.assertFalse(result["actions_enabled"])
            self.assertIn("capabilities", result)
            self.assertFalse((Path(temp) / "config.json").exists())

if __name__ == "__main__":
    unittest.main()
