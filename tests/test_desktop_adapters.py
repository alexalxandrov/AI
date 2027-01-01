from __future__ import annotations
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from origin.desktop import (CapabilityStatus, DesktopEnvironment, KaliWaylandAdapter,
    KaliX11Adapter, MacOSAPIBridge, MacOSAdapter, UnsupportedDesktopAdapter,
    create_desktop_adapter, detect_desktop_environment)

def env(*, host="linux", distro="kali", session="x11", display=":0",
        wayland=None, graphical=True, bus=False):
    return DesktopEnvironment(host, distro, "Kali GNU/Linux Rolling", "Xfce", session,
        graphical, host == "linux" and distro == "kali", display, wayland, None, bus)

class Property:
    def __init__(self, value): self.value = value

class FakeWindow:
    id = 42
    def get_attributes(self): return SimpleNamespace(map_state=2)
    def get_geometry(self): return SimpleNamespace(x=12, y=34, width=800, height=600)
    def get_wm_name(self): return "Terminal"
    def get_wm_class(self): return ("terminal", "XTerm")
    def get_full_property(self, atom, property_type): return Property([321])

class FakeRoot:
    def __init__(self): self.window = FakeWindow()
    def query_tree(self): return SimpleNamespace(children=[self.window])
    def get_full_property(self, atom, property_type): return Property([42])

class FakeDisplay:
    def __init__(self): self.root = FakeRoot(); self.closed = False
    def screen(self): return SimpleNamespace(root=self.root)
    def intern_atom(self, name): return name
    def close(self): self.closed = True

class DesktopDetectionTests(unittest.TestCase):
    def test_xdg_session_type_outranks_display_under_xwayland(self):
        with tempfile.TemporaryDirectory() as temp:
            release = Path(temp) / "os-release"
            release.write_text('ID=kali\nPRETTY_NAME="Kali GNU/Linux Rolling"\n', encoding="utf-8")
            detected = detect_desktop_environment(
                {"XDG_SESSION_TYPE":"wayland","DISPLAY":":0","WAYLAND_DISPLAY":"wayland-0",
                 "XDG_CURRENT_DESKTOP":"KDE","DBUS_SESSION_BUS_ADDRESS":"unix:path=/run/user/1/bus"},
                release, "linux")
        self.assertEqual(detected.session_type, "wayland")
        self.assertTrue(detected.graphical_session_detected)
        self.assertTrue(detected.is_kali_linux)
        self.assertTrue(detected.session_bus_available)
        self.assertEqual(detected.desktop_environment, "KDE")

    def test_tty_is_not_inferred_as_x11_from_display(self):
        with tempfile.TemporaryDirectory() as temp:
            release = Path(temp) / "os-release"
            release.write_text("ID=kali\n", encoding="utf-8")
            detected = detect_desktop_environment({"XDG_SESSION_TYPE":"tty","DISPLAY":":0"}, release, "linux")
        self.assertEqual(detected.session_type, "headless_or_unknown")
        self.assertFalse(detected.graphical_session_detected)

    def test_factory_limits_linux_adapters_to_kali(self):
        detected = env(distro="debian")
        self.assertIsInstance(create_desktop_adapter(detected), UnsupportedDesktopAdapter)

    def test_factory_selects_x11_wayland_and_macos(self):
        self.assertIsInstance(create_desktop_adapter(env()), KaliX11Adapter)
        self.assertIsInstance(create_desktop_adapter(env(session="wayland", wayland="wayland-0", bus=True)), KaliWaylandAdapter)
        self.assertIsInstance(create_desktop_adapter(env(host="macos", distro="unknown", session="headless_or_unknown", display=None, graphical=False)), MacOSAdapter)

