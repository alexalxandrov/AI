from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from origin.desktop import (
    CapabilityEntry,
    CapabilityStatus,
    CapabilityUnavailableError,
    DesktopAdapter,
    DesktopEnvironment,
    DesktopPlatform,
    DesktopSnapshot,
    MacOSAdapter,
    UIElementRef,
    WaylandAdapter,
    WindowBounds,
    WindowRef,
    X11Adapter,
    create_desktop_adapter,
    detect_desktop_environment,
)


def environment(platform_id: DesktopPlatform, *, session_id="session-test", desktop="test-de"):
    if platform_id is DesktopPlatform.LINUX_X11:
        return DesktopEnvironment(
            platform_id=platform_id, host="linux", distribution_id="kali",
            desktop_environment=desktop, session_type="x11",
            session_id=session_id, graphical_session_detected=True,
            display_server="X11", compositor=desktop,
        )
    if platform_id is DesktopPlatform.LINUX_WAYLAND:
        return DesktopEnvironment(
            platform_id=platform_id, host="linux", distribution_id="kali",
            desktop_environment=desktop, session_type="wayland",
            session_id=session_id, graphical_session_detected=True,
            display_server="Wayland", compositor=desktop,
            details={"session_bus_present": "true", "runtime_dir_present": "true"},
        )
    return DesktopEnvironment(
        platform_id=DesktopPlatform.MACOS, host="macos",
        distribution_id="unknown", desktop_environment="Aqua",
        session_type="native", session_id=session_id,
        graphical_session_detected=True, display_server="Quartz",
    )


def window(platform_id=DesktopPlatform.LINUX_X11, *, session="session-test", window_id="x11:123"):
    return WindowRef(
        window_id=window_id,
        platform_id=platform_id,
        session_id=session,
        application_id="org.example.App",
        process_id=1234,
        title="Тестовое окно",
        bounds=WindowBounds(10, 20, 800, 600, display_id="display-1"),
        focused=True,
        observed_at=datetime.now(timezone.utc),
        evidence_source="mock_provider",
    )


class FakeX11Provider:
    def __init__(self, status=CapabilityStatus.AVAILABLE, windows=None, explanation="mock X11 provider"):
        self.status = status
        self.windows = tuple(windows or (window(),))
        self.explanation = explanation
        self.probe_count = 0
        self.list_count = 0

    def probe(self):
        self.probe_count += 1
        return self.status, self.explanation

    def list_windows(self, environment, *, limit):
        self.list_count += 1
        return self.windows[:limit]


class FakeMacProvider:
    def __init__(
        self,
        *,
        status=CapabilityStatus.AVAILABLE,
        windows=None,
        accessibility=False,
        screen_capture=False,
    ):
        self.status = status
        self.windows = tuple(windows or (
            window(DesktopPlatform.MACOS, window_id="cg:42"),
        ))
        self.accessibility = accessibility
        self.screen_capture = screen_capture
        self.probe_calls = 0
        self.list_calls = 0
        self.permission_checks = 0

    def probe(self):
        self.probe_calls += 1
        return self.status, "mock Quartz provider"

    def accessibility_trusted(self):
        self.permission_checks += 1
        return self.accessibility

    def screen_capture_allowed(self):
        self.permission_checks += 1
        return self.screen_capture

    def list_windows(self, environment, *, limit):
        self.list_calls += 1
        # Adapt fixture WindowRefs to the exact platform/session used by this adapter.
        result = []
        for item in self.windows[:limit]:
            result.append(WindowRef(
                window_id=item.window_id,
                platform_id=environment.platform_id,
                session_id=environment.session_id,
                application_id=item.application_id,
                process_id=item.process_id,
                title=item.title,
                bounds=item.bounds,
                focused=item.focused,
                observed_at=item.observed_at,
                evidence_source="mock_quartz",
            ))
        return tuple(result)


