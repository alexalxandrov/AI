# Поддержка платформ Computer Control ORIGIN

Статус: целевые платформы выбраны; нативные адаптеры ещё не реализованы.

## 1. Утверждённый охват

Первая линейка:
1. Kali Linux с X11.
2. Kali Linux с Wayland.
3. macOS.

Windows не входит в первый целевой набор. Каждая среда получает отдельный нативный адаптер, общий контракт и собственные conformance-тесты. Наличие платформы в конфигурации не означает, что адаптер уже реализован или разрешён.

## 2. Общий контракт DesktopAdapter

Методы: detect_environment(), inspect_permissions(), list_capabilities(), observe_desktop(), list_windows(), inspect_window(), perform_action(), verify_state(), stop().

Адаптер возвращает CapabilityReport: platform_id, adapter_version, session_id, compositor/window server, permission state, available capabilities, ограничения и время проверки.

Неподдерживаемая возможность возвращает unsupported или permission_denied. Молчаливые обходные пути запрещены.

## 3. Linux X11

- X11/Xlib для взаимодействия с X server.
- XTEST для синтеза событий мыши и клавиатуры.
- AT-SPI/D-Bus для семантического дерева UI.
- Оконный менеджер и свойства окон зависят от среды.

XTEST отправляет события, но не доказывает выполнение действия приложением. После каждого изменения требуется новое наблюдение и проверка postcondition.

## 4. Linux Wayland

- XDG Desktop Portal RemoteDesktop — пользовательская сессия управления.
- XDG Desktop Portal ScreenCast — выбор разрешённого источника экрана.
- PipeWire — получение предоставленного потока.
- EIS/libei — ввод, когда поддерживается portal backend.
- AT-SPI/D-Bus — семантическое дерево приложений, которые его предоставляют.

RemoteDesktop/ScreenCast могут потребовать системного диалога и явного согласия. Нельзя его обходить. Глобальный список окон и произвольное управление окнами не гарантируются одинаково всеми compositor.

Нельзя незаметно переходить к root/uinput, фоновым демонам или обходам portal permission flow. Если capability недоступна, ORIGIN сообщает об этом и остаётся в read-only режиме либо останавливается.

## 5. macOS

- AXUIElement — accessibility-дерево и поддерживаемые действия.
- CGEvent — события клавиатуры и мыши.
- ScreenCaptureKit — разрешённый захват экрана.
- Accessibility и Screen Recording permissions выдаются пользователем через системные настройки.

Нельзя автоматически выдавать разрешения, обходить TCC или скрытно захватывать экран.

## 6. Нормализация

WindowRef: platform, session, window_id, application_id, process_id, title, bounds, focused, observed_at, evidence_source.

UIElementRef: element_id, role, label, bounds, enabled, visible, focused, parent_id, supported_actions, evidence_source.

DesktopSnapshot: displays, windows, active_window, pointer, accessibility_state, capture_reference, observed_at.

Координаты включают display_id, масштаб и origin. Учитываются Retina scaling, несколько мониторов и изменения геометрии. Координаты без свежего наблюдения не являются надёжной целью.

## 7. Статусы capabilities

available, permission_required, permission_denied, unsupported, temporarily_unavailable, degraded, disabled_by_policy.

Платформа не считается поддерживаемой только потому, что определена ОС. Отдельно принимаются обнаружение окон, accessibility tree, screen capture, focus, click, input, STOP и проверка результата.

## 8. Этапы

1. Общий контракт и mock-тесты.
2. Обнаружение ОС/сессии и read-only диагностика.
3. Kali X11: окна, AT-SPI, наблюдение, тестовый ввод.
4. Kali Wayland: AT-SPI и portal ScreenCast/RemoteDesktop.
5. macOS: AXUIElement, TCC, ScreenCaptureKit и CGEvent.
6. Общие conformance-тесты.
7. Безопасные обратимые действия с подтверждением.
8. Ограниченная автономность на allowlist.

## 9. Официальные технические источники

