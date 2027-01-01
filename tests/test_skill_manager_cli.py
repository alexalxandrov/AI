from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import main as origin_main


def cli_markdown():
    sections = [
        ("Purpose", "Точное вычисление."),
        ("Scope / Out of scope", "Только типизированная арифметика."),
        ("Inputs", "Поле expression: string."),
        ("Outputs", "Числитель, знаменатель и каноническая запись."),
        ("Preconditions", "Проверенный вход."),
        ("Knowledge / Rules", "Использовать рациональную арифметику."),
        ("Procedure", "Вызвать math.evaluate."),
        ("Verification", "Использовать результат capability verifier."),
        ("Constraints", "Не исполнять код."),
        ("Examples", "2+2 -> 4."),
        ("Tests", "Декларативный пример. Никакие команды не запускаются."),
        ("Provenance requirements", "Хранить input/result hashes."),
    ]
    lines = [
        "---",
        "id: cli-math",
        "name: CLI math skill",
        "version: 1.0.0",
        "description: CLI end-to-end Skill lifecycle test.",
        'requested_capabilities: ["math.evaluate"]',
        "---",
    ]
    for title, body in sections:
        lines.extend([f"## {title}", body])
    return "\n".join(lines) + "\n"


class SkillManagerCliTests(unittest.TestCase):
    def test_cli_import_analyze_propose_build_test_approve_activate_and_list(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "cli-math.md"
            source.write_text(cli_markdown(), encoding="utf-8")

            imported = io.StringIO()
            with redirect_stdout(imported):
                code = origin_main.main([
                    "--root", str(root), "skills", "import", str(source),
                ])
            self.assertEqual(code, 0)
            self.assertIn("pending_review", imported.getvalue())

            for command in (
                ["analyze", "cli-math"],
                ["propose", "cli-math"],
                ["build-candidate", "cli-math"],
                ["test", "cli-math"],
                ["approve", "cli-math", "--approved-by", "cli-reviewer", "--note", "Проверено."],
                ["activate", "cli-math", "--activated-by", "cli-operator"],
            ):
                output = io.StringIO()
                with redirect_stdout(output):
                    code = origin_main.main(["--root", str(root), "skills", *command])
                self.assertEqual(code, 0, msg=f"Command failed: {command}; output={output.getvalue()}")

            listed = io.StringIO()
            with redirect_stdout(listed):
                code = origin_main.main(["--root", str(root), "skills", "list"])
            self.assertEqual(code, 0)
            self.assertIn("cli-math | CLI math skill | 1.0.0 | active", listed.getvalue())

            registry = json.loads((root / "skills" / "registry.json").read_text(encoding="utf-8"))
            self.assertEqual(registry[0]["status"], "active")
            self.assertTrue((root / registry[0]["manifest_path"]).is_file())


if __name__ == "__main__":
    unittest.main()
