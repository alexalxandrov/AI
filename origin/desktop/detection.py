from __future__ import annotations
import os
import shlex
import sys
from pathlib import Path
from origin.desktop.models import DesktopEnvironment

def read_os_release(path: Path = Path("/etc/os-release")) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return values
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, raw = line.split("=", 1)
        try:
            parsed = shlex.split(raw, posix=True)
            values[key] = parsed[0] if parsed else ""
        except ValueError:
            values[key] = raw.strip().strip("\"'")
    return values

def detect_desktop_environment(environ: dict[str, str] | None = None,
                               os_release_path: Path = Path("/etc/os-release"),
                               system: str | None = None) -> DesktopEnvironment:
    """Read host/session metadata; XDG_SESSION_TYPE outranks DISPLAY (XWayland)."""
    env = dict(os.environ if environ is None else environ)
    host_system = (system or sys.platform).lower()
    host = "macos" if host_system == "darwin" else (
        "linux" if host_system.startswith("linux") else
        "windows" if host_system.startswith("win") else "unknown"
    )
    release = read_os_release(os_release_path) if host == "linux" else {}
    declared = env.get("XDG_SESSION_TYPE", "").strip().lower()
    if declared in {"x11", "wayland"}:
        session = declared
    elif declared:
        session = "headless_or_unknown"
    elif env.get("WAYLAND_DISPLAY"):
        session = "wayland"
    elif env.get("DISPLAY"):
        session = "x11"
    else:
        session = "headless_or_unknown"
    desktop = (env.get("XDG_CURRENT_DESKTOP") or env.get("XDG_SESSION_DESKTOP")
               or env.get("DESKTOP_SESSION") or env.get("GDMSESSION") or "unknown")
    display = env.get("DISPLAY") or None
    wayland = env.get("WAYLAND_DISPLAY") or None
    graphical = (session == "x11" and display is not None) or (session == "wayland" and wayland is not None)
    distro = release.get("ID", "unknown").lower()
    return DesktopEnvironment(
        host=host, distribution_id=distro,
        distribution_name=release.get("PRETTY_NAME", release.get("NAME", "unknown")),
        desktop_environment=desktop, session_type=session,
        graphical_session_detected=graphical,
        is_kali_linux=host == "linux" and distro == "kali",
        display_name=display, wayland_display_name=wayland,
        session_id=env.get("XDG_SESSION_ID") or None,
        session_bus_available=bool(env.get("DBUS_SESSION_BUS_ADDRESS")),
    )

def detect_host_environment(environ: dict[str, str] | None = None,
                            os_release_path: Path = Path("/etc/os-release"),
                            system: str | None = None) -> dict[str, str | bool]:
    return detect_desktop_environment(environ, os_release_path, system).to_legacy_dict()
