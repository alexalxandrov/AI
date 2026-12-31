# ORIGIN

**ORIGIN — Autonomous Reasoning & Intelligence Generation** — локальная платформа для создания проверяемых систем рассуждения и специализированных агентов без готовых LLM и заимствованных модельных весов.

Проект начинается с формального reasoning-ядра, математики, логики и проверки. Самостоятельное управление ПК, Agent Factory, собственная нейросеть и самоулучшение вводятся постепенно и только после тестирования.

## Быстрый запуск

Требуется Python 3.11+. Bootstrap использует только стандартную библиотеку.

    python main.py setup
    python main.py doctor
    python main.py

Корневой main.py — единая точка входа и оркестратор. Он связывает подсистемы из origin/, а не заменяет их монолитной реализацией.

## Интерфейс

Первый интерфейс — русский TUI: белый текст на чёрном фоне. Планируемые режимы: Stream, Graph, Task, Verify, Provenance, Desktop, Skills и Agents.

TUI показывает реальные операции, ветви поиска, статусы проверки и происхождение результатов. Он не имитирует скрытые рассуждения.

## Computer Control

Целевой охват первой линейки: Linux X11, Linux Wayland и macOS. Для каждой среды предусмотрен отдельный нативный адаптер. На Wayland применяются штатные portal-механизмы, на macOS — системные Accessibility/ScreenCapture permissions. Управление выключено по умолчанию и начнётся с read-only диагностики.

См. [Platform Support](docs/PLATFORM_SUPPORT.md), [Action Protocol](docs/ACTION_PROTOCOL.md) и [Computer Control](docs/COMPUTER_CONTROL.md).

## Markdown Skills

    python main.py skills validate ./my_skill.md
    python main.py skills import ./my_skill.md
    python main.py skills list

Новый skill попадает в skills/inbox и регистрируется как pending_review. Markdown является декларативным описанием и не исполняется. Интеграция проходит через анализ, предложение, тесты и проверку разрешений.

## Принципы

- Готовые LLM, чужие веса, дистилляция, скрытые вызовы моделей и обучение на корпусах запрещены.
- Gradient Descent запрещён.
- Разрешены собственные нейросетевые эксперименты, символические методы, поиск и эволюционная оптимизация объяснимых параметров.
- Значимые вычисления, числа, параметры и решения должны иметь проверяемую трассу происхождения.
- Управление ПК выключено по умолчанию; каждое действие требует плана, проверки контекста и postcondition.
- Самоизменение ядра безопасности запрещено; кандидаты проходят тесты и rollback-контур.

## Документация

- [Мастер-план](docs/MASTER_PLAN.md)
- [Конституция](docs/CONSTITUTION.md)
- [Технические требования](docs/REQUIREMENTS.md)
- [Архитектура](docs/ARCHITECTURE.md)
- [Протокол рассуждения](docs/REASONING_PROTOCOL.md)
- [Спецификация TUI](docs/TUI_SPEC.md)
- [Управление действиями ПК](docs/ACTION_PROTOCOL.md)
- [Поддержка платформ](docs/PLATFORM_SUPPORT.md)
- [Жизненный цикл Skills](docs/SKILL_LIFECYCLE.md)
- [Автономность и самоулучшение](docs/AUTONOMY_MODEL.md)
- [Provenance](docs/PROVENANCE.md)
- [Безопасность](docs/SECURITY.md)
- [Открытые решения](docs/OPEN_DECISIONS.md)
- [Дорожная карта](docs/ROADMAP.md)

## Текущее состояние

ORIGIN находится на раннем bootstrap-этапе. Формальное reasoning-ядро, полноценный потоковый граф и нативные Computer Control adapters ещё не реализованы. Команда doctor показывает фактическое состояние; наличие целевой платформы в конфигурации не означает готовность управления.
