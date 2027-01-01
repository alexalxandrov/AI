from __future__ import annotations
import importlib.util
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from origin.desktop.detection import detect_desktop_environment
from origin.desktop.models import (CapabilityReport, CapabilityStatus, DesktopCapability,
    DesktopEnvironment, DesktopSnapshot, WindowBounds, WindowRef)

ADAPTER_VERSION = "0.1.0"
MAX_WINDOWS = 256
_INPUT_CAPS = ("pointer_input", "keyboard_input", "window_mutation")

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def _safe_text(value: Any, limit: int = 512) -> str:
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    if not isinstance(value, str):
        value = "" if value is None else str(value)
    return "".join(ch for ch in value if ch >= " " and ch != "\x7f")[:limit]

def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError, ModuleNotFoundError):
        return False

def _cap(name: str, status: CapabilityStatus, reason: str, *evidence: str) -> DesktopCapability:
    return DesktopCapability(name, status, reason, tuple(evidence))

def _disabled_actions() -> tuple[DesktopCapability, ...]:
    return tuple(_cap(name, CapabilityStatus.DISABLED_BY_POLICY,
        "Input and window mutation are not implemented in read-only observation v0.")
        for name in _INPUT_CAPS)

class ReadOnlyDesktopAdapter:
    adapter_id = "abstract"
    def __init__(self, environment: DesktopEnvironment) -> None:
        self.environment = environment
    def capability_report(self) -> CapabilityReport:
        raise NotImplementedError
    def observe_desktop(self) -> DesktopSnapshot:
        raise NotImplementedError

class UnsupportedDesktopAdapter(ReadOnlyDesktopAdapter):
    adapter_id = "unsupported"
    def __init__(self, environment: DesktopEnvironment, reason: str) -> None:
        super().__init__(environment)
        self.reason = reason
    def capability_report(self) -> CapabilityReport:
        caps = (_cap("window_list", CapabilityStatus.UNSUPPORTED, self.reason),
                _cap("accessibility_tree", CapabilityStatus.UNSUPPORTED, self.reason),
                _cap("screen_capture", CapabilityStatus.DISABLED_BY_POLICY, "Pixel capture is disabled in v0."),
                *_disabled_actions())
        return CapabilityReport(self.adapter_id, ADAPTER_VERSION, self.environment, caps,
            ("No matching platform adapter; no system settings or packages were changed.",))
    def observe_desktop(self) -> DesktopSnapshot:
        return DesktopSnapshot(self.adapter_id, CapabilityStatus.UNSUPPORTED, _now(), (), None,
            self.reason, ("read-only host/session detection",), ("No desktop APIs were called.",))

