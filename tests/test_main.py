import json
import tempfile
import unittest
from pathlib import Path

import main


class OriginBootstrapTests(unittest.TestCase):
    def test_setup_is_idempotent_and_computer_control_starts_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = main.setup(root)
            second = main.setup(root)
            config = json.loads((root / "config/origin.json").read_text(encoding="utf-8"))
            self.assertTrue(first)
            self.assertEqual(second, [])
            self.assertFalse(config["computer_control"]["enabled"])

    def test_import_registers_skill_as_pending_without_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "demo.md"
            source.write_text(
                "---\nid: demo-skill\nname: Демонстрационный навык\nversion: 1.0.0\n"
                "description: Проверка импорта\n---\n\n# Инструкция\nТолько декларативное описание.\n",
                encoding="utf-8",
            )
            record = main.import_skill(source, root)
            self.assertEqual(record["status"], "pending_review")
            self.assertTrue((root / record["stored_path"]).exists())
            self.assertEqual(main.list_skills(root)[0]["id"], "demo-skill")

    def test_invalid_skill_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "bad.md"
            source.write_text("# no front matter\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                main.import_skill(source, root)


if __name__ == "__main__":
    unittest.main()