- XDG Desktop Portal RemoteDesktop: https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.RemoteDesktop.html
- XDG Desktop Portal ScreenCast: https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.ScreenCast.html
- Ubuntu AT-SPI: https://ubuntu.com/desktop/docs/en/latest/explanation/accessibility-stack/
- X.Org XTEST: https://www.x.org/docs/Xext/xtest.pdf
- Apple AXUIElement: https://developer.apple.com/documentation/applicationservices/axuielement_h
- Apple CGEvent: https://developer.apple.com/documentation/coregraphics/cgevent
- Apple ScreenCaptureKit: https://developer.apple.com/documentation/ScreenCaptureKit

## 10. Kali Linux: первичная среда разработки

Kali Linux — основная Linux-машина проекта. Первичное тестирование должно обнаруживать фактические DE и session type, не полагаясь на defaults дистрибутива.

Официальная документация Kali указывает:
- Xfce — desktop по умолчанию; Xfce использует X11.
- GNOME в Kali 2025.4 перешёл на Wayland как default и единственный display server.
- KDE использует Wayland по умолчанию с Kali 2023.1; в документации описан выбор Plasma X11.

Для точного обнаружения:
- дистрибутив: /etc/os-release;
- тип сессии: XDG_SESSION_TYPE;
- DE: XDG_CURRENT_DESKTOP, XDG_SESSION_DESKTOP или DESKTOP_SESSION;
- DISPLAY и WAYLAND_DISPLAY — дополнительные признаки. DISPLAY в Wayland может означать XWayland, а не X11-сессию.

Ручная read-only диагностика:

    cat /etc/os-release
    printf 'SESSION=%s
' "$XDG_SESSION_TYPE"
    printf 'DESKTOP=%s
' "$XDG_CURRENT_DESKTOP"
    printf 'DISPLAY=%s
' "$DISPLAY"
    printf 'WAYLAND_DISPLAY=%s
' "$WAYLAND_DISPLAY"

Официальные источники:
- https://www.kali.org/docs/general-use/wayland/
- https://www.kali.org/docs/introduction/what-image-to-download/


## Implemented read-only observation v0

The current implementation is intentionally narrower than the future Computer Control plan:

| Target | Capability reporting | Read-only observation | Not implemented |
|---|---|---|---|
| Kali Linux X11 | Detects XDG session, DISPLAY and optional python-xlib availability | Bounded list of visible top-level window metadata via Xlib | Screenshot pixels, AT-SPI tree traversal, XTEST/input, window mutation |
| Kali Linux Wayland | Reports session bus hint and ScreenCast consent requirement | Returns an explicit permission-required/unavailable state without opening a portal | Global window enumeration, PipeWire capture, RemoteDesktop/EIS input |
| macOS | Non-prompting AX trust and Screen Recording preflight checks | CoreGraphics window metadata after Screen Recording preflight succeeds | Pixel capture, AX actions, pointer/keyboard events, focused-window determination |

`python main.py desktop status` does not connect to the desktop server or create a portal session. `python main.py desktop observe` is an explicit read-only request. X11 window enumeration is bounded to 256 records and titles to 512 characters. Optional packages are detected lazily; no package is installed automatically.

The macOS adapter calls `AXIsProcessTrusted()` and `CGPreflightScreenCaptureAccess()` only as non-prompting checks; it never calls a TCC request function. Screen Recording permission must already be granted before `CGWindowListCopyWindowInfo` is queried. The adapter returns metadata only, not image data.

The Wayland adapter deliberately does not call `CreateSession`, `SelectSources`, `Start`, `OpenPipeWireRemote` or RemoteDesktop methods. Those require an explicit user-selected and consented flow. No permission dialog is initiated by ORIGIN.

All adapters report `pointer_input`, `keyboard_input` and `window_mutation` as `disabled_by_policy`; screen capture is also disabled in v0. A capability marked `unsupported` or `permission_required` must not be promoted to `available` by inference or fallback.

API references:
- XDG ScreenCast: https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.ScreenCast.html
- XDG RemoteDesktop: https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.RemoteDesktop.html
- Apple Accessibility trust checks: https://developer.apple.com/documentation/applicationservices/axistrusted
- Apple CoreGraphics window metadata: https://developer.apple.com/documentation/coregraphics/cgwindowlistcopywindowinfo
