"""Read-only native desktop adapters for X11, Wayland and macOS.

Optional platform libraries are detected, never installed automatically. Portal
permission requests and TCC prompts are not initiated by these adapters.
"""
from __future__ import annotations

import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol

from .base import (
    ADAPTER_VERSION,
    DesktopAdapter,
    UnsupportedDesktopAdapter,
    detect_desktop_environment,
)
from .models import (
    CapabilityEntry,
    CapabilityStatus,
    CapabilityUnavailableError,
    DesktopEnvironment,
    DesktopPlatform,
    WindowBounds,
    WindowRef,
)


class X11WindowProvider(Protocol):
    def probe(self) -> tuple[CapabilityStatus, str]: ...
    def list_windows(self, environment: DesktopEnvironment, *, limit: int) -> tuple[WindowRef, ...]: ...


class WaylandPortalProbe(Protocol):
    def __call__(self, environment: DesktopEnvironment) -> tuple[CapabilityStatus, str]: ...


class MacWindowProvider(Protocol):
    def probe(self) -> tuple[CapabilityStatus, str]: ...
    def accessibility_trusted(self) -> bool | None: ...
    def screen_capture_allowed(self) -> bool | None: ...
    def list_windows(self, environment: DesktopEnvironment, *, limit: int) -> tuple[WindowRef, ...]: ...


class PythonXlibWindowProvider:
    """Optional X11 metadata reader using python-xlib; it never sends input events."""

    def __init__(self, display_name: str | None = None) -> None:
        self.display_name = display_name

    def _modules(self) -> tuple[Any, Any]:
        try:
            from Xlib import X, display
        except ImportError as exc:
            raise CapabilityUnavailableError("python-xlib is not installed; no package was installed automatically.") from exc
        return X, display

    def probe(self) -> tuple[CapabilityStatus, str]:
        try:
            _X, display_module = self._modules()
        except CapabilityUnavailableError as exc:
            return CapabilityStatus.UNSUPPORTED, str(exc)
        connection = None
        try:
            connection = display_module.Display(self.display_name)
            connection.screen().root.get_attributes()
            return CapabilityStatus.AVAILABLE, "X11 display connection and root-window query succeeded."
        except Exception as exc:
            return CapabilityStatus.TEMPORARILY_UNAVAILABLE, f"X11 connection/query failed: {type(exc).__name__}."
        finally:
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass

    @staticmethod
    def _property(window: Any, connection: Any, name: str, X: Any) -> Any:
        atom = connection.intern_atom(name, only_if_exists=True)
        if not atom:
            return None
        prop = window.get_full_property(atom, X.AnyPropertyType)
        return prop.value if prop is not None else None

    @staticmethod
    def _decode_text(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, bytes):
            return value.decode("utf-8", errors="replace").replace("\x00", "").strip()
        if isinstance(value, (list, tuple)):
            try:
                return bytes(value).decode("utf-8", errors="replace").replace("\x00", "").strip()
            except (TypeError, ValueError):
                return ""
        return str(value).replace("\x00", "").strip()

    def list_windows(self, environment: DesktopEnvironment, *, limit: int = 256) -> tuple[WindowRef, ...]:
        X, display_module = self._modules()
        connection = None
        observed_at = datetime.now(timezone.utc)
        result: list[WindowRef] = []
        try:
            connection = display_module.Display(self.display_name)
            root = connection.screen().root
            clients_atom = connection.intern_atom("_NET_CLIENT_LIST", only_if_exists=True)
            active_atom = connection.intern_atom("_NET_ACTIVE_WINDOW", only_if_exists=True)
            clients_prop = root.get_full_property(clients_atom, X.AnyPropertyType) if clients_atom else None
            if clients_prop is not None and getattr(clients_prop, "value", None) is not None:
                client_ids = [int(item) for item in clients_prop.value]
            else:
                client_ids = [int(item.id) for item in root.query_tree().children]
            active_prop = root.get_full_property(active_atom, X.AnyPropertyType) if active_atom else None
            active_id = (
                int(active_prop.value[0])
                if active_prop is not None and len(active_prop.value) > 0 else None
            )
            wm_name_atom = connection.intern_atom("_NET_WM_NAME", only_if_exists=True)
            pid_atom = connection.intern_atom("_NET_WM_PID", only_if_exists=True)
            for xid in client_ids[: max(1, min(limit, 512))]:
                try:
                    window = connection.create_resource_object("window", xid)
                    attrs = window.get_attributes()
                    if getattr(attrs, "map_state", None) != X.IsViewable:
                        continue
                    geometry = window.get_geometry()
                    try:
                        translated = window.translate_coords(root, 0, 0)
                        x, y = float(translated.dst_x), float(translated.dst_y)
                    except Exception:
                        x, y = float(geometry.x), float(geometry.y)

                    title_value = None
                    if wm_name_atom:
                        title_value = self._property(window, connection, "_NET_WM_NAME", X)
                    title = self._decode_text(title_value)
                    if not title:
                        try:
                            title = self._decode_text(window.get_wm_name())
                        except Exception:
                            title = ""

                    process_id = None
                    if pid_atom:
                        pid_value = self._property(window, connection, "_NET_WM_PID", X)
                        try:
                            if pid_value is not None and len(pid_value):
                                process_id = int(pid_value[0])
                        except (TypeError, ValueError, IndexError):
                            process_id = None
                    application_id = None
                    try:
                        wm_class = window.get_wm_class()
                        if wm_class:
                            application_id = self._decode_text(wm_class[-1]) or self._decode_text(wm_class[0])
                    except Exception:
                        pass

                    result.append(WindowRef(
                        window_id=f"x11:{xid:x}",
                        platform_id=environment.platform_id,
                        session_id=environment.session_id,
                        application_id=application_id,
                        process_id=process_id,
                        title=title[:1024],
                        bounds=WindowBounds(
                            x=x, y=y, width=float(geometry.width), height=float(geometry.height),
                            display_id="x11-default",
                        ),
                        focused=(int(xid) == active_id) if active_id is not None else None,
                        observed_at=observed_at,
                        evidence_source="python-xlib:_NET_CLIENT_LIST",
                    ))
                except Exception:
                    # A window can disappear between enumeration and metadata query.
                    continue
            return tuple(result)
        except CapabilityUnavailableError:
            raise
        except Exception as exc:
            raise CapabilityUnavailableError(
                f"X11 window enumeration failed: {type(exc).__name__}."
            ) from exc
        finally:
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass


class X11Adapter(DesktopAdapter):
    adapter_id = "desktop.linux.x11"

    def __init__(
        self,
        environment: DesktopEnvironment,
        *,
        provider: X11WindowProvider | None = None,
        window_limit: int = 256,
    ) -> None:
        super().__init__(environment)
        if environment.platform_id is not DesktopPlatform.LINUX_X11:
            raise ValueError("X11Adapter requires a Linux/X11 environment.")
        self.provider = provider or PythonXlibWindowProvider(os.environ.get("DISPLAY"))
        self.window_limit = max(1, min(int(window_limit), 512))

    def capability_entries(self) -> tuple[CapabilityEntry, ...]:
        if not self.environment.graphical_session_detected:
            status = CapabilityStatus.TEMPORARILY_UNAVAILABLE
            explanation = "X11 display variable is not available in this process."
            evidence = ("XDG_SESSION_TYPE=x11",)
        else:
            status, explanation = self.provider.probe()
            evidence = ("XDG_SESSION_TYPE=x11", "DISPLAY present")
        return (
            CapabilityEntry(
                "desktop.window_list", status, explanation,
                evidence=evidence, read_only=True,
            ),
            CapabilityEntry(
                "desktop.accessibility_tree", CapabilityStatus.UNSUPPORTED,
                "AT-SPI tree traversal is not implemented by the X11 v0 adapter.",
                evidence=("read-only window metadata only",),
            ),
            CapabilityEntry(
                "desktop.screen_capture", CapabilityStatus.UNSUPPORTED,
                "Screen capture is not implemented by the X11 v0 adapter.",
                evidence=("no capture backend is invoked",),
            ),
        )

    def list_windows(self) -> tuple[WindowRef, ...]:
        report = self.capability_report()
        capability = report.get("desktop.window_list")
        if capability is None or capability.status not in {CapabilityStatus.AVAILABLE, CapabilityStatus.DEGRADED}:
            raise CapabilityUnavailableError(
                f"X11 window list is {capability.status.value if capability else 'unsupported'}."
            )
        return self.provider.list_windows(self.environment, limit=self.window_limit)

    def limitations(self) -> tuple[str, ...]:
        return super().limitations() + (
            "X11 window metadata requires an existing X server connection and optional python-xlib.",
            "A window disappearing during enumeration is skipped; this is not a complete immutable window inventory.",
            "AT-SPI traversal and screen capture are not implemented in v0.",
        )