class DesktopDetectionTests(unittest.TestCase):
    def test_detects_kali_x11_with_xdg_session_type_priority(self):
        with tempfile.TemporaryDirectory() as directory:
            release = Path(directory) / "os-release"
            release.write_text('ID=kali\nPRETTY_NAME="Kali GNU/Linux Rolling"\n', encoding="utf-8")
            detected = detect_desktop_environment(
                {
                    "XDG_SESSION_TYPE": "x11",
                    "XDG_CURRENT_DESKTOP": "XFCE",
                    "DISPLAY": ":0",
                    "WAYLAND_DISPLAY": "wayland-0",
                    "XDG_SESSION_ID": "4",
                },
                os_release_path=release,
                system="linux",
            )
        self.assertEqual(detected.platform_id, DesktopPlatform.LINUX_X11)
        self.assertEqual(detected.distribution_id, "kali")
        self.assertEqual(detected.desktop_environment, "XFCE")
        self.assertEqual(detected.session_id, "4")
        self.assertTrue(detected.graphical_session_detected)

    def test_detects_wayland_even_when_xwayland_display_is_present(self):
        detected = detect_desktop_environment(
            {
                "XDG_SESSION_TYPE": "wayland",
                "XDG_CURRENT_DESKTOP": "GNOME",
                "WAYLAND_DISPLAY": "wayland-0",
                "DISPLAY": ":0",
                "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus",
            },
            system="linux",
        )
        self.assertEqual(detected.platform_id, DesktopPlatform.LINUX_WAYLAND)
        self.assertEqual(detected.session_type, "wayland")
        self.assertTrue(detected.graphical_session_detected)

    def test_declared_tty_session_is_not_inferred_as_x11_from_display(self):
        detected = detect_desktop_environment(
            {"XDG_SESSION_TYPE": "tty", "DISPLAY": ":0"},
            system="linux",
        )
        self.assertEqual(detected.platform_id, DesktopPlatform.UNSUPPORTED)
        self.assertFalse(detected.graphical_session_detected)

    def test_detects_macos_native_session(self):
        detected = detect_desktop_environment({}, system="darwin")
        self.assertEqual(detected.platform_id, DesktopPlatform.MACOS)
        self.assertEqual(detected.display_server, "Quartz")
        self.assertTrue(detected.graphical_session_detected)


class X11AdapterTests(unittest.TestCase):
    def setUp(self):
        self.env = environment(DesktopPlatform.LINUX_X11)

    def test_x11_reports_available_window_list_when_provider_probes_successfully(self):
        provider = FakeX11Provider()
        adapter = X11Adapter(self.env, provider=provider)
        report = adapter.capability_report()
        self.assertEqual(report.platform_id, DesktopPlatform.LINUX_X11)
        self.assertEqual(report.get("desktop.window_list").status, CapabilityStatus.AVAILABLE)
        self.assertEqual(report.get("desktop.accessibility_tree").status, CapabilityStatus.UNSUPPORTED)
        self.assertEqual(report.get("desktop.screen_capture").status, CapabilityStatus.UNSUPPORTED)
        self.assertEqual(report.get("desktop.pointer_click").status, CapabilityStatus.DISABLED_BY_POLICY)
        self.assertEqual(provider.probe_count, 1)

    def test_x11_snapshot_contains_provider_windows_and_no_mutating_actions(self):
        provider = FakeX11Provider()
        adapter = X11Adapter(self.env, provider=provider)
        snapshot = adapter.observe_desktop()
        self.assertEqual(len(snapshot.windows), 1)
        self.assertEqual(snapshot.active_window_id, "x11:123")
        self.assertEqual(snapshot.windows[0].title, "Тестовое окно")
        self.assertEqual(provider.list_count, 1)
        with self.assertRaisesRegex(CapabilityUnavailableError, "disabled by policy"):
            adapter.perform_action("click", x=10, y=20)

    def test_x11_unavailable_display_connection_fails_closed(self):
        provider = FakeX11Provider(
            status=CapabilityStatus.TEMPORARILY_UNAVAILABLE,
            explanation="X server refused the connection",
        )
        adapter = X11Adapter(self.env, provider=provider)
        report = adapter.capability_report()
        self.assertEqual(report.get("desktop.window_list").status, CapabilityStatus.TEMPORARILY_UNAVAILABLE)
        with self.assertRaisesRegex(CapabilityUnavailableError, "temporarily_unavailable"):
            adapter.observe_desktop()

    def test_x11_rejects_environment_for_wrong_platform(self):
        with self.assertRaisesRegex(ValueError, "requires a Linux/X11"):
            X11Adapter(environment(DesktopPlatform.MACOS), provider=FakeX11Provider())