class KaliX11Adapter(ReadOnlyDesktopAdapter):
    adapter_id = "kali_linux_x11"
    def __init__(self, environment: DesktopEnvironment, *,
                 display_factory: Callable[[], Any] | None = None,
                 xlib_probe: Callable[[], bool] | None = None) -> None:
        super().__init__(environment)
        self._display_factory = display_factory
        self._xlib_probe = xlib_probe or (lambda: display_factory is not None or _has_module("Xlib"))
    def _window_status(self) -> tuple[CapabilityStatus, str]:
        if not self.environment.graphical_session_detected or not self.environment.display_name:
            return CapabilityStatus.TEMPORARILY_UNAVAILABLE, "No active X11 DISPLAY in this process session."
        if not self._xlib_probe():
            return CapabilityStatus.UNSUPPORTED, "Optional python-xlib is absent; ORIGIN will not install it automatically."
        return CapabilityStatus.AVAILABLE, "Read-only top-level X11 window metadata query is available."
    def capability_report(self) -> CapabilityReport:
        status, reason = self._window_status()
        caps = (_cap("window_list", status, reason, "XDG_SESSION_TYPE=x11",
                     f"DISPLAY={self.environment.display_name or 'unset'}"),
                _cap("accessibility_tree", CapabilityStatus.UNSUPPORTED, "AT-SPI traversal is not implemented in v0."),
                _cap("screen_capture", CapabilityStatus.DISABLED_BY_POLICY, "Pixel capture is disabled in v0."),
                *_disabled_actions())
        return CapabilityReport(self.adapter_id, ADAPTER_VERSION, self.environment, caps,
            ("Only visible top-level window metadata is read.", "No XTEST, screenshot, pointer or keyboard calls are made."))
    def _open_display(self) -> Any:
        if self._display_factory is not None:
            return self._display_factory()
        from Xlib.display import Display
        return Display(self.environment.display_name)
    @staticmethod
    def _scalar_property(window: Any, atom: int) -> int | None:
        try:
            prop = window.get_full_property(atom, 0)
            values = getattr(prop, "value", None)
            return int(values[0]) if values is not None and len(values) else None
        except (AttributeError, IndexError, TypeError, ValueError, OSError):
            return None
    def observe_desktop(self) -> DesktopSnapshot:
        status, reason = self._window_status()
        if status is not CapabilityStatus.AVAILABLE:
            return DesktopSnapshot(self.adapter_id, status, _now(), (), None, reason,
                ("XDG_SESSION_TYPE=x11",), ("No X11 connection was opened.",))
        display = None
        try:
            display = self._open_display()
            root = display.screen().root
            children = list(root.query_tree().children)
            active = self._scalar_property(root, display.intern_atom("_NET_ACTIVE_WINDOW"))
            pid_atom = display.intern_atom("_NET_WM_PID")
            windows: list[WindowRef] = []
            for win in children[:MAX_WINDOWS]:
                attrs = win.get_attributes()
                if getattr(attrs, "map_state", 2) != 2:  # X.IsViewable
                    continue
                geo = win.get_geometry()
                title = _safe_text(win.get_wm_name())
                wm_class = win.get_wm_class() or ()
                app_id = _safe_text(wm_class[1] if len(wm_class) > 1 else (wm_class[0] if wm_class else "")) or None
                pid = self._scalar_property(win, pid_atom)
                windows.append(WindowRef(f"0x{int(win.id):x}", title, app_id,
                    pid if pid and pid > 0 else None,
                    WindowBounds(int(geo.x), int(geo.y), max(0, int(geo.width)), max(0, int(geo.height))),
                    True, int(win.id) == active if active is not None else None,
                    "Xlib read-only X11 window metadata"))
            truncated = len(children) > MAX_WINDOWS
            limits = ["No screenshot pixels or input events were accessed."]
            if truncated:
                limits.append(f"Enumeration bounded to {MAX_WINDOWS} top-level windows.")
            return DesktopSnapshot(self.adapter_id,
                CapabilityStatus.DEGRADED if truncated else CapabilityStatus.AVAILABLE,
                _now(), tuple(windows), f"0x{active:x}" if active is not None else None,
                f"Read {len(windows)} visible top-level X11 window record(s).",
                ("XDG_SESSION_TYPE=x11", f"DISPLAY={self.environment.display_name}", "XQueryTree/GetWindowProperty"),
                tuple(limits))
        except Exception as exc:
            denied = type(exc).__name__ in {"AccessError", "BadAccess", "PermissionError"}
            status = CapabilityStatus.PERMISSION_DENIED if denied else CapabilityStatus.TEMPORARILY_UNAVAILABLE
            message = "X11 server denied read access." if denied else f"X11 metadata query failed ({type(exc).__name__})."
            return DesktopSnapshot(self.adapter_id, status, _now(), (), None, message,
                ("XDG_SESSION_TYPE=x11", f"DISPLAY={self.environment.display_name}"),
                ("No write/input operation was attempted.",))
        finally:
            if display is not None:
                try:
                    display.close()
                except Exception:
                    pass

class KaliWaylandAdapter(ReadOnlyDesktopAdapter):
    adapter_id = "kali_linux_wayland"
    def capability_report(self) -> CapabilityReport:
        bus = CapabilityStatus.AVAILABLE if self.environment.session_bus_available else CapabilityStatus.TEMPORARILY_UNAVAILABLE
        consent = CapabilityStatus.PERMISSION_REQUIRED if self.environment.session_bus_available else CapabilityStatus.TEMPORARILY_UNAVAILABLE
        caps = (_cap("portal_session_bus", bus, "Environment hint only; no portal service was contacted."),
                _cap("window_list", CapabilityStatus.UNSUPPORTED, "Wayland has no portable unrestricted global window-list API."),
                _cap("screen_cast", consent, "XDG ScreenCast needs explicit source selection and Start consent; v0 never opens a session."),
                _cap("remote_desktop", CapabilityStatus.DISABLED_BY_POLICY, "RemoteDesktop input is outside read-only v0."),
                _cap("screen_capture", CapabilityStatus.PERMISSION_REQUIRED, "A user-approved ScreenCast session is required; none was initiated."),
                *_disabled_actions())
        return CapabilityReport(self.adapter_id, ADAPTER_VERSION, self.environment, caps,
            ("No D-Bus call, portal method, PipeWire stream or consent dialog was started.",
             "No RemoteDesktop/EIS input channel is created."))
    def observe_desktop(self) -> DesktopSnapshot:
        status = CapabilityStatus.PERMISSION_REQUIRED if self.environment.session_bus_available else CapabilityStatus.TEMPORARILY_UNAVAILABLE
        return DesktopSnapshot(self.adapter_id, status, _now(), (), None,
            "Wayland observation needs explicit XDG ScreenCast source selection; this command does not open a portal session.",
            ("XDG_SESSION_TYPE=wayland", f"session_bus_available={self.environment.session_bus_available}"),
            ("No D-Bus connection, portal session, PipeWire stream or input channel was opened.",))