def probe_wayland_portal(environment: DesktopEnvironment) -> tuple[CapabilityStatus, str]:
    """Passive portal presence check. It does not call Request or trigger a permission dialog."""
    if not environment.details.get("session_bus_present") == "true":
        return (
            CapabilityStatus.TEMPORARILY_UNAVAILABLE,
            "Session D-Bus address is not present; no portal request was made.",
        )
    service_paths = (
        Path("/usr/share/dbus-1/services/org.freedesktop.portal.Desktop.service"),
        Path("/usr/local/share/dbus-1/services/org.freedesktop.portal.Desktop.service"),
    )
    if any(path.is_file() for path in service_paths):
        return (
            CapabilityStatus.PERMISSION_REQUIRED,
            "XDG Desktop Portal service file is present. A user-approved ScreenCast/RemoteDesktop session is still required; no prompt was opened.",
        )
    return (
        CapabilityStatus.TEMPORARILY_UNAVAILABLE,
        "Portal service could not be confirmed by passive filesystem inspection; no request was sent.",
    )


class WaylandAdapter(DesktopAdapter):
    adapter_id = "desktop.linux.wayland"

    def __init__(
        self,
        environment: DesktopEnvironment,
        *,
        portal_probe: WaylandPortalProbe = probe_wayland_portal,
    ) -> None:
        super().__init__(environment)
        if environment.platform_id is not DesktopPlatform.LINUX_WAYLAND:
            raise ValueError("WaylandAdapter requires a Linux/Wayland environment.")
        self.portal_probe = portal_probe

    def capability_entries(self) -> tuple[CapabilityEntry, ...]:
        portal_status, portal_detail = self.portal_probe(self.environment)
        return (
            CapabilityEntry(
                "desktop.window_list", CapabilityStatus.UNSUPPORTED,
                "Wayland compositors do not provide a portable global window-list API; the v0 adapter does not infer or scrape compositor-private state.",
                evidence=("XDG_SESSION_TYPE=wayland",),
                read_only=True,
            ),
            CapabilityEntry(
                "desktop.screen_capture", portal_status,
                portal_detail,
                evidence=("passive XDG Desktop Portal presence check",),
                permission="User-approved ScreenCast session",
                read_only=True,
            ),
            CapabilityEntry(
                "desktop.remote_desktop", portal_status,
                "RemoteDesktop consent/session acquisition is intentionally not initiated in observation v0. " + portal_detail,
                evidence=("no portal Request call was issued",),
                permission="User-approved RemoteDesktop session",
                read_only=True,
            ),
            CapabilityEntry(
                "desktop.accessibility_tree", CapabilityStatus.UNSUPPORTED,
                "AT-SPI tree traversal is not implemented by the Wayland v0 adapter.",
                evidence=("no accessibility bus calls issued",),
                read_only=True,
            ),
        )

    def list_windows(self) -> tuple[WindowRef, ...]:
        raise CapabilityUnavailableError(
            "Global window listing is unsupported by the portable Wayland v0 adapter; no compositor-private API was queried."
        )

    def observe_desktop(self):
        raise CapabilityUnavailableError(
            "No user-approved ScreenCast session exists in observation v0; the adapter did not request one."
        )

    def limitations(self) -> tuple[str, ...]:
        return super().limitations() + (
            "Wayland global window enumeration is not portable across compositors.",
            "XDG ScreenCast/RemoteDesktop requests can display consent UI; this adapter never initiates them.",
            "No root, uinput, compositor-private API or permission bypass is used.",
        )


