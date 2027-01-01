# Computer Observation v0

## Scope

This version provides read-only environment detection, capability reporting and window metadata observation. It is not a computer-control executor.

## CLI

- `python main.py desktop status` — reports platform and capability statuses without opening a desktop connection or portal session.
- `python main.py desktop observe` — explicitly requests read-only metadata from the selected adapter.

## Capability states

`available`, `permission_required`, `permission_denied`, `unsupported`, `temporarily_unavailable`, `degraded` and `disabled_by_policy` are distinct. No fallback may turn a missing permission or unsupported backend into an available capability.

## Adapter behavior

### Kali X11

Uses XDG_SESSION_TYPE, DISPLAY and optional python-xlib detection. On explicit observe, queries visible top-level window metadata, active-window EWMH property, geometry, title, class and optional PID. Limits enumeration to 256 windows and title length to 512 characters. If python-xlib or DISPLAY is missing, the capability is reported honestly; no package install occurs.

No XTEST, screenshot pixels, pointer/keyboard events, shell or window-mutation APIs are used.

### Kali Wayland

Reports the session bus as an environment hint only. It does not call D-Bus or XDG portal methods. ScreenCast remains permission_required until a future explicit, user-selected portal flow. Global window enumeration is unsupported in this version; RemoteDesktop input is disabled by policy.

### macOS

Uses `AXIsProcessTrusted()` and `CGPreflightScreenCaptureAccess()` only as non-prompting checks. If Screen Recording has already been authorized, `CGWindowListCopyWindowInfo` may return bounded window metadata. No TCC request function is called, no screenshot pixels are copied, and focused-window detection is not claimed.

## Security boundaries

- No click, keypress, type, drag, shortcut, clipboard write, window move/resize/close or other action.
- No root, sudo, uinput or hidden daemon.
- No D-Bus portal session or permission dialog is initiated.
- No TCC prompt is requested.
- No subprocess or external command is invoked.
- No screen pixels are captured.
- No optional dependency is automatically installed.
- An explicit CLI command is required; no background observation loop is started.