@dataclass(frozen=True, slots=True)
class MacOSAPIBridge:
    accessibility_trust_check: Callable[[], bool] | None
    screen_recording_preflight: Callable[[], bool] | None
    window_metadata_provider: Callable[[], Iterable[Mapping[str, Any]] | None] | None

def _macos_bridge() -> MacOSAPIBridge:
    try:
        import ApplicationServices
    except ImportError:
        ApplicationServices = None
    try:
        import Quartz
    except ImportError:
        Quartz = None
    ax = getattr(ApplicationServices, "AXIsProcessTrusted", None) if ApplicationServices is not None else None
    preflight = getattr(Quartz, "CGPreflightScreenCaptureAccess", None) if Quartz is not None else None
    list_info = getattr(Quartz, "CGWindowListCopyWindowInfo", None) if Quartz is not None else None
    def windows() -> Iterable[Mapping[str, Any]] | None:
        if Quartz is None or list_info is None:
            return None
        opts = getattr(Quartz, "kCGWindowListOptionOnScreenOnly", 1) | getattr(Quartz, "kCGWindowListExcludeDesktopElements", 16)
        rows = list_info(opts, getattr(Quartz, "kCGNullWindowID", 0))
        if rows is None:
            return None
        keys = {
            "window_id": getattr(Quartz, "kCGWindowNumber", "kCGWindowNumber"),
            "title": getattr(Quartz, "kCGWindowName", "kCGWindowName"),
            "app_id": getattr(Quartz, "kCGWindowOwnerName", "kCGWindowOwnerName"),
            "process_id": getattr(Quartz, "kCGWindowOwnerPID", "kCGWindowOwnerPID"),
            "layer": getattr(Quartz, "kCGWindowLayer", "kCGWindowLayer"),
            "bounds": getattr(Quartz, "kCGWindowBounds", "kCGWindowBounds"),
        }
        result = []
        for row in rows:
            try:
                if int(row.get(keys["layer"], 0)) == 0:
                    result.append({name: row.get(key) for name, key in keys.items() if name != "layer"})
            except (AttributeError, TypeError, ValueError):
                continue
        return result
    return MacOSAPIBridge(ax, preflight, windows if list_info is not None else None)