class WaylandAdapterTests(unittest.TestCase):
    def setUp(self):
        self.env = environment(DesktopPlatform.LINUX_WAYLAND)

    def test_wayland_reports_consent_requirement_without_requesting_portal(self):
        calls = {"count": 0}

        def portal_probe(environment):
            calls["count"] += 1
            return CapabilityStatus.PERMISSION_REQUIRED, "User consent is required."

        adapter = WaylandAdapter(self.env, portal_probe=portal_probe)
        report = adapter.capability_report()
        self.assertEqual(report.get("desktop.window_list").status, CapabilityStatus.UNSUPPORTED)
        self.assertEqual(report.get("desktop.screen_capture").status, CapabilityStatus.PERMISSION_REQUIRED)
        self.assertEqual(report.get("desktop.remote_desktop").status, CapabilityStatus.PERMISSION_REQUIRED)
        self.assertEqual(calls["count"], 1)
        with self.assertRaisesRegex(CapabilityUnavailableError, "did not request"):
            adapter.observe_desktop()
        # Observation does not repeat the passive probe or issue a portal Request.
        self.assertEqual(calls["count"], 1)

    def test_wayland_does_not_assume_portal_when_session_bus_is_absent(self):
        env = DesktopEnvironment(
            platform_id=DesktopPlatform.LINUX_WAYLAND, host="linux",
            distribution_id="kali", desktop_environment="XFCE", session_type="wayland",
            session_id="no-bus", graphical_session_detected=True, display_server="Wayland",
            details={"session_bus_present": "false"},
        )
        adapter = WaylandAdapter(env)
        report = adapter.capability_report()
        self.assertEqual(report.get("desktop.screen_capture").status, CapabilityStatus.TEMPORARILY_UNAVAILABLE)
        self.assertIn("no portal request", report.get("desktop.screen_capture").explanation)

    def test_wayland_has_no_input_or_window_mutation_capability(self):
        adapter = WaylandAdapter(self.env, portal_probe=lambda _env: (
            CapabilityStatus.PERMISSION_REQUIRED, "consent required",
        ))
        report = adapter.capability_report()
        for capability_id in ("desktop.pointer_click", "desktop.keyboard_input", "desktop.text_entry", "desktop.window_focus"):
            self.assertEqual(report.get(capability_id).status, CapabilityStatus.DISABLED_BY_POLICY)


class MacOSAdapterTests(unittest.TestCase):
    def setUp(self):
        self.env = environment(DesktopPlatform.MACOS)

    def test_macos_reports_permission_required_without_triggering_tcc_prompts(self):
        provider = FakeMacProvider(accessibility=False, screen_capture=False)
        adapter = MacOSAdapter(self.env, provider=provider)
        report = adapter.capability_report()
        self.assertEqual(report.get("desktop.window_list").status, CapabilityStatus.DEGRADED)
        self.assertEqual(report.get("desktop.accessibility_tree").status, CapabilityStatus.PERMISSION_REQUIRED)
        self.assertEqual(report.get("desktop.screen_capture").status, CapabilityStatus.PERMISSION_REQUIRED)
        self.assertEqual(provider.permission_checks, 2)
        self.assertFalse(hasattr(provider, "request_permission"))

    def test_macos_read_only_window_snapshot_uses_quartz_provider(self):
        provider = FakeMacProvider()
        adapter = MacOSAdapter(self.env, provider=provider)
        snapshot = adapter.observe_desktop()
        self.assertEqual(snapshot.platform_id, DesktopPlatform.MACOS)
        self.assertEqual(snapshot.windows[0].window_id, "cg:42")
        self.assertEqual(provider.list_calls, 1)


    def test_macos_window_metadata_is_degraded_if_screen_recording_preflight_is_false(self):
        provider = FakeMacProvider(accessibility=True, screen_capture=False)
        adapter = MacOSAdapter(self.env, provider=provider)
        capability = adapter.capability_report().get("desktop.window_list")
        self.assertEqual(capability.status, CapabilityStatus.DEGRADED)
        self.assertIn("may be incomplete", capability.explanation)
        snapshot = adapter.observe_desktop()
        self.assertEqual(snapshot.windows[0].window_id, "cg:42")

    def test_macos_permission_grants_do_not_claim_unimplemented_capture_or_ax_tree(self):
        provider = FakeMacProvider(accessibility=True, screen_capture=True)
        report = MacOSAdapter(self.env, provider=provider).capability_report()
        self.assertEqual(report.get("desktop.accessibility_tree").status, CapabilityStatus.UNSUPPORTED)
        self.assertEqual(report.get("desktop.screen_capture").status, CapabilityStatus.UNSUPPORTED)


