# Дорожная карта ORIGIN

Переход между этапами определяется критериями приёмки, а не календарём. Подробная общая модель: docs/MASTER_PLAN.md.

## Этап 0 — Конституция и bootstrap [выполнен базовый объём]

- Конституция, требования, архитектура и правила для ИИ-разработчиков.
- Корневой main.py, setup, doctor, русский TUI.
- Журнал фактических событий.
- Импорт Markdown в inbox и реестр pending_review.
- Базовые unit tests.

## Этап 1 — Формат данных и фундамент ядра [следующий]

- Typed TaskEnvelope, TaskGraph, Node, OperationRecord, VerificationRecord, ProvenanceRecord.
- Event Bus с task_id/correlation_id, ограниченной очередью и воспроизводимым журналом.
- SQLite и миграции.
- Точная арифметика, AST выражений и базовый Symbolic Engine.
- Независимые проверки и контрпримеры.
- Первые детерминированные benchmarks.

Приёмка: ORIGIN решает ограниченный класс задач, выдаёт трассу фактических операций и корректно отказывает на неподдерживаемых входах.

## Этап 2 — Reasoning Orchestrator

- Декомпозиция задач в DAG.
- Несколько стратегий, гипотезы и альтернативные ветви.
- Search/backtracking; затем сравнительные эксперименты с Beam Search/MCTS.
- Бюджет вычислений, pause/resume/cancel и критерии остановки.
- Stream/Graph/Verify/Provenance в TUI.

## Этап 3 — Русский язык

- Собственная токенизация, лексикон, морфология, синтаксис и семантическое представление.
- Русские формулировки математических и логических задач.
- Генерация понятных ответов из структурированных результатов.
- Отдельные тесты понимания, reasoning и генерации.

## Этап 4 — Skills и память

- Полный декларативный Skill Schema и жизненный цикл.
- Сопоставление Skills с capabilities и engines.
- SQLite-память, происхождение знаний, версии и устаревание.
- Интеграционные предложения и тестовые кандидаты навыков.

## Этап 5 — Agent Factory

- Контракт агента, минимальные capabilities и отдельная память.
- Сборка агента из существующих модулей.
- Изоляция, лимиты, тестирование и benchmark.
- Генерация кода-кандидата только в sandbox.

## Этап 6 — Self-Improvement и Neural Engine

- Измеримый цикл улучшения, независимые benchmarks и rollback.
- Эволюционная оптимизация объяснимых параметров.
- Собственные нейросетевые архитектуры — только после базовой линии и оценки полезности.
- Запреты на Gradient Descent, pretrained weights и corpus training сохраняются.

## Этап 7 — Computer Control: три платформы

### 7.1 Общий контракт
- DesktopAdapter, CapabilityReport, WindowRef, UIElementRef, DesktopSnapshot.
- Platform detection и permission diagnostics.
- Mock adapters и conformance-тесты.
- Управление выключено по умолчанию.

### 7.2 Linux X11
- Окна и доступные свойства оконной среды.
- AT-SPI/D-Bus для семантического UI.
- Наблюдение экрана.
- XTEST для тестового ввода.
- Проверка postconditions и STOP.

### 7.3 Linux Wayland
- AT-SPI/D-Bus.
- XDG Desktop Portal ScreenCast и RemoteDesktop.
- PipeWire и EIS/libei, если поддерживаются конкретной средой.
- Тесты разрешений, выбранных пользователем источников и ограниченного списка окон.
- Без root/uinput обходных механизмов.

### 7.4 macOS
- AXUIElement для UI tree и accessibility actions.
- ScreenCaptureKit для разрешённого захвата.
- CGEvent для разрешённого ввода.
- Проверка Accessibility и Screen Recording permissions.
- Тесты отзыва разрешений и postconditions.

### 7.5 Общая приёмка
- Read-only observe на каждой платформе.
- Затем suggest и confirm для обратимых действий.
- Тесты multi-window, stale evidence, неправильного фокуса, denial, timeout и STOP.
- Ограниченная автономность только после проверки каждой capability.

## Этап 8 — Интеграция платформы

Связать reasoning, язык, память, skills, агенты, self-improvement и computer control. Релиз только после сквозных benchmarks, аудита безопасности, проверки восстановления и воспроизводимости.
