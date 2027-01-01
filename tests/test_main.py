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

    def test_platform_targets_are_configured_but_control_stays_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            main.setup(root)
            config = json.loads((root / "config/origin.json").read_text(encoding="utf-8"))
            control = config["computer_control"]
            self.assertEqual(
                set(control["target_platforms"]),
                {"linux_x11", "linux_wayland", "macos"},
            )
            self.assertFalse(control["enabled"])
            self.assertTrue(all(value == "read_only_v0" for value in control["adapter_status"].values()))

    def test_legacy_config_is_migrated_without_overwriting_user_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config").mkdir()
            (root / "config/origin.json").write_text(
                json.dumps({
                    "schema_version": 2,
                    "computer_control": {"enabled": False, "mode": "observe"},
                    "custom_setting": "preserve-me",
                }),
                encoding="utf-8",
            )
            main.setup(root)
            config = json.loads((root / "config/origin.json").read_text(encoding="utf-8"))
            self.assertEqual(config["schema_version"], 3)
            self.assertEqual(config["custom_setting"], "preserve-me")
            self.assertEqual(
                set(config["computer_control"]["target_platforms"]),
                {"linux_x11", "linux_wayland", "macos"},
            )
            self.assertFalse(config["computer_control"]["enabled"])

    def test_detects_kali_x11_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            release = Path(tmp) / "os-release"
            release.write_text(
                'NAME="Kali GNU/Linux"\nID=kali\nPRETTY_NAME="Kali GNU/Linux Rolling"\n',
                encoding="utf-8",
            )
            info = main.detect_host_environment(
                environ={
                    "XDG_SESSION_TYPE": "x11",
                    "XDG_CURRENT_DESKTOP": "XFCE",
                    "DISPLAY": ":0",
                },
                os_release_path=release,
                system="linux",
            )
            self.assertTrue(info["is_kali_linux"])
            self.assertEqual(info["distribution_id"], "kali")
            self.assertEqual(info["session_type"], "x11")
            self.assertEqual(info["desktop_environment"], "XFCE")
            self.assertTrue(info["graphical_session_detected"])

    def test_wayland_session_wins_over_xwayland_display_variable(self):
        with tempfile.TemporaryDirectory() as tmp:
            release = Path(tmp) / "os-release"
            release.write_text("ID=kali\n", encoding="utf-8")
            info = main.detect_host_environment(
                environ={
                    "XDG_SESSION_TYPE": "wayland",
                    "XDG_CURRENT_DESKTOP": "GNOME",
                    "WAYLAND_DISPLAY": "wayland-0",
                    "DISPLAY": ":0",
                },
                os_release_path=release,
                system="linux",
            )
            self.assertEqual(info["session_type"], "wayland")
            self.assertTrue(info["graphical_session_detected"])

    def test_tty_session_is_not_misclassified_from_forwarded_display(self):
        info = main.detect_host_environment(
            environ={
                "XDG_SESSION_TYPE": "tty",
                "DISPLAY": ":10",
                "XDG_CURRENT_DESKTOP": "unknown",
            },
            system="linux",
        )
        self.assertEqual(info["session_type"], "headless_or_unknown")
        self.assertFalse(info["graphical_session_detected"])

    def test_detects_macos_without_linux_os_release(self):
        info = main.detect_host_environment(environ={}, system="darwin")
        self.assertEqual(info["host"], "macos")
        self.assertFalse(info["is_kali_linux"])
        self.assertEqual(info["session_type"], "headless_or_unknown")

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