class DesktopModelTests(unittest.TestCase):
    def test_snapshot_rejects_window_from_another_session(self):
        other = window(session="different-session")
        with self.assertRaisesRegex(ValueError, "snapshot platform and session"):
            DesktopSnapshot(
                platform_id=DesktopPlatform.LINUX_X11,
                session_id="session-test",
                observed_at=datetime.now(timezone.utc),
                windows=(other,),
            )

    def test_window_bounds_require_finite_positive_scale(self):
        with self.assertRaisesRegex(ValueError, "finite number"):
            WindowBounds(float("nan"), 0, 100, 100)
        with self.assertRaisesRegex(ValueError, "scale_factor"):
            WindowBounds(0, 0, 100, 100, scale_factor=0)

    def test_snapshot_active_window_must_reference_an_observed_window(self):
        with self.assertRaisesRegex(ValueError, "active_window_id"):
            DesktopSnapshot(
                platform_id=DesktopPlatform.LINUX_X11,
                session_id="session-test",
                observed_at=datetime.now(timezone.utc),
                windows=(window(),),
                active_window_id="x11:missing",
            )

    def test_all_action_capabilities_are_disabled_by_policy(self):
        report = X11Adapter(self.setUp_env(), provider=FakeX11Provider()).capability_report()
        for capability_id in ("desktop.pointer_click", "desktop.keyboard_input", "desktop.text_entry", "desktop.window_focus"):
            item = report.get(capability_id)
            self.assertEqual(item.status, CapabilityStatus.DISABLED_BY_POLICY)
            self.assertFalse(item.read_only)

    @staticmethod
    def setUp_env():
        return environment(DesktopPlatform.LINUX_X11)


class DesktopFactoryTests(unittest.TestCase):
    def test_factory_selects_x11_wayland_macos_and_unsupported_adapters(self):
        x11 = create_desktop_adapter(
            {"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"},
            system="linux", x11_provider=FakeX11Provider(),
        )
        wayland = create_desktop_adapter(
            {"XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-0"},
            system="linux",
            wayland_portal_probe=lambda _env: (CapabilityStatus.UNSUPPORTED, "not installed"),
        )
        mac = create_desktop_adapter({}, system="darwin", mac_provider=FakeMacProvider())
        unsupported = create_desktop_adapter({}, system="win32")
        self.assertIsInstance(x11, X11Adapter)
        self.assertIsInstance(wayland, WaylandAdapter)
        self.assertIsInstance(mac, MacOSAdapter)
        self.assertEqual(unsupported.environment.platform_id, DesktopPlatform.UNSUPPORTED)

    def test_adapter_environment_detection_does_not_require_x11_python_package(self):
        adapter = create_desktop_adapter(
            {"XDG_SESSION_TYPE": "x11", "DISPLAY": ":77"},
            system="linux",
            x11_provider=FakeX11Provider(CapabilityStatus.UNSUPPORTED, explanation="python-xlib absent"),
        )
        report = adapter.capability_report()
        self.assertEqual(report.get("desktop.window_list").status, CapabilityStatus.UNSUPPORTED)


if __name__ == "__main__":
    unittest.main()
