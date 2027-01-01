# Журнал утверждённых решений ORIGIN

Решения добавляются в конец и не удаляются. Для изменения прежнего решения создаётся новая запись со ссылкой на старую.

## DEC-001 — Запрет готовых моделей
Статус: утверждено пользователем. Готовые LLM, pretrained/заимствованные веса, дистилляция, imitation learning на ответах готовых моделей и скрытые вызовы моделей внутри runtime запрещены. GPT/Claude могут использоваться только как инструменты разработки, не как компоненты конечной системы.

## DEC-002 — Разрешённые методы адаптации
Статус: утверждено пользователем. Gradient Descent и обучение на корпусах запрещены. Разрешены собственные нейросетевые эксперименты, эволюционные алгоритмы, оптимизация объяснимых параметров, символические и алгоритмические методы.

## DEC-003 — Архитектура интеллекта
Статус: утверждено пользователем. Гибрид символических, математических, алгоритмических, поисковых и собственных нейросетевых механизмов. Сначала универсальное ядро reasoning, проверяемое математикой и логикой.

## DEC-004 — Русский интерфейс и TUI
Статус: утверждено пользователем. Русский — основной язык v1. TUI: белый текст на чёрном фоне. Визуализация отражает реальные операции, ветви, проверки и provenance, а не декоративный chain-of-thought.

## DEC-005 — Единая точка запуска
Статус: утверждено пользователем. Python-проект должен иметь корневой main.py, который выполняет setup, запускает и оркестрирует подсистемы, управляет TUI и показывает поток реальных событий.

## DEC-006 — Markdown Skills
Статус: утверждено пользователем. Пользователь может загружать Markdown Skills; ORIGIN анализирует, регистрирует, предлагает интеграцию, создаёт недостающие компоненты и тестирует. Markdown не исполняется напрямую; активация — после валидации и проверки.

## DEC-007 — Computer Control
Статус: утверждено пользователем. Цель — управление одним или несколькими окнами и рабочим столом: наблюдение, переключение окон, клики, печать и планирование каждого действия. Требуются capability checks и проверка фактического результата. По умолчанию функция выключена.

## DEC-008 — Целевые платформы Computer Control
Статус: утверждено пользователем. Первая линейка: Kali Linux / X11, Kali Linux / Wayland и macOS. Windows не входит в первую линейку. Для каждой среды — отдельный OS adapter с общим контрактом и conformance-тестами.

## DEC-009 — Основная Linux-среда
Статус: сообщил пользователь 2026-12-31. Основная Linux-машина — Kali Linux. Конкретные desktop environment/compositor и session type не подтверждены; их требуется обнаружить без изменения системы. Не предполагать Xfce/X11 только по названию дистрибутива.

## DEC-010 — Межагентная переносимость
Статус: сообщил пользователь 2026-12-31. Проект будет передаваться между агентами ChatGPT, Claude и другими. Репозиторий должен хранить устойчивый контекст, правила, решения, актуальное состояние, журнал и следующий шаг. Ни один агент не должен зависеть от старого чата.

## DEC-011 — Git как источник истины
Статус: рабочий протокол для предотвращения конфликтов. main — каноническая интегрированная версия. Каждый агент по умолчанию работает в отдельной ветке от актуального main и передаёт изменения PR. Прямые коммиты в main — только по явному указанию пользователя. История не переписывается.


## DEC-012 — Повтор неудачной задачи как дочерняя задача
Статус: утверждено пользователем 2026-12-31. Статус FAILED терминальный: неудачная задача не возвращается в QUEUED и не переписывается. Повтор создаётся новой задачей с новым task_id и parent_task_id, указывающим на исходную неудачную задачу. История родительской задачи остаётся неизменной.

## DEC-013 — Последовательное исполнение в первом Task Runtime
Статус: утверждено пользователем 2026-12-31. Первая версия Task Runtime управляет жизненным циклом задач и хранит DAG-графы, но выполняет работу последовательно. Параллельное исполнение независимых ветвей добавляется только после проверки корректности базового runtime и измеримой baseline.

## DEC-014 — Кооперативная отмена задач
Статус: утверждено пользователем 2026-12-31. Обычная отмена задачи кооперативная: исполнитель доходит до безопасной контрольной точки, останавливает работу, фиксирует CANCELLED и публикует событие. TaskRuntime не прерывает произвольный код. Аварийный STOP для Computer Control остаётся отдельным независимым механизмом.

## DEC-015 — Первая математическая и символическая benchmark-база
Статус: утверждено пользователем 2026-12-31. Первичная измеримая база ORIGIN включает точную арифметику и рациональные числа, разбор математических выражений, простые уравнения, пропозициональную логику, дедукцию по явным правилам и поиск пути в графах. Эти задачи служат проверяемой baseline до разработки Neural Engine и параллельного reasoning.


