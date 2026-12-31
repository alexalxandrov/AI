# Поддержка платформ Computer Control ORIGIN

Статус: целевые платформы выбраны; нативные адаптеры ещё не реализованы.

## 1. Утверждённый охват

Первая версия Computer Control должна поддерживать три среды:

1. Linux с X11.
2. Linux с Wayland.
3. macOS через нативные системные интерфейсы.

Windows не входит в первый целевой набор. Архитектура остаётся расширяемой, но не должна задерживать эти три адаптера попыткой сделать универсальный API для всех ОС.

Идентификаторы конфигурации:
- linux_x11;
- linux_wayland;
- macos.

Сам факт наличия платформы в конфигурации не означает, что адаптер реализован или разрешён. Статус каждой платформы и доступные capabilities определяются отдельно во время запуска.

## 2. Общий контракт DesktopAdapter

Верхний уровень ORIGIN не должен знать детали конкретной ОС. Каждый адаптер реализует общий контракт:

- detect_environment() — определить ОС, графическую сессию и доступные backend-компоненты;
- inspect_permissions() — сообщить о состоянии системных разрешений;
- list_capabilities() — вернуть фактически доступные операции;
- observe_desktop() — вернуть наблюдаемое состояние;
- list_windows() — перечислить окна, если платформа действительно предоставляет такую возможность;
- inspect_window() — получить доступные метаданные и UI-дерево выбранного окна;
- perform_action() — выполнить только типизированное действие, разрешённое Policy Gate;
- verify_state() — получить новое наблюдение для postcondition;
- stop() — прекратить сессию и заблокировать дальнейшие действия.

Адаптер возвращает CapabilityReport:
- platform_id и adapter_version;
- session_id и compositor/window server;
- разрешения и их источник;
- список поддерживаемых capabilities;
- ограничения и недоступные функции;
- время последней проверки.

Вызов неподдерживаемой capability всегда завершается явным статусом unsupported или permission_denied. Молчаливые обходные пути запрещены.

## 3. Linux X11

Предполагаемые механизмы:
- X11/Xlib для взаимодействия с X server;
- XTEST для синтеза отдельных событий мыши и клавиатуры;
- менеджер окон — через доступные протоколы и свойства конкретной среды;
- AT-SPI через D-Bus для семантического дерева UI, событий, ролей, имён, состояний и доступных действий;
- захват экрана через разрешённые механизмы текущей пользовательской сессии.

XTEST предоставляет низкоуровневую отправку событий, но не сообщает, что приложение выполнило ожидаемое действие. Поэтому после каждого изменения ORIGIN обязан заново наблюдать UI и проверять postcondition.

Список окон и управление ими зависят от window manager и окружения. Адаптер обязан проверить доступные возможности, а не предполагать наличие конкретного оконного менеджера.

## 4. Linux Wayland

Wayland изолирует приложения и не предоставляет обычному клиенту те же глобальные возможности захвата экрана и ввода, которые типичны для X11. Поэтому основной интеграционный путь:

- XDG Desktop Portal RemoteDesktop — создание пользовательской сессии, выбор устройств ввода и явное системное разрешение;
- XDG Desktop Portal ScreenCast — выбор источника захвата и предоставление потока;
- PipeWire — получение разрешённого потока экрана;
- EIS/libei — предпочтительный путь отправки событий, когда он поддерживается portal backend;
- AT-SPI/D-Bus — доступ к семантическому дереву тех приложений, которые его публикуют.

Создание и запуск RemoteDesktop-сессии может приводить к системному диалогу, где пользователь выбирает устройства и подтверждает доступ. ORIGIN не должен пытаться скрыть или обойти этот процесс.

Универсальный список всех окон и произвольное переключение между ними не гарантируются одинаково всеми Wayland-compositor. Дополнительная поддержка оконных операций может быть реализована как отдельные compositor-specific capabilities, но только при документированном интерфейсе и явном разрешении пользователя.

Если портал или compositor не поддерживает требуемую возможность, ORIGIN сообщает об этом и останавливается либо переходит в read-only режим. Нельзя незаметно переходить к системному вводу через uinput, root-права, фоновые демоны или инструменты, обходящие portal permission flow.

