# Следующая задача ORIGIN

Текущая цель: довести read-only desktop observation до проверяемой платформенной базы. Управление мышью/клавиатурой пока не реализуется.

## Каноническая база

- PR #17 Safe Skill Analysis / Integration v0 включён в main.
- PR #19 Skill Validation and Lifecycle Hardening включён в main.
- Main HEAD: `68f01cc6e757668cb4bd8581f57deb47355ca55e81eacb49530f02452ab84870`.
- PR #19 CI: `53146531311`, Python 3.11–3.14; 395 тестов на Python 3.14; setup, doctor, platform detection и TUI smoke test прошли.
- Post-merge main CI: `53146620512`, success.
- Текущий branch: `agent/gpt6/computer-observation-v0`; планируемый PR #20.

## PR #20 — Computer Observation v0

Реализовано в текущей ветке:
- Typed models: DesktopEnvironment, DesktopCapability, CapabilityReport, WindowBounds, WindowRef, DesktopSnapshot.
- Единственный детектор host/session; XDG_SESSION_TYPE имеет приоритет над DISPLAY (XWayland).
- Kali X11: bounded read-only window metadata через optional python-xlib; при отсутствии DISPLAY/package — честный status.
- Kali Wayland: capability reporting; никакого D-Bus portal invocation, ScreenCast session или consent dialog.
- macOS: non-prompting AXIsProcessTrusted / CGPreflightScreenCaptureAccess checks; CoreGraphics window metadata только при уже выданном Screen Recording permission.
- CLI: `python main.py desktop status`, `python main.py desktop observe`.
- Все input/window mutation capabilities disabled_by_policy; pixel capture disabled.
- Tests mock native interfaces; CI не требует X11/Wayland/macOS host.

Acceptance:
1. Python 3.11–3.14 tests pass.
2. Bootstrap setup, doctor, platform detection and TUI smoke pass.
3. No portal/TCC prompt, no subprocess, no root/uinput, no input actions.
4. Each unavailable/denied/unsupported capability remains explicitly labeled.
5. No UI observations are fabricated when adapter reports unavailable.

## PR #21 — Permission-gated reversible actions (future)

Only after PR #20 is accepted:
- Separate policy-gated action interface; no action method in read-only adapters.
- Explicit propose/approve/execute sequence.
- Allowlist and per-session consent; bounded reversible actions only.
- Verify postcondition after every action and persist provenance/events.
- Independent STOP outside ReasoningEngine, always available.
- No shell/root escalation, hidden uinput or permission bypass.