class X11ObserverTests(unittest.TestCase):
    def test_reads_visible_window_metadata_and_closes_display(self):
        display = FakeDisplay()
        adapter = KaliX11Adapter(env(), display_factory=lambda: display)
        snapshot = adapter.observe_desktop()
        self.assertEqual(snapshot.status, CapabilityStatus.AVAILABLE)
        self.assertEqual(len(snapshot.windows), 1)
        window = snapshot.windows[0]
        self.assertEqual(window.window_id, "0x2a")
        self.assertEqual(window.title, "Terminal")
        self.assertEqual(window.app_id, "XTerm")
        self.assertEqual(window.process_id, 321)
        self.assertTrue(window.focused)
        self.assertEqual(window.bounds.width, 800)
        self.assertEqual(snapshot.active_window_id, "0x2a")
        self.assertTrue(display.closed)
        report = adapter.capability_report().to_dict()
        self.assertTrue(report["read_only"])
        self.assertFalse(report["actions_enabled"])
        statuses = {x["capability_id"]:x["status"] for x in report["capabilities"]}
        self.assertEqual(statuses["pointer_input"], "disabled_by_policy")
        self.assertEqual(statuses["screen_capture"], "disabled_by_policy")

    def test_missing_display_does_not_connect(self):
        connected = []
        adapter = KaliX11Adapter(env(display=None, graphical=False), display_factory=lambda: connected.append(True))
        self.assertEqual(adapter.observe_desktop().status, CapabilityStatus.TEMPORARILY_UNAVAILABLE)
        self.assertEqual(connected, [])

    def test_x11_access_error_is_permission_denied(self):
        class AccessError(Exception): pass
        def fail(): raise AccessError()
        adapter = KaliX11Adapter(env(), display_factory=fail)
        self.assertEqual(adapter.observe_desktop().status, CapabilityStatus.PERMISSION_DENIED)

    def test_missing_optional_xlib_is_unsupported(self):
        adapter = KaliX11Adapter(env(), xlib_probe=lambda: False)
        capability = next(x for x in adapter.capability_report().capabilities if x.capability_id == "window_list")
        self.assertEqual(capability.status, CapabilityStatus.UNSUPPORTED)

class WaylandObserverTests(unittest.TestCase):
    def test_wayland_reports_consent_without_opening_portal(self):
        adapter = KaliWaylandAdapter(env(session="wayland", wayland="wayland-0", bus=True))
        report = {x.capability_id:x.status for x in adapter.capability_report().capabilities}
        self.assertEqual(report["screen_cast"], CapabilityStatus.PERMISSION_REQUIRED)
        self.assertEqual(report["window_list"], CapabilityStatus.UNSUPPORTED)
        self.assertEqual(report["remote_desktop"], CapabilityStatus.DISABLED_BY_POLICY)
        snapshot = adapter.observe_desktop()
        self.assertEqual(snapshot.status, CapabilityStatus.PERMISSION_REQUIRED)
        self.assertEqual(snapshot.windows, ())
        self.assertIn("does not open", snapshot.message)

    def test_wayland_without_bus_is_temporarily_unavailable(self):
        adapter = KaliWaylandAdapter(env(session="wayland", wayland="wayland-0", bus=False))
        self.assertEqual(adapter.observe_desktop().status, CapabilityStatus.TEMPORARILY_UNAVAILABLE)

class MacOSObserverTests(unittest.TestCase):
    def test_permission_required_does_not_call_window_provider(self):
        calls = []
        api = MacOSAPIBridge(lambda:False, lambda:False, lambda:calls.append(True) or [])
        adapter = MacOSAdapter(env(host="macos", distro="unknown"), api)
        caps = {x.capability_id:x.status for x in adapter.capability_report().capabilities}
        self.assertEqual(caps["accessibility_trust"], CapabilityStatus.PERMISSION_REQUIRED)
        self.assertEqual(caps["screen_recording_permission"], CapabilityStatus.PERMISSION_REQUIRED)
        self.assertEqual(caps["window_list"], CapabilityStatus.PERMISSION_REQUIRED)
        self.assertEqual(adapter.observe_desktop().status, CapabilityStatus.PERMISSION_REQUIRED)
        self.assertEqual(calls, [])

    def test_reads_metadata_after_nonprompting_preflight(self):
        api = MacOSAPIBridge(lambda:True, lambda:True, lambda:[{
            "window_id":17,"title":"Terminal","app_id":"Terminal","process_id":777,
            "bounds":{"X":10,"Y":20,"Width":640,"Height":480}}])
        snapshot = MacOSAdapter(env(host="macos", distro="unknown"), api).observe_desktop()
        self.assertEqual(snapshot.status, CapabilityStatus.AVAILABLE)
        self.assertEqual(snapshot.windows[0].window_id, "17")
        self.assertEqual(snapshot.windows[0].title, "Terminal")
        self.assertEqual(snapshot.windows[0].bounds.height, 480)
        self.assertIsNone(snapshot.active_window_id)
        self.assertFalse(snapshot.to_dict()["actions_enabled"])

    def test_missing_native_api_is_unsupported_and_actions_stay_disabled(self):
        adapter = MacOSAdapter(env(host="macos", distro="unknown"), MacOSAPIBridge(None,None,None))
        self.assertEqual(adapter.observe_desktop().status, CapabilityStatus.UNSUPPORTED)
        report = adapter.capability_report()
        for item in report.capabilities:
            if item.capability_id in {"pointer_input","keyboard_input","window_mutation"}:
                self.assertEqual(item.status, CapabilityStatus.DISABLED_BY_POLICY)

if __name__ == "__main__":
    unittest.main()
