"""Read-only desktop observation and capability reporting."""

from .adapters import (
    MacOSAdapter,
    PythonXlibWindowProvider,
    WaylandAdapter,
    X11Adapter,
    create_desktop_adapter,
    probe_wayland_portal,
)
from .base import (
    ADAPTER_VERSION,
    DesktopAdapter,
    UnsupportedDesktopAdapter,
    detect_desktop_environment,
    read_os_release,
)
from .models import (
    CapabilityEntry,
    CapabilityReport,
    CapabilityStatus,
    CapabilityUnavailableError,
    DesktopEnvironment,
    DesktopObservationError,
    DesktopPlatform,
    DesktopSnapshot,
    UIElementRef,
    WindowBounds,
    WindowRef,
)

__all__ = [
    "ADAPTER_VERSION",
    "CapabilityEntry",
    "CapabilityReport",
    "CapabilityStatus",
    "CapabilityUnavailableError",
    "DesktopAdapter",
    "DesktopEnvironment",
    "DesktopObservationError",
    "DesktopPlatform",
    "DesktopSnapshot",
    "MacOSAdapter",
    "PythonXlibWindowProvider",
    "UIElementRef",
    "UnsupportedDesktopAdapter",
    "WaylandAdapter",
    "WindowBounds",
    "WindowRef",
    "X11Adapter",
    "create_desktop_adapter",
    "detect_desktop_environment",
    "probe_wayland_portal",
    "read_os_release",
]
