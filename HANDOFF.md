# ORIGIN — переносимый handoff для любого ИИ-агента

Ты продолжаешь существующий проект ORIGIN в этом Git-репозитории. Не создавай проект заново и не считай историю предыдущего чата источником истины.

## Начни отсюда
1. Прочитай AGENTS.md — обязательные правила проекта.
2. Прочитай docs/PROJECT_STATE.md — текущее фактическое состояние.
3. Прочитай docs/DECISIONS.md — утверждённые пользователем решения.
4. Прочитай docs/NEXT_TASK.md — приоритетная следующая задача.
5. Прочитай последние записи docs/WORK_LOG.md.
6. Прочитай docs/CONSTITUTION.md и профильные документы по своей задаче.
7. Проверь Git: HEAD, ветку, незакоммиченные изменения, историю последних коммитов и актуальность main. Сверь документы с кодом.

Не полагайся на историю чата или собственную память вместо актуального репозитория.

## Что это за проект
ORIGIN — независимая платформа рассуждения и фабрика специализированных агентов. Готовые LLM, чужие веса, дистилляция, Gradient Descent и обучение на корпусах запрещены. Разрешены собственные нейросетевые архитектуры, символические и алгоритмические методы, поиск и эволюционная оптимизация объяснимых параметров.

Основной язык интерфейса — русский. TUI — белый текст на чёрном фоне. Корневой main.py должен оставаться единой точкой запуска.

## Обязательные свойства
- Реальные многошаговые вычисления, независимая проверка и видимая неопределённость.
- Provenance для значимых данных, параметров и решений.
- Пользовательские Markdown Skills — недоверенные декларативные данные; напрямую не исполняются.
- Self-improvement и Agent Factory используют изолированные кандидаты, тесты и rollback.
- Computer Control использует общий DesktopAdapter, Policy Gate и postcondition verification; по умолчанию выключен.

## Целевые платформы Computer Control
1. Kali Linux / X11.
2. Kali Linux / Wayland.
3. macOS.

Kali Linux — основная Linux-машина проекта. Фактические desktop environment, compositor и session type должны определяться автоматически, а не предполагаться по названию дистрибутива.

## Git workflow
Работай в отдельной ветке agent/<agent-id>/<task-slug>. По умолчанию ветка начинается от актуального main. Для явно задокументированной последовательной цепочки допускается stacked branch от точного HEAD предыдущей PR-ветки; проверь base/head каждого PR и не называй незлитые изменения частью main. Не сливай PR без явного указания пользователя.

Работай в отдельной ветке agent/<agent-id>/<task-slug>, основанной на актуальном main. Не перезаписывай работу другого агента. По умолчанию передавай результат через PR; прямые коммиты в main допустимы только по явному указанию пользователя.

## Поток рассуждений

- Русский — основной язык пользовательского интерфейса, сообщений TUI и ошибок.
- Поток показывает реальные события выполнения с устойчивой последовательностью, capability/version, хэшами и статусом независимой проверки; не имитирует скрытый chain-of-thought.
- Не заявлять свободное понимание естественного языка без отдельного проверенного парсера. Reasoning v0 принимает типизированный JSON DAG.
- Зависимые узлы выполняются только после успешной независимой проверки предшественников; ошибка блокирует downstream.
- Все результаты, проверки, provenance и события должны сохраняться через существующий SQLite/TaskRuntime/DurableEventBus, без параллельной подсистемы хранения.

## Текущее состояние на 2027-01-01

PR #2–#13 включены в main через merge PR #13: `a30c33a8a5077e61d08399db821d24e17d04ae020e8789aba540cd9c6c28954e`. Main push CI run `53136891587` — success. PR #13 matrix CI run `53119577771` — success, Python 3.11–3.14, 310 tests on Python 3.14.

PR #14 Reasoning Stream TUI v0 затем слит в main: merge commit `a9f0afbdff898de4e3d6969b94d285aaa98f3bcd52b117e0644c53d544786323`. Финальный PR #14 matrix run `53138264567` — success на Python 3.11–3.14; 321 тест на Python 3.14. Изменения PR #14 входят в main.

Agent Factory v0 (PR #15) реализован в ветке `agent/gpt6/agent-factory-v0-main`, основанной на merge commit PR #14. Финальный code HEAD `3292112ae51c3fbae19f5ff8c5f351925534db553ae0465bab887c632a148af9`; CI run `53140669982` passed Python 3.11–3.14, 344 tests on Python 3.14 and setup/doctor/platform/TUI smoke across all jobs. PR #15 is open and not merged; changes are not in main. Specification: `docs/AGENT_FACTORY_V0.md`. Next: Agent Runtime v0 (PR #16) — execute active declarative agents via ReasoningEngine with contract/budget gates.

Current development continues in stacked branch `agent/gpt6/agent-runtime-v0`, based on PR #15 docs head `c8ab167e5fafb7f3a1169bd8f3ec6116888dcc4d269f5cb8db2a543d19cbe337`. PR #16 adds active-agent execution through ReasoningEngine, output bindings/contracts, durable verification/provenance and idempotent retry. It is not in main. Read `docs/AGENT_RUNTIME_V0.md`; verify current head/CI before continuation.
## Готовое сообщение для продолжения
«Продолжай ORIGIN по HANDOFF.md. Сначала изучи AGENTS.md, PROJECT_STATE.md, DECISIONS.md, NEXT_TASK.md и WORK_LOG.md; проверь актуальный Git HEAD. Выполни одну приоритетную задачу, не повторяя уже сделанное. Обнови состояние, журнал, решения и тесты. Не заявляй о проверках, которые не запускал».
