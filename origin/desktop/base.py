"""Common read-only DesktopAdapter contract and environment detection."""
from __future__ import annotations

import os
import platform as py_platform
import sys
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from .models import (
    CapabilityEntry,
    CapabilityReport,
    CapabilityStatus,
    CapabilityUnavailableError,
    DesktopEnvironment,
    DesktopPlatform,
    DesktopSnapshot,
    WindowRef,
)


ADAPTER_VERSION = "0.1.0"


def read_os_release(path: Path = Path("/etc/os-release")) -> dict[str, str]:
    """Read a bounded subset of os-release without sourcing or executing it."""
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return {}
    result: dict[str, str] = {}
    for line in raw.splitlines()[:256]:
        if not line or line.lstrip().startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key or not key.replace("_", "").isalnum() or len(key) > 64:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if len(value) <= 512 and not any(ord(char) < 32 and char not in "\t" for char in value):
            result[key] = value
    return result


def detect_desktop_environment(
    environ: Mapping[str, str] | None = None,
    *,
    os_release_path: Path = Path("/etc/os-release"),
    system: str | None = None,
) -> DesktopEnvironment:
    """Detect OS/session without connecting to a display server or requesting permissions."""
    env = dict(os.environ if environ is None else environ)
    system_name = (system or sys.platform).lower()
    if system_name == "darwin":
        host = "macos"
    elif system_name.startswith("linux"):
        host = "linux"
    else:
        host = "unsupported"

    release = read_os_release(os_release_path) if host == "linux" else {}
    session_declared = env.get("XDG_SESSION_TYPE", "").strip().lower()
    if session_declared in {"x11", "wayland"}:
        session = session_declared
    elif session_declared:
        session = "headless_or_unknown"
    elif env.get("WAYLAND_DISPLAY"):
        session = "wayland"
    elif env.get("DISPLAY"):
        session = "x11"
    elif host == "macos":
        session = "native"
    else:
        session = "headless_or_unknown"

    desktop = (
        env.get("XDG_CURRENT_DESKTOP")
        or env.get("XDG_SESSION_DESKTOP")
        or env.get("DESKTOP_SESSION")
        or env.get("GDMSESSION")
        or ("Aqua" if host == "macos" else "unknown")
    )
    if host == "linux" and session == "x11":
        platform_id = DesktopPlatform.LINUX_X11
        display_server = "X11"
    elif host == "linux" and session == "wayland":
        platform_id = DesktopPlatform.LINUX_WAYLAND
        display_server = "Wayland"
    elif host == "macos" and session == "native":
        platform_id = DesktopPlatform.MACOS
        display_server = "Quartz"
    else:
        platform_id = DesktopPlatform.UNSUPPORTED
        display_server = None

    graphical = (
        (session == "x11" and bool(env.get("DISPLAY")))
        or (session == "wayland" and bool(env.get("WAYLAND_DISPLAY")))
        or (host == "macos" and session == "native")
    )
    session_id = env.get("XDG_SESSION_ID", "").strip()
    if not session_id:
        session_id = f"{host}:{session}:unidentified"
    compositor = env.get("XDG_SESSION_DESKTOP") or env.get("XDG_CURRENT_DESKTOP") or None
    details = {
        "wayland_display_present": "true" if bool(env.get("WAYLAND_DISPLAY")) else "false",
        "x11_display_present": "true" if bool(env.get("DISPLAY")) else "false",
        "session_bus_present": "true" if bool(env.get("DBUS_SESSION_BUS_ADDRESS")) else "false",
        "runtime_dir_present": "true" if bool(env.get("XDG_RUNTIME_DIR")) else "false",
    }
    return DesktopEnvironment(
        platform_id=platform_id,
        host=host,
        distribution_id=release.get("ID", "unknown").lower(),
        desktop_environment=desktop,
        session_type=session,
        session_id=session_id,
        graphical_session_detected=graphical,
        display_server=display_server,
        compositor=compositor,
        details=details,
    )


def _entry(
    capability_id: str,
    status: CapabilityStatus,
    explanation: str,
    *,
    evidence: tuple[str, ...] = (),
    permission: str | None = None,
    read_only: bool = True,
) -> CapabilityEntry:
    return CapabilityEntry(
        capability_id=capability_id,
        status=status,
        explanation=explanation,
        evidence=evidence,
        permission=permission,
        read_only=read_only,
    )