class PyObjCMacWindowProvider:
    """Optional macOS Quartz window metadata provider. It does not send input or capture pixels."""

    def __init__(self) -> None:
        self._quartz: Any = None
        self._application_services: Any = None

    def _load(self) -> tuple[Any, Any]:
        try:
            import Quartz
            import ApplicationServices
        except ImportError as exc:
            raise CapabilityUnavailableError("PyObjC Quartz/ApplicationServices is unavailable.") from exc
        self._quartz = Quartz
        self._application_services = ApplicationServices
        return Quartz, ApplicationServices

    def probe(self) -> tuple[CapabilityStatus, str]:
        try:
            quartz, _application_services = self._load()
        except CapabilityUnavailableError as exc:
            return CapabilityStatus.UNSUPPORTED, str(exc)
        if not hasattr(quartz, "CGWindowListCopyWindowInfo"):
            return CapabilityStatus.UNSUPPORTED, "CGWindowListCopyWindowInfo is unavailable."
        return CapabilityStatus.AVAILABLE, "Quartz CGWindowListCopyWindowInfo is available."

    def accessibility_trusted(self) -> bool | None:
        try:
            _quartz, application_services = self._load()
            check = getattr(application_services, "AXIsProcessTrusted", None)
            return bool(check()) if check is not None else None
        except Exception:
            return None

    def screen_capture_allowed(self) -> bool | None:
        try:
            quartz, _application_services = self._load()
            check = getattr(quartz, "CGPreflightScreenCaptureAccess", None)
            return bool(check()) if check is not None else None
        except Exception:
            return None

    def list_windows(self, environment: DesktopEnvironment, *, limit: int) -> tuple[WindowRef, ...]:
        quartz, _application_services = self._load()
        try:
            infos = quartz.CGWindowListCopyWindowInfo(
                quartz.kCGWindowListOptionOnScreenOnly,
                quartz.kCGNullWindowID,
            ) or ()
        except Exception as exc:
            raise CapabilityUnavailableError(
                f"Quartz window enumeration failed: {type(exc).__name__}."
            ) from exc
        observed_at = datetime.now(timezone.utc)
        windows: list[WindowRef] = []
        for item in list(infos)[: max(1, min(limit, 512))]:
            try:
                layer = int(item.get(quartz.kCGWindowLayer, 0))
                if layer != 0:
                    continue
                number = int(item[quartz.kCGWindowNumber])
                bounds_raw = item.get(quartz.kCGWindowBounds) or {}
                bounds = WindowBounds(
                    x=float(bounds_raw.get("X", 0)),
                    y=float(bounds_raw.get("Y", 0)),
                    width=float(bounds_raw.get("Width", 0)),
                    height=float(bounds_raw.get("Height", 0)),
                    display_id="macos-main",
                )
                pid = item.get(quartz.kCGWindowOwnerPID)
                title = item.get(quartz.kCGWindowName) or ""
                owner = item.get(quartz.kCGWindowOwnerName)
                windows.append(WindowRef(
                    window_id=f"cg:{number}",
                    platform_id=environment.platform_id,
                    session_id=environment.session_id,
                    application_id=str(owner) if owner else None,
                    process_id=int(pid) if pid is not None else None,
                    title=str(title)[:1024],
                    bounds=bounds,
                    focused=None,
                    observed_at=observed_at,
                    evidence_source="Quartz:CGWindowListCopyWindowInfo",
                ))
            except (KeyError, TypeError, ValueError):
                continue
        return tuple(windows)