class MacOSAdapter(ReadOnlyDesktopAdapter):
    adapter_id = "macos"
    def __init__(self, environment: DesktopEnvironment, api: MacOSAPIBridge | None = None) -> None:
        super().__init__(environment)
        self.api = _macos_bridge() if api is None else api
    @staticmethod
    def _check(probe: Callable[[], bool] | None) -> bool | None:
        if probe is None:
            return None
        try:
            return bool(probe())
        except Exception:
            return None
    def capability_report(self) -> CapabilityReport:
        ax = self._check(self.api.accessibility_trust_check)
        screen = self._check(self.api.screen_recording_preflight)
        ax_status = (CapabilityStatus.UNSUPPORTED if ax is None else
                     CapabilityStatus.AVAILABLE if ax else CapabilityStatus.PERMISSION_REQUIRED)
        screen_status = (CapabilityStatus.UNSUPPORTED if screen is None else
                         CapabilityStatus.AVAILABLE if screen else CapabilityStatus.PERMISSION_REQUIRED)
        if self.api.window_metadata_provider is None:
            window_status = CapabilityStatus.UNSUPPORTED
        elif screen is None:
            window_status = CapabilityStatus.UNSUPPORTED
        elif not screen:
            window_status = CapabilityStatus.PERMISSION_REQUIRED
        else:
            window_status = CapabilityStatus.AVAILABLE
        caps = (
            _cap("accessibility_trust", ax_status, "AXIsProcessTrusted() check only; no TCC prompt is requested."),
            _cap("screen_recording_permission", screen_status, "CGPreflightScreenCaptureAccess() check only; no request function is called."),
            _cap("window_list", window_status, "CGWindowListCopyWindowInfo metadata only; no pixels are captured."),
            _cap("screen_capture", CapabilityStatus.DISABLED_BY_POLICY, "Pixel capture is disabled in read-only v0."),
            *_disabled_actions())
        return CapabilityReport(self.adapter_id, ADAPTER_VERSION, self.environment, caps,
            ("Only window metadata is read after non-prompting Screen Recording preflight.",
             "No screen pixels, AX actions, pointer events or keyboard events are accessed."))
    def observe_desktop(self) -> DesktopSnapshot:
        screen = self._check(self.api.screen_recording_preflight)
        if screen is None:
            return DesktopSnapshot(self.adapter_id, CapabilityStatus.UNSUPPORTED, _now(), (), None,
                "Non-prompting Screen Recording preflight is unavailable.", limitations=("No prompt was requested.",))
        if not screen:
            return DesktopSnapshot(self.adapter_id, CapabilityStatus.PERMISSION_REQUIRED, _now(), (), None,
                "Screen Recording permission is required for cross-application window metadata; no prompt was shown.",
                ("CGPreflightScreenCaptureAccess() returned false",), ("No window list or pixels were accessed.",))
        if self.api.window_metadata_provider is None:
            return DesktopSnapshot(self.adapter_id, CapabilityStatus.UNSUPPORTED, _now(), (), None,
                "CoreGraphics window metadata provider is unavailable.")
        try:
            rows = self.api.window_metadata_provider()
        except Exception as exc:
            return DesktopSnapshot(self.adapter_id, CapabilityStatus.TEMPORARILY_UNAVAILABLE, _now(), (), None,
                f"CoreGraphics window metadata query failed ({type(exc).__name__}).")
        if rows is None:
            return DesktopSnapshot(self.adapter_id, CapabilityStatus.TEMPORARILY_UNAVAILABLE, _now(), (), None,
                "WindowServer returned no window metadata in this session.")
        windows: list[WindowRef] = []
        truncated = False
        for row in rows:
            if len(windows) >= MAX_WINDOWS:
                truncated = True
                break
            try:
                win_id = row.get("window_id")
                if win_id is None:
                    continue
                raw = row.get("bounds") or {}
                bounds = WindowBounds(
                    int(raw.get("X", raw.get("x", 0))),
                    int(raw.get("Y", raw.get("y", 0))),
                    max(0, int(raw.get("Width", raw.get("width", 0)))),
                    max(0, int(raw.get("Height", raw.get("height", 0)))),
                )
                try:
                    pid = int(row.get("process_id")) if row.get("process_id") is not None else None
                except (TypeError, ValueError):
                    pid = None
                windows.append(WindowRef(str(win_id), _safe_text(row.get("title", "")),
                    _safe_text(row.get("app_id", "")) or None,
                    pid if pid and pid > 0 else None, bounds, True, None,
                    "CoreGraphics.CGWindowListCopyWindowInfo metadata"))
            except (AttributeError, TypeError, ValueError):
                continue
        limits = ["Window metadata only; no pixels were captured.", "Focused window is not identified in this version."]
        if truncated:
            limits.append(f"Enumeration bounded to {MAX_WINDOWS} windows.")
        return DesktopSnapshot(self.adapter_id,
            CapabilityStatus.DEGRADED if truncated else CapabilityStatus.AVAILABLE,
            _now(), tuple(windows), None, f"Read {len(windows)} visible macOS window metadata record(s).",
            ("CGPreflightScreenCaptureAccess() returned true", "CGWindowListCopyWindowInfo"), tuple(limits))

def create_desktop_adapter(environment: DesktopEnvironment | None = None) -> ReadOnlyDesktopAdapter:
    env = environment or detect_desktop_environment()
    if env.host == "macos":
        return MacOSAdapter(env)
    if env.is_kali_linux and env.session_type == "x11":
        return KaliX11Adapter(env)
    if env.is_kali_linux and env.session_type == "wayland":
        return KaliWaylandAdapter(env)
    if env.host == "linux":
        return UnsupportedDesktopAdapter(env, "This v0 build targets Kali Linux X11/Wayland only; other distributions are detected but not accessed.")
    return UnsupportedDesktopAdapter(env, f"No desktop observer is implemented for host={env.host!r}.")
