from __future__ import annotations
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

class CapabilityStatus(StrEnum):
    AVAILABLE = "available"
    PERMISSION_REQUIRED = "permission_required"
    PERMISSION_DENIED = "permission_denied"
    UNSUPPORTED = "unsupported"
    TEMPORARILY_UNAVAILABLE = "temporarily_unavailable"
    DEGRADED = "degraded"
    DISABLED_BY_POLICY = "disabled_by_policy"

@dataclass(frozen=True, slots=True)
class DesktopEnvironment:
    host: str
    distribution_id: str
    distribution_name: str
    desktop_environment: str
    session_type: str
    graphical_session_detected: bool
    is_kali_linux: bool
    display_name: str | None = None
    wayland_display_name: str | None = None
    session_id: str | None = None
    session_bus_available: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "host": self.host, "distribution_id": self.distribution_id,
            "distribution_name": self.distribution_name,
            "desktop_environment": self.desktop_environment,
            "session_type": self.session_type,
            "graphical_session_detected": self.graphical_session_detected,
            "is_kali_linux": self.is_kali_linux,
            "display_name": self.display_name,
            "wayland_display_name": self.wayland_display_name,
            "session_id": self.session_id,
            "session_bus_available": self.session_bus_available,
        }

    def to_legacy_dict(self) -> dict[str, str | bool]:
        return {
            "host": self.host, "distribution_id": self.distribution_id,
            "distribution_name": self.distribution_name,
            "desktop_environment": self.desktop_environment,
            "session_type": self.session_type,
            "graphical_session_detected": self.graphical_session_detected,
            "is_kali_linux": self.is_kali_linux,
        }

@dataclass(frozen=True, slots=True)
class DesktopCapability:
    capability_id: str
    status: CapabilityStatus
    reason: str
    evidence: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"capability_id": self.capability_id, "status": self.status.value,
                "reason": self.reason, "evidence": list(self.evidence)}

@dataclass(frozen=True, slots=True)
class CapabilityReport:
    adapter_id: str
    adapter_version: str
    environment: DesktopEnvironment
    capabilities: tuple[DesktopCapability, ...]
    limitations: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"adapter_id": self.adapter_id, "adapter_version": self.adapter_version,
                "environment": self.environment.to_dict(),
                "capabilities": [x.to_dict() for x in self.capabilities],
                "limitations": list(self.limitations),
                "read_only": True, "actions_enabled": False}

@dataclass(frozen=True, slots=True)
class WindowBounds:
    x: int
    y: int
    width: int
    height: int

    def to_dict(self) -> dict[str, int]:
        return {"x": self.x, "y": self.y, "width": self.width, "height": self.height}

@dataclass(frozen=True, slots=True)
class WindowRef:
    window_id: str
    title: str
    app_id: str | None
    process_id: int | None
    bounds: WindowBounds | None
    visible: bool
    focused: bool | None
    evidence_source: str

    def to_dict(self) -> dict[str, Any]:
        return {"window_id": self.window_id, "title": self.title, "app_id": self.app_id,
                "process_id": self.process_id,
                "bounds": self.bounds.to_dict() if self.bounds else None,
                "visible": self.visible, "focused": self.focused,
                "evidence_source": self.evidence_source}

@dataclass(frozen=True, slots=True)
class DesktopSnapshot:
    adapter_id: str
    status: CapabilityStatus
    observed_at: str
    windows: tuple[WindowRef, ...]
    active_window_id: str | None
    message: str
    evidence: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"adapter_id": self.adapter_id, "status": self.status.value,
                "observed_at": self.observed_at,
                "windows": [x.to_dict() for x in self.windows],
                "active_window_id": self.active_window_id,
                "message": self.message, "evidence": list(self.evidence),
                "limitations": list(self.limitations),
                "read_only": True, "actions_enabled": False}