## 5. macOS

Предполагаемые механизмы:
- Accessibility API / AXUIElement — доступ к приложениям, окнам и элементам интерфейса, чтение атрибутов и выполнение поддерживаемых UI-действий;
- Core Graphics / CGEvent — генерация событий клавиатуры и мыши;
- ScreenCaptureKit — разрешённый захват экрана или выбранного пользователем источника;
- системные настройки Privacy & Security — выдача и отзыв необходимых разрешений.

Для работы могут потребоваться отдельные разрешения Accessibility и Screen Recording. ORIGIN должен показывать их фактическое состояние и просить пользователя выдать доступ штатными средствами macOS. Автоматическое предоставление этих разрешений, обход TCC и скрытый захват экрана запрещены.

Если приложение не предоставляет нужные accessibility-элементы, адаптер может сообщить о fallback-наблюдении с экрана, но действие по визуальным координатам допускается только при достаточной уверенности и выполнении правил подтверждения.

## 6. Нормализация окон и элементов

Общие структуры:
- WindowRef: platform, session, window_id, application_id, process_id, title, bounds, focused, observed_at, evidence_source;
- UIElementRef: element_id, role, label, bounds, enabled, visible, focused, parent_id, supported_actions, evidence_source;
- DesktopSnapshot: displays, windows, active_window, pointer, accessibility_state, capture_reference, observed_at.

Все координаты приводятся к единой модели с указанием масштаба, origin и display_id. Система обязана учитывать Retina scaling, несколько мониторов, разные разрешения и изменение геометрии окон. Координаты без свежего снимка и проверки элемента не считаются надёжным адресом действия.

## 7. Возможности могут различаться

Один адаптер может поддерживать screen.capture, но не window.list; другой — accessibility.tree, но не input.keyboard. Верхний уровень проверяет capability перед каждым использованием.

Примеры статусов:
- available;
- permission_required;
- permission_denied;
- unsupported;
- temporarily_unavailable;
- degraded;
- disabled_by_policy.

Платформа не считается поддерживаемой только потому, что ОС определена. Приёмка проводится отдельно для обнаружения окон, accessibility tree, захвата экрана, фокуса окна, клика, ввода, STOP и проверки результата.

## 8. Этапы реализации

1. Общий контракт адаптера, CapabilityReport и mock-тесты без реального ввода.
2. Обнаружение текущей ОС/сессии и read-only диагностика.
3. Linux X11: окна, AT-SPI, наблюдение, затем тестовый ввод.
4. Linux Wayland: AT-SPI и portal ScreenCast/RemoteDesktop, проверка реального compositor.
5. macOS: AXUIElement, разрешения TCC, ScreenCaptureKit и CGEvent.
6. Единый набор conformance-тестов для всех адаптеров.
7. Безопасные обратимые действия с подтверждением.
8. Ограниченная автономность на allowlist после успешной проверки.

Фактический порядок Linux X11/Wayland может уточняться после выбора тестового desktop environment; целевой охват Linux X11 + Linux Wayland + macOS уже зафиксирован.

## 9. Официальные технические источники

- [XDG Desktop Portal — RemoteDesktop](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.RemoteDesktop.html)
- [XDG Desktop Portal — ScreenCast](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.ScreenCast.html)
- [Ubuntu Desktop — Accessibility Stack / AT-SPI](https://ubuntu.com/desktop/docs/en/latest/explanation/accessibility-stack/)
- [X.Org — XTEST](https://www.x.org/docs/Xext/xtest.pdf)
- [Apple — AXUIElement](https://developer.apple.com/documentation/applicationservices/axuielement_h)
- [Apple — CGEvent](https://developer.apple.com/documentation/coregraphics/cgevent)
- [Apple — ScreenCaptureKit](https://developer.apple.com/documentation/ScreenCaptureKit)
- [Apple Support — Allow accessibility apps to access your Mac](https://support.apple.com/guide/mac-help/allow-accessibility-apps-to-access-your-mac-mh43185/mac)