## DEC-016 — Markdown Skills are untrusted declarative input
Статус: implementation decision in PR #17, aligned with the existing no-arbitrary-code and safe-scope constraints. Markdown Skills are parsed only through a bounded front-matter/heading grammar. Their content, links, code fences, examples, tests, templates and imports are never executed or fetched. Static policy conflicts and unsupported capability requests block candidate creation; exact capability references do not imply new permissions.

## DEC-017 — Skill versions are immutable and pinned by exact identity
Статус: implementation decision in PR #17. A Skill identity is the tuple (id, version, SHA-256). Different versions of the same id may coexist; duplicate id/version pairs are rejected. AgentFactory resolves references by exact id/version and independently checks source SHA-256. Activation copies source bytes into a version-specific active directory; updates do not overwrite an existing active artifact.


## DEC-008 — Computer Control begins with read-only observation

Status: accepted (2027-01-01).

The first desktop integration stage exposes typed environment/capability reports and metadata-only observation. It does not execute pointer/keyboard input, window mutation, pixel capture, shell commands or privileged helpers. Wayland portal sessions are not opened automatically; macOS TCC checks are non-prompting. Any capability without an implemented and permission-valid backend stays unsupported, permission_required or disabled_by_policy. Action execution is a separate future interface requiring explicit policy approval, postcondition verification, provenance and an independent STOP.


## DEC-018 — Главный продуктовый приоритет ORIGIN
Статус: утверждено пользователем 2027-01-01. P0 — потоковое мышление/рабочий поток на русском языке и кооперация специализированных агентов. P1 — фабрика агентов и собственное проверяемое reasoning-ядро. P2 — Computer Control как вспомогательное направление, которое не должно вытеснять P0/P1. Подробная иерархия и критерии: `docs/PRIORITIES.md`.

## DEC-019 — Agent Workflow v0 is sequential and version-pinned
Статус: implementation decision in PR #25, aligned with DEC-013. AgentCoordinator принимает bounded declarative DAG до 16 шагов, сортирует зависимости детерминированно и исполняет последовательно. Перед началом фиксирует активные версии, candidate IDs и spec hashes. Межагентные handoffs используют явные references только от declared dependencies. Все события и provenance сохраняются через существующий SQLite/DurableEventBus. Output contract validation не считается independent verification; отдельный verifier gate требуется до признания результата независимо подтверждённым.


## DEC-020 — Independent verifier gate is mandatory when requested
Статус: implementation decision, PR #28. Executor steps могут выставить `requires_verification=true`; требуется отдельный verifier step с distinct agent identity/version/candidate и непересекающимися capabilities. Verifier обязан зависеть от target; downstream steps обязаны ждать verifier. Только `passed` с совпадающим output SHA-256 и непустым evidence разрешает workflow завершиться успешно. Failed/inconclusive/malformed evidence блокирует дальнейшее исполнение.

## DEC-021 — Agent planning requires explicit user approval
Статус: пользовательское требование из предыдущего обсуждения ORIGIN. Система должна сначала предложить действие/план и объяснить его, запросить разрешение, а затем выполнить только одобренный неизменённый план. Недостающий агент/capability можно предложить создать, но нельзя автоматически создавать, одобрять или активировать кандидата. Формальная реализация — следующая задача Agent Planner & Explicit Approval Gate v0.


## DEC-022 — Typed deterministic Agent Planner with explicit approval
Статус: implemented in PR #30. Planner v0 не имитирует свободное natural-language reasoning: он принимает typed task recipe, подбирает active agents по capability/contracts/autonomy и строит bounded workflow. Proposal durable; исполнение невозможно до отдельного approval. Missing agents рекомендуются, но не создаются/не активируются автоматически.

## DEC-023 — Approval binds immutable agent versions
Статус: implemented in PR #30. Plan hash включает agent_pins для каждого агента: candidate ID, version, spec SHA-256 и capability IDs. Pins проверяются при approval и перед запуском; AgentCoordinator проверяет их ещё раз до workflow start. Изменение активной версии после proposal/approval требует нового proposal и нового approval.


## DEC-024 — STOP is an independent host/runtime control plane
Статус: implemented in PR #32. STOP не является reasoning capability и не принадлежит агенту. CancellationToken и durable StopController позволяют останавливать workflow независимо от agent code и stream callbacks. Durable request agent.workflow_stop_requested имеет user-input provenance, идемпотентен и не принимается после terminal event. Coordinator сериализует STOP request против workflow terminal commit; если STOP зафиксирован первым, workflow завершается cancelled. Все незапущенные шаги получают cancelled events, завершённые outputs сохраняются.

## DEC-025 — STOP is cooperative at safe execution boundaries
Статус: implemented in PR #32. Произвольный Python/native код не прерывается насильно. ReasoningEngine и AgentRuntime проверяют token на безопасных границах; долгие capabilities должны реализовывать собственный cooperative cancellation contract. Stream callbacks — presentation-only и не могут блокировать STOP. Автоматического restart после STOP нет.
