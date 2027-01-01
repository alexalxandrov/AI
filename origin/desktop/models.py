"""Typed, normalized models for read-only desktop observation."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Mapping


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _clean_text(value: Any, field_name: str, *, maximum: int = 512, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string.")
    if not allow_empty and not value.strip():
        raise ValueError(f"{field_name} must not be empty.")
    if len(value) > maximum or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError(f"{field_name} exceeds the size limit or contains control characters.")
    return value.strip()


class DesktopPlatform(str, Enum):
    LINUX_X11 = "linux_x11"
    LINUX_WAYLAND = "linux_wayland"
    MACOS = "macos"
    UNSUPPORTED = "unsupported"


class CapabilityStatus(str, Enum):
    AVAILABLE = "available"
    PERMISSION_REQUIRED = "permission_required"
    PERMISSION_DENIED = "permission_denied"
    UNSUPPORTED = "unsupported"
    TEMPORARILY_UNAVAILABLE = "temporarily_unavailable"
    DEGRADED = "degraded"
    DISABLED_BY_POLICY = "disabled_by_policy"


@dataclass(frozen=True, slots=True)
class DesktopEnvironment:
    platform_id: DesktopPlatform
    host: str
    distribution_id: str
    desktop_environment: str
    session_type: str
    session_id: str
    graphical_session_detected: bool
    display_server: str | None = None
    compositor: str | None = None
    details: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "platform_id", DesktopPlatform(self.platform_id))
        for name in ("host", "distribution_id", "desktop_environment", "session_type", "session_id"):
            object.__setattr__(self, name, _clean_text(getattr(self, name), name, maximum=256))
        if self.display_server is not None:
            object.__setattr__(self, "display_server", _clean_text(self.display_server, "display_server", maximum=128))
        if self.compositor is not None:
            object.__setattr__(self, "compositor", _clean_text(self.compositor, "compositor", maximum=256))
        if not isinstance(self.graphical_session_detected, bool):
            raise TypeError("graphical_session_detected must be a boolean.")
        checked: dict[str, str] = {}
        for key, value in self.details.items():
            checked[_clean_text(key, "details key", maximum=64)] = _clean_text(
                value, f"details[{key}]", maximum=256, allow_empty=True,
            )
        object.__setattr__(self, "details", checked)

    def to_dict(self) -> dict[str, Any]:
        return {
            "platform_id": self.platform_id.value,
            "host": self.host,
            "distribution_id": self.distribution_id,
            "desktop_environment": self.desktop_environment,
            "session_type": self.session_type,
            "session_id": self.session_id,
            "graphical_session_detected": self.graphical_session_detected,
            "display_server": self.display_server,
            "compositor": self.compositor,
            "details": dict(self.details),
        }


@dataclass(frozen=True, slots=True)
class CapabilityEntry:
    capability_id: str
    status: CapabilityStatus
    explanation: str
    evidence: tuple[str, ...] = ()
    permission: str | None = None
    read_only: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "capability_id", _clean_text(self.capability_id, "capability_id", maximum=128))
        object.__setattr__(self, "status", CapabilityStatus(self.status))
        object.__setattr__(self, "explanation", _clean_text(self.explanation, "explanation", maximum=1000))
        object.__setattr__(self, "evidence", tuple(
            _clean_text(item, "evidence item", maximum=500) for item in self.evidence
        ))
        if self.permission is not None:
            object.__setattr__(self, "permission", _clean_text(self.permission, "permission", maximum=256))
        if not isinstance(self.read_only, bool):
            raise TypeError("read_only must be a boolean.")
        if self.status is CapabilityStatus.DISABLED_BY_POLICY and self.read_only:
            raise ValueError("Disabled mutation capabilities must not be marked read_only.")

    def to_dict(self) -> dict[str, Any]:
        return {
            "capability_id": self.capability_id,
            "status": self.status.value,
            "explanation": self.explanation,
            "evidence": list(self.evidence),
            "permission": self.permission,
            "read_only": self.read_only,
        }


@dataclass(frozen=True, slots=True)
class CapabilityReport:
    platform_id: DesktopPlatform
    adapter_id: str
    adapter_version: str
    checked_at: datetime
    environment: DesktopEnvironment
    capabilities: tuple[CapabilityEntry, ...]
    limitations: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "platform_id", DesktopPlatform(self.platform_id))
        object.__setattr__(self, "adapter_id", _clean_text(self.adapter_id, "adapter_id", maximum=128))
        object.__setattr__(self, "adapter_version", _clean_text(self.adapter_version, "adapter_version", maximum=32))
        if not isinstance(self.checked_at, datetime):
            raise TypeError("checked_at must be a datetime.")
        object.__setattr__(self, "capabilities", tuple(self.capabilities))
        if len({item.capability_id for item in self.capabilities}) != len(self.capabilities):
            raise ValueError("CapabilityReport cannot contain duplicate capability IDs.")
        object.__setattr__(self, "limitations", tuple(
            _clean_text(item, "limitation", maximum=1000) for item in self.limitations
        ))
        if self.environment.platform_id is not self.platform_id:
            raise ValueError("CapabilityReport platform_id must match its environment.")

    def get(self, capability_id: str) -> CapabilityEntry | None:
        return next((item for item in self.capabilities if item.capability_id == capability_id), None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "platform_id": self.platform_id.value,
            "adapter_id": self.adapter_id,
            "adapter_version": self.adapter_version,
            "checked_at": self.checked_at.isoformat(),
            "environment": self.environment.to_dict(),
            "capabilities": [item.to_dict() for item in self.capabilities],
            "limitations": list(self.limitations),
        }


@dataclass(frozen=True, slots=True)
class WindowBounds:
    x: float
    y: float
    width: float
    height: float
    display_id: str | None = None
    scale_factor: float = 1.0

    def __post_init__(self) -> None:
        import math
        for name in ("x", "y", "width", "height", "scale_factor"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{name} must be a finite number.")
        if self.width < 0 or self.height < 0 or self.scale_factor <= 0:
            raise ValueError("Window dimensions must be non-negative and scale_factor positive.")
        if self.display_id is not None:
            object.__setattr__(self, "display_id", _clean_text(self.display_id, "display_id", maximum=128))

    def to_dict(self) -> dict[str, Any]:
        return {
            "x": self.x, "y": self.y, "width": self.width, "height": self.height,
            "display_id": self.display_id, "scale_factor": self.scale_factor,
        }


@dataclass(frozen=True, slots=True)
class WindowRef:
    window_id: str
    platform_id: DesktopPlatform
    session_id: str
    application_id: str | None
    process_id: int | None
    title: str
    bounds: WindowBounds | None
    focused: bool | None
    observed_at: datetime
    evidence_source: str

    def __post_init__(self) -> None:
        for name, maximum in (
            ("window_id", 256), ("session_id", 256), ("title", 1024),
            ("evidence_source", 256),
        ):
            object.__setattr__(self, name, _clean_text(getattr(self, name), name, maximum=maximum, allow_empty=name == "title"))
        object.__setattr__(self, "platform_id", DesktopPlatform(self.platform_id))
        if self.application_id is not None:
            object.__setattr__(self, "application_id", _clean_text(self.application_id, "application_id", maximum=512))
        if self.process_id is not None and (
            isinstance(self.process_id, bool) or not isinstance(self.process_id, int) or self.process_id < 0
        ):
            raise ValueError("process_id must be a non-negative integer or None.")
        if self.focused is not None and not isinstance(self.focused, bool):
            raise TypeError("focused must be a boolean or None.")
        if not isinstance(self.observed_at, datetime):
            raise TypeError("observed_at must be a datetime.")

    def to_dict(self) -> dict[str, Any]:
        return {
            "window_id": self.window_id, "platform_id": self.platform_id.value,
            "session_id": self.session_id, "application_id": self.application_id,
            "process_id": self.process_id, "title": self.title,
            "bounds": self.bounds.to_dict() if self.bounds else None,
            "focused": self.focused, "observed_at": self.observed_at.isoformat(),
            "evidence_source": self.evidence_source,
        }


@dataclass(frozen=True, slots=True)
class UIElementRef:
    element_id: str
    role: str
    label: str
    bounds: WindowBounds | None
    enabled: bool | None
    visible: bool | None
    focused: bool | None
    parent_id: str | None
    supported_actions: tuple[str, ...]
    evidence_source: str

    def __post_init__(self) -> None:
        for name in ("element_id", "role", "label", "evidence_source"):
            object.__setattr__(self, name, _clean_text(
                getattr(self, name), name, maximum=512, allow_empty=name == "label",
            ))
        if self.parent_id is not None:
            object.__setattr__(self, "parent_id", _clean_text(self.parent_id, "parent_id", maximum=512))
        object.__setattr__(self, "supported_actions", tuple(
            _clean_text(item, "supported action", maximum=128) for item in self.supported_actions
        ))
        for name in ("enabled", "visible", "focused"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, bool):
                raise TypeError(f"{name} must be a boolean or None.")

    def to_dict(self) -> dict[str, Any]:
        return {
            "element_id": self.element_id, "role": self.role, "label": self.label,
            "bounds": self.bounds.to_dict() if self.bounds else None,
            "enabled": self.enabled, "visible": self.visible, "focused": self.focused,
            "parent_id": self.parent_id, "supported_actions": list(self.supported_actions),
            "evidence_source": self.evidence_source,
        }


@dataclass(frozen=True, slots=True)
class DesktopSnapshot:
    platform_id: DesktopPlatform
    session_id: str
    observed_at: datetime
    windows: tuple[WindowRef, ...]
    active_window_id: str | None = None
    ui_elements: tuple[UIElementRef, ...] = ()
    displays: tuple[Mapping[str, Any], ...] = ()
    accessibility_state: CapabilityStatus = CapabilityStatus.UNSUPPORTED
    capture_reference: str | None = None
    evidence_source: str = "read_only_adapter"

    def __post_init__(self) -> None:
        object.__setattr__(self, "platform_id", DesktopPlatform(self.platform_id))
        object.__setattr__(self, "session_id", _clean_text(self.session_id, "session_id", maximum=256))
        object.__setattr__(self, "accessibility_state", CapabilityStatus(self.accessibility_state))
        if not isinstance(self.observed_at, datetime):
            raise TypeError("observed_at must be a datetime.")
        object.__setattr__(self, "windows", tuple(self.windows))
        object.__setattr__(self, "ui_elements", tuple(self.ui_elements))
        if self.active_window_id is not None:
            object.__setattr__(self, "active_window_id", _clean_text(self.active_window_id, "active_window_id", maximum=256))
        if self.capture_reference is not None:
            object.__setattr__(self, "capture_reference", _clean_text(self.capture_reference, "capture_reference", maximum=512))
        object.__setattr__(self, "evidence_source", _clean_text(self.evidence_source, "evidence_source", maximum=256))
        window_ids = {window.window_id for window in self.windows}
        if self.active_window_id is not None and self.active_window_id not in window_ids:
            raise ValueError("active_window_id must identify a WindowRef in this snapshot.")
        for window in self.windows:
            if window.platform_id is not self.platform_id or window.session_id != self.session_id:
                raise ValueError("All WindowRefs must belong to the snapshot platform and session.")

    def to_dict(self) -> dict[str, Any]:
        return {
            "platform_id": self.platform_id.value,
            "session_id": self.session_id,
            "observed_at": self.observed_at.isoformat(),
            "windows": [item.to_dict() for item in self.windows],
            "active_window_id": self.active_window_id,
            "ui_elements": [item.to_dict() for item in self.ui_elements],
            "displays": [dict(item) for item in self.displays],
            "accessibility_state": self.accessibility_state.value,
            "capture_reference": self.capture_reference,
            "evidence_source": self.evidence_source,
        }


class DesktopObservationError(RuntimeError):
    """Base error raised when a requested read-only observation cannot be performed."""


class CapabilityUnavailableError(DesktopObservationError):
    """The required capability is not currently available under the reported policy."""
