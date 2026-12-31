# Дорожная карта ORIGIN

Переход между этапами определяется критериями приёмки, а не календарём. Подробная модель: docs/MASTER_PLAN.md.

## Этап 0 — Конституция, bootstrap и handoff [основа выполнена]

- Конституция, требования, архитектура и правила для ИИ-разработчиков.
- Корневой main.py, setup, doctor, русский TUI.
- Журнал фактических событий и импорт Markdown в pending_review.
- Переносимый handoff для ChatGPT, Claude и других агентов.
- Kali Linux — основная Linux-среда; DE/session обнаруживаются автоматически.
- Полная повторная проверка последнего коммита обязательна.

## Этап 0.1 — Read-only platform detection

- Определение Linux-дистрибутива по /etc/os-release.
- Определение desktop environment и X11/Wayland по переменным сессии.
- CLI-команда python main.py platform.
- Диагностика без установки пакетов, root и изменения системы.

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
- Search/backtracking; затем сравнение Beam Search/MCTS.
- Бюджет вычислений, pause/resume/cancel и критерии остановки.
- Stream/Graph/Verify/Provenance в TUI.

## Этап 3 — Русский язык

- Собственная токенизация, лексикон, морфология, синтаксис и семантическое представление.
- Русские формулировки математических и логических задач.
- Генерация объяснений из структурированных результатов.
- Отдельные тесты понимания, reasoning и генерации.

## Этап 4 — Skills и память

- Полный декларативный Skill Schema и жизненный цикл.
- Сопоставление Skills с capabilities и engines.
- SQLite-память, provenance знаний, версии и устаревание.
- Интеграционные предложения и тестовые кандидаты навыков.

## Этап 5 — Agent Factory

- Контракт агента, минимальные capabilities и отдельная память.
- Сборка агента из проверенных компонентов.
- Изоляция, лимиты, тестирование и benchmark.
- Генерация кода-кандидата только в sandbox.

## Этап 6 — Self-Improvement и Neural Engine

- Измеримый цикл улучшения, независимые benchmarks и rollback.
- Эволюционная оптимизация объяснимых параметров.
- Собственные нейросетевые архитектуры после измеримой baseline.
- Запреты на Gradient Descent, pretrained weights и corpus training сохраняются.

## Этап 7 — Computer Control: три платформы

### 7.1 Общий контракт
DesktopAdapter, CapabilityReport, WindowRef, UIElementRef, DesktopSnapshot; обнаружение платформы и разрешений; mock adapters; управление выключено по умолчанию.

### 7.2 Kali Linux X11
Окна и доступные свойства оконной среды; AT-SPI/D-Bus; наблюдение экрана; XTEST для тестового ввода; проверка postconditions и STOP.

### 7.3 Kali Linux Wayland
AT-SPI/D-Bus; XDG Desktop Portal ScreenCast/RemoteDesktop; PipeWire и EIS/libei, если поддерживаются; тесты разрешений и ограничений compositor; без root/uinput обходов.

### 7.4 macOS
AXUIElement; ScreenCaptureKit; CGEvent; проверка Accessibility и Screen Recording permissions; тесты отзыва разрешений и postconditions.

### 7.5 Общая приёмка
Read-only observe на каждой платформе, затем suggest и confirm для обратимых действий. Тесты multi-window, stale evidence, неправильного фокуса, denial, timeout и STOP. Ограниченная автономность — только после проверки каждой capability.

## Этап 8 — Интеграция платформы

Связать reasoning, язык, память, skills, агенты, self-improvement и computer control. Релиз только после сквозных benchmarks, аудита безопасности, восстановления и воспроизводимости.