class DesktopAdapter(ABC):
    """Read-only adapter contract. No method can click, type or mutate a window."""

    adapter_id = "desktop.base"
    adapter_version = ADAPTER_VERSION

    def __init__(self, environment: DesktopEnvironment) -> None:
        self.environment = environment

    @abstractmethod
    def capability_entries(self) -> tuple[CapabilityEntry, ...]:
        """Return verified capability statuses. Unknown status must not be called available."""

    def capability_report(self) -> CapabilityReport:
        common = (
            _entry(
                "desktop.environment.detect",
                CapabilityStatus.AVAILABLE,
                "ОС, DE и тип графической сессии обнаружены read-only.",
                evidence=("environment_variables", "os_release"),
            ),
        )
        entries = common + self.capability_entries() + (
            _entry(
                "desktop.pointer_click",
                CapabilityStatus.DISABLED_BY_POLICY,
                "Изменяющие действия не входят в read-only observation v0.",
                read_only=False,
            ),
            _entry(
                "desktop.keyboard_input",
                CapabilityStatus.DISABLED_BY_POLICY,
                "Синтез клавиатурного ввода отключён политикой v0.",
                read_only=False,
            ),
            _entry(
                "desktop.text_entry",
                CapabilityStatus.DISABLED_BY_POLICY,
                "Ввод текста отключён политикой v0.",
                read_only=False,
            ),
            _entry(
                "desktop.window_focus",
                CapabilityStatus.DISABLED_BY_POLICY,
                "Изменение фокуса окна отключено политикой v0.",
                read_only=False,
            ),
        )
        return CapabilityReport(
            platform_id=self.environment.platform_id,
            adapter_id=self.adapter_id,
            adapter_version=self.adapter_version,
            checked_at=datetime.now(timezone.utc),
            environment=self.environment,
            capabilities=entries,
            limitations=self.limitations(),
        )

    def limitations(self) -> tuple[str, ...]:
        return (
            "Read-only adapter: click, typing, focus mutation and arbitrary actions are disabled.",
            "Capability availability is reported from observed interfaces and permissions, not inferred from the OS name.",
        )

    def observe_desktop(self) -> DesktopSnapshot:
        report = self.capability_report()
        window_capability = report.get("desktop.window_list")
        if window_capability is None or window_capability.status not in {
            CapabilityStatus.AVAILABLE, CapabilityStatus.DEGRADED,
        }:
            status = window_capability.status.value if window_capability else "unsupported"
            raise CapabilityUnavailableError(
                f"desktop.window_list is {status}: "
                f"{window_capability.explanation if window_capability else 'not reported'}"
            )
        windows = self.list_windows()
        active_ids = [item.window_id for item in windows if item.focused is True]
        active_window = active_ids[0] if len(active_ids) == 1 else None
        accessibility = report.get("desktop.accessibility_tree")
        return DesktopSnapshot(
            platform_id=self.environment.platform_id,
            session_id=self.environment.session_id,
            observed_at=datetime.now(timezone.utc),
            windows=windows,
            active_window_id=active_window,
            accessibility_state=(
                accessibility.status if accessibility else CapabilityStatus.UNSUPPORTED
            ),
            evidence_source=self.adapter_id,
        )

    @abstractmethod
    def list_windows(self) -> tuple[WindowRef, ...]:
        """Enumerate windows without mutating the desktop."""

    def inspect_window(self, window_id: str) -> WindowRef:
        for item in self.list_windows():
            if item.window_id == window_id:
                return item
        raise KeyError(f"Window {window_id!r} was not observed in the current snapshot.")

    def perform_action(self, *_args: Any, **_kwargs: Any) -> None:
        raise CapabilityUnavailableError(
            "Desktop actions are disabled by policy in observation v0; no input was sent."
        )


class UnsupportedDesktopAdapter(DesktopAdapter):
    adapter_id = "desktop.unsupported"

    def capability_entries(self) -> tuple[CapabilityEntry, ...]:
        return (
            _entry(
                "desktop.window_list", CapabilityStatus.UNSUPPORTED,
                "Эта ОС или тип сессии не поддерживается адаптерами v0.",
            ),
            _entry(
                "desktop.accessibility_tree", CapabilityStatus.UNSUPPORTED,
                "Accessibility provider для этой платформы не реализован.",
            ),
            _entry(
                "desktop.screen_capture", CapabilityStatus.UNSUPPORTED,
                "Screen capture provider для этой платформы не реализован.",
            ),
        )

    def list_windows(self) -> tuple[WindowRef, ...]:
        raise CapabilityUnavailableError("No read-only window-list provider is available for this platform.")
