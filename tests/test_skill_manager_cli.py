from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import main as origin_main


def cli_markdown(version="1.0.0"):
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
        f"version: {version}",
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



    def test_cli_import_preserves_multiple_immutable_versions_of_same_skill_id(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "skill-v1.md"
            second = root / "skill-v2.md"
            first.write_text(cli_markdown("1.0.0"), encoding="utf-8")
            second.write_text(cli_markdown("2.0.0"), encoding="utf-8")

            for source in (first, second):
                with redirect_stdout(io.StringIO()):
                    code = origin_main.main([
                        "--root", str(root), "skills", "import", str(source),
                    ])
                self.assertEqual(code, 0)

            registry = json.loads((root / "skills" / "registry.json").read_text(encoding="utf-8"))
            self.assertEqual([(item["id"], item["version"]) for item in registry], [
                ("cli-math", "1.0.0"), ("cli-math", "2.0.0"),
            ])

            ambiguous = io.StringIO()
            with redirect_stderr(ambiguous):
                code = origin_main.main([
                    "--root", str(root), "skills", "analyze", "cli-math",
                ])
            self.assertEqual(code, 2)
            self.assertIn("несколько версий", ambiguous.getvalue())

            selected = io.StringIO()
            with redirect_stdout(selected):
                code = origin_main.main([
                    "--root", str(root), "skills", "analyze", "cli-math",
                    "--version", "2.0.0",
                ])
            self.assertEqual(code, 0)
            report = json.loads(selected.getvalue())
            self.assertEqual(report["version"], "2.0.0")



    def test_cli_validate_reports_complete_skill_as_valid_without_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "complete-skill.md"
            source.write_text(cli_markdown(), encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                code = origin_main.main([
                    "--root", str(root), "skills", "validate", str(source),
                ])
            self.assertEqual(code, 0)
            report = json.loads(output.getvalue())
            self.assertEqual(report["missing_required_sections"], [])
            self.assertEqual(report["skill_id"], "cli-math")
            self.assertEqual(report["version"], "1.0.0")
            self.assertTrue(report["untrusted_content"])
            self.assertFalse(report["executed_content"])

    def test_cli_validate_reports_missing_required_sections_without_executing_content(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "incomplete-skill.md"
            source.write_text(
                cli_markdown().replace("## Verification\nИспользовать результат capability verifier.\n", ""),
                encoding="utf-8",
            )
            output = io.StringIO()
            with redirect_stdout(output):
                code = origin_main.main([
                    "--root", str(root), "skills", "validate", str(source),
                ])
            self.assertEqual(code, 1)
            report = json.loads(output.getvalue())
            self.assertIn("Verification", report["missing_required_sections"])
            self.assertTrue(report["untrusted_content"])
            self.assertFalse(report["executed_content"])

if __name__ == "__main__":
    unittest.main()
