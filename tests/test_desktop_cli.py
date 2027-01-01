from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from unittest.mock import patch

import main as origin_main
from origin.desktop import (
    CapabilityStatus,
    DesktopEnvironment,
    DesktopPlatform,
    MacOSAdapter,
    UnsupportedDesktopAdapter,
    WindowBounds,
    WindowRef,
    X11Adapter,
)


class FakeX11Provider:
    def probe(self):
        return CapabilityStatus.AVAILABLE, "fake test display"

    def list_windows(self, environment, *, limit):
        return (
            WindowRef(
                window_id="x11:abc",
                platform_id=environment.platform_id,
                session_id=environment.session_id,
                application_id="org.example.Terminal",
                process_id=99,
                title="Тестовое окно",
                bounds=WindowBounds(0, 0, 640, 480),
                focused=True,
                observed_at=datetime.now(timezone.utc),
                evidence_source="test_provider",
            ),
        )[:limit]


def x11_environment():
    return DesktopEnvironment(
        platform_id=DesktopPlatform.LINUX_X11,
        host="linux",
        distribution_id="kali",
        desktop_environment="XFCE",
        session_type="x11",
        session_id="cli-session",
        graphical_session_detected=True,
        display_server="X11",
        compositor="XFCE",
    )


class DesktopCliTests(unittest.TestCase):
    def test_desktop_capabilities_command_emits_structured_read_only_report(self):
        adapter = X11Adapter(x11_environment(), provider=FakeX11Provider())
        output = io.StringIO()
        with patch("main.create_desktop_adapter", return_value=adapter):
            with redirect_stdout(output):
                result = origin_main.main(["desktop", "capabilities"])
        self.assertEqual(result, 0)
        report = json.loads(output.getvalue())
        self.assertEqual(report["platform_id"], "linux_x11")
        capability_map = {item["capability_id"]: item for item in report["capabilities"]}
        self.assertEqual(capability_map["desktop.window_list"]["status"], "available")
        self.assertEqual(capability_map["desktop.pointer_click"]["status"], "disabled_by_policy")
        self.assertFalse(capability_map["desktop.pointer_click"]["read_only"])

    def test_desktop_observe_command_emits_only_window_metadata_snapshot(self):
        adapter = X11Adapter(x11_environment(), provider=FakeX11Provider())
        output = io.StringIO()
        with patch("main.create_desktop_adapter", return_value=adapter):
            with redirect_stdout(output):
                result = origin_main.main(["desktop", "observe"])
        self.assertEqual(result, 0)
        snapshot = json.loads(output.getvalue())
        self.assertEqual(snapshot["platform_id"], "linux_x11")
        self.assertEqual(len(snapshot["windows"]), 1)
        self.assertEqual(snapshot["windows"][0]["title"], "Тестовое окно")
        self.assertIsNone(snapshot["capture_reference"])

    def test_desktop_observe_returns_nonzero_when_capability_is_unavailable(self):
        env = DesktopEnvironment(
            platform_id=DesktopPlatform.UNSUPPORTED,
            host="unsupported",
            distribution_id="unknown",
            desktop_environment="unknown",
            session_type="headless_or_unknown",
            session_id="unsupported-session",
            graphical_session_detected=False,
        )
        adapter = UnsupportedDesktopAdapter(env)
        error = io.StringIO()
        with patch("main.create_desktop_adapter", return_value=adapter):
            with redirect_stderr(error):
                result = origin_main.main(["desktop", "observe"])
        self.assertEqual(result, 2)
        self.assertIn("desktop.window_list is unsupported", error.getvalue())


if __name__ == "__main__":
    unittest.main()