class MacOSAdapter(DesktopAdapter):
    adapter_id = "desktop.macos"

    def __init__(
        self,
        environment: DesktopEnvironment,
        *,
        provider: MacWindowProvider | None = None,
        window_limit: int = 256,
    ) -> None:
        super().__init__(environment)
        if environment.platform_id is not DesktopPlatform.MACOS:
            raise ValueError("MacOSAdapter requires a macOS environment.")
        self.provider = provider or PyObjCMacWindowProvider()
        self.window_limit = max(1, min(int(window_limit), 512))

    def capability_entries(self) -> tuple[CapabilityEntry, ...]:
        provider_status, provider_detail = self.provider.probe()
        capture_allowed = self.provider.screen_capture_allowed()
        if provider_status is CapabilityStatus.AVAILABLE and capture_allowed is not True:
            window_status = CapabilityStatus.DEGRADED
            capture_note = (
                "false" if capture_allowed is False else "unknown/unavailable"
            )
            window_detail = (
                provider_detail
                + f" Screen Recording preflight is {capture_note}; window metadata may be incomplete."
            )
        else:
            window_status = provider_status
            window_detail = provider_detail
        ax_trusted = self.provider.accessibility_trusted()
        if ax_trusted is False:
            ax_status = CapabilityStatus.PERMISSION_REQUIRED
            ax_detail = "macOS Accessibility permission is required; no TCC prompt was requested."
        elif ax_trusted is True:
            ax_status = CapabilityStatus.UNSUPPORTED
            ax_detail = "Permission appears granted, but AX tree traversal is not implemented in observation v0."
        else:
            ax_status = CapabilityStatus.TEMPORARILY_UNAVAILABLE
            ax_detail = "Accessibility permission state could not be queried without a native provider."
        if capture_allowed is False:
            capture_status = CapabilityStatus.PERMISSION_REQUIRED
            capture_detail = "Screen Recording permission is required; no TCC prompt was requested."
        elif capture_allowed is True:
            capture_status = CapabilityStatus.UNSUPPORTED
            capture_detail = "Screen Recording permission is present, but pixel capture is not implemented in observation v0."
        else:
            capture_status = CapabilityStatus.TEMPORARILY_UNAVAILABLE
            capture_detail = "Screen Recording permission state could not be queried."
        return (
            CapabilityEntry(
                "desktop.window_list", window_status, window_detail,
                evidence=("Quartz CGWindowListCopyWindowInfo",),
                permission="Screen Recording may affect visibility of other apps",
            ),
            CapabilityEntry(
                "desktop.accessibility_tree", ax_status, ax_detail,
                evidence=("AXIsProcessTrusted preflight only",),
                permission="Accessibility",
            ),
            CapabilityEntry(
                "desktop.screen_capture", capture_status, capture_detail,
                evidence=("CGPreflightScreenCaptureAccess preflight only",),
                permission="Screen Recording",
            ),
        )

    def list_windows(self) -> tuple[WindowRef, ...]:
        report = self.capability_report()
        capability = report.get("desktop.window_list")
        if capability is None or capability.status is not CapabilityStatus.AVAILABLE:
            raise CapabilityUnavailableError(
                f"macOS window list is {capability.status.value if capability else 'unsupported'}."
            )
        return self.provider.list_windows(self.environment, limit=self.window_limit)

    def limitations(self) -> tuple[str, ...]:
        return super().limitations() + (
            "Window metadata is read from Quartz; focus state is not inferred.",
            "AXUIElement tree traversal and ScreenCaptureKit pixel capture are not implemented in v0.",
            "TCC permission checks are preflight only; no permission dialog is requested.",
        )


def create_desktop_adapter(
    environ: Mapping[str, str] | None = None,
    *,
    os_release_path: Path = Path("/etc/os-release"),
    system: str | None = None,
    x11_provider: X11WindowProvider | None = None,
    wayland_portal_probe: WaylandPortalProbe = probe_wayland_portal,
    mac_provider: MacWindowProvider | None = None,
) -> DesktopAdapter:
    environment = detect_desktop_environment(
        environ, os_release_path=os_release_path, system=system,
    )
    if environment.platform_id is DesktopPlatform.LINUX_X11:
        return X11Adapter(environment, provider=x11_provider)
    if environment.platform_id is DesktopPlatform.LINUX_WAYLAND:
        return WaylandAdapter(environment, portal_probe=wayland_portal_probe)
    if environment.platform_id is DesktopPlatform.MACOS:
        return MacOSAdapter(environment, provider=mac_provider)
    return UnsupportedDesktopAdapter(environment)
