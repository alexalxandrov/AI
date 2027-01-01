# Desktop Capability Reporting / Read-only Observation v0

## Цель

`origin.desktop` предоставляет единый typed API для обнаружения платформы, capability reporting и read-only наблюдения окон текущей графической сессии. Root entrypoint остаётся `main.py`.

v0 не управляет компьютером: нет кликов, ввода текста, смены фокуса/окон, клавиатурных или мышиных событий, shell, subprocess, uinput, root escalation или permission bypass. Возможности действий явно отображаются как `disabled_by_policy`.

## Общий контракт

- `DesktopEnvironment` фиксирует platform ID, ОС, distribution ID, DE, session type/ID, display server и ограниченные признаки наличия X11/Wayland/DBus env.
- `CapabilityReport` содержит adapter ID/version, timestamp, environment, capabilities и ограничения.
- `CapabilityEntry` использует единые статусы: available, permission_required, permission_denied, unsupported, temporarily_unavailable, degraded и disabled_by_policy.
- `DesktopSnapshot` хранит только наблюдавшиеся данные: windows, optional UI elements/displays, active window ID, timestamp и evidence source.
- `WindowRef` содержит platform/session-scoped ID, application, PID, title, bounds, optional focus state, observation time and source.
- Snapshot rejects WindowRefs from another platform/session and active_window_id not present in the snapshot.
- Read-only adapters expose no action-specific methods; inherited `perform_action` always raises `CapabilityUnavailableError`.

## Platform detection

`detect_desktop_environment` checks explicit `XDG_SESSION_TYPE` first. It only falls back to `WAYLAND_DISPLAY` or `DISPLAY` when that setting is absent; presence of XWayland `DISPLAY` does not turn a declared Wayland session into X11. macOS is recognized as native Quartz session.

`/etc/os-release` is read as data; it is never sourced or executed. Detection does not connect to servers or prompt for permissions.

## Kali Linux / X11

Adapter ID: `desktop.linux.x11`.

- Optional `python-xlib` provider opens the existing X display and reads EWMH client-list/root-window metadata.
- Queries visible client windows only, bounded to a maximum of 512 records.
- Reads window title, WM_CLASS, PID, bounds and active window where available.
- It never calls XTEST, XSendEvent or any input method.
- If python-xlib is absent, display connection fails, or X11 session variables are unavailable, capability is unsupported/temporarily_unavailable and no package is installed.
- Accessibility tree (AT-SPI) and screen capture are not implemented in v0 and are reported unsupported.

## Kali Linux / Wayland

Adapter ID: `desktop.linux.wayland`.

- Detects session bus and passively checks for the XDG Desktop Portal service file.
- ScreenCast/RemoteDesktop are reported permission_required when a portal service is discoverable; otherwise temporarily_unavailable. No Request method is called and no permission dialog is opened.
- Portable global window enumeration is not guaranteed by Wayland and is reported unsupported in v0.
- AT-SPI tree traversal and screen capture are not implemented.
- No compositor-private APIs, uinput, root or environment manipulation is used.

A later opt-in flow may request a user-approved portal session, but that is outside this PR.

## macOS / Quartz

Adapter ID: `desktop.macos`.

- Optional PyObjC Quartz/ApplicationServices provider checks the availability of `CGWindowListCopyWindowInfo`.
- Window metadata is enumerated read-only; focus state is not inferred.
- `AXIsProcessTrusted` and `CGPreflightScreenCaptureAccess` are preflight-only checks; no TCC prompt is initiated.
- If Screen Recording preflight is false, window metadata is reported degraded because visibility/title data may be restricted.
- Accessibility tree can be reported permission_required if TCC trust is absent, but traversal itself is not implemented in v0. If permission is present, it remains unsupported rather than claiming an unimplemented provider.
- Screen capture remains permission_required if preflight is false and unsupported if permission is present, because pixel capture is not implemented in v0.

## CLI

Capability report:

    python main.py desktop capabilities

Read-only window snapshot:

    python main.py desktop observe

The capability command exits successfully with a report even when some capabilities are unavailable. The observation command returns exit code 2 if window listing is not actually available; it never returns an empty list as a substitute for missing permission/provider.

## Policy

Always disabled in v0:
- desktop.pointer_click
- desktop.keyboard_input
- desktop.text_entry
- desktop.window_focus

No runtime grants, user consent or policy exceptions can override these entries in this release. STOP remains a future independent mechanism and must never depend on the reasoning/runtime loop.

## Test strategy

Unit tests use injected fake X11/Mac providers and portal probes. They cover environment precedence, capability statuses, provider failures, permission preflight without prompts, snapshot identity validation and disabled actions. CI matrix additionally runs setup, doctor, runtime platform detection and TUI smoke on Python 3.11–3.14.

## Known limitations

- X11 window inventory depends on optional python-xlib and the active DISPLAY server.
- Wayland window listing is not implemented; portal presence is only a preflight indicator and is not proof that a consent session is active.
- macOS metadata may be incomplete without Screen Recording; AX tree and screenshot capture are not implemented.
- No cross-platform UIElement tree is available yet.
- No desktop action capability is enabled in v0.
