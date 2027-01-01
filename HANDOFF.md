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

PR #2–#13 включены в main. PR #14 Reasoning Stream TUI v0 включён в main: merge commit a9f0afbdff898de4e3d6969b94d285aaa98f3bcd52b117e0644c53d544786323.

PR #15 Agent Factory v0 включён в main: merge commit db38910ee6d1bd29377bae01359a36714805075f1c52cf6bfe94611f88fed095. Финальный PR CI run 53140792703: Python 3.11–3.14 success; 344 tests on Python 3.14.

PR #16 Agent Runtime v0 включён в main: merge commit ce42b69b2ea591b946253ef3a791100d41f531a613f9cbce5b1540a0671e9a98. PR CI run 53142459152: Python 3.11–3.14 success; 356 tests on Python 3.14. Main push runs 53142537819 and 53142576958 both passed; first run confirms 356 tests on Python 3.14.

Текущая разработка — Safe Skill Analysis / Integration v0 в ветке agent/gpt6/skill-integration-v0, созданной непосредственно от main commit ce42b69b2ea591b946253ef3a791100d41f531a613f9cbce5b1540a0671e9a98. PR ещё не открыт, CI не запускался. Реализованы bounded Markdown parser, capability/policy analysis, declarative proposal/candidate, static tests, approval/activation/deprecation/rejection lifecycle, SQLite event/provenance and root CLI. Спецификация: docs/SAFE_SKILL_INTEGRATION_V0.md. Следующий шаг после PR #17: PR #18 — capability reporting и read-only Computer Control adapters для Kali X11, Kali Wayland и macOS.

## Готовое сообщение для продолжения
«Продолжай ORIGIN по HANDOFF.md. Сначала изучи AGENTS.md, PROJECT_STATE.md, DECISIONS.md, NEXT_TASK.md и WORK_LOG.md; проверь актуальный Git HEAD. Выполни одну приоритетную задачу, не повторяя уже сделанное. Обнови состояние, журнал, решения и тесты. Не заявляй о проверках, которые не запускал».


## Актуальная передача — 2027-01-01

Проверенный основной источник истины — ветка `main` на `af9a53e2a82f87e59b6059ce12413631733b02dbfa547bf9131e3158cf581a09`. PR #17 слит. Его CI `53145868216` прошёл Python 3.11–3.14, 392 теста на Python 3.14 и все bootstrap/doctor/platform/TUI checks; post-merge main CI `53145975026` также зелёный.

Исходная ветка PR #18 разошлась с main и имеет неуспешный CI; не сливать её напрямую. Новая ветка `agent/gpt6/skill-integration-hardening-v0` основана непосредственно на актуальном main и переносит дополнительные проверки strict CLI, control characters, durable import marker и artifact/provenance integrity с исправлениями, найденными при аудите. Продолжать работу с неё после полного CI.

Следующий большой блок после Skill hardening: read-only Computer Control observation v0 для Kali X11, Kali Wayland и macOS. Не реализовывать click/type, root/uinput обходы или автоматическую выдачу разрешений на этом этапе.


## Desktop observation handoff — 2027-01-01

PR #19 is merged in main at `68f01cc6e757668cb4bd8581f57deb47355ca55e81eacb49530f02452ab84870`. Current work is branch `agent/gpt6/computer-observation-v0` (planned PR #20). The package `origin/desktop` provides typed capability reports, session detection and read-only observers for Kali X11, Kali Wayland and macOS. Root CLI commands are `python main.py desktop status` and `python main.py desktop observe`.

Do not add actions in this PR. X11 only reads bounded visible top-level window metadata with optional python-xlib; Wayland does not initiate D-Bus portals or consent prompts; macOS calls non-prompting Accessibility/Screen Recording checks and reads CoreGraphics window metadata only after Screen Recording preflight passes. Pixel capture and pointer/keyboard/window mutation remain disabled by policy. Full CI is pending.

## Уточнение приоритетов — 2027-01-01

Пользователь явно закрепил следующий порядок приоритетов:
1. потоковое мышление на русском языке;
2. специализированные агенты и их оркестрация;
3. Agent Factory — создание, тестирование, оценка, улучшение и безопасная активация агентов;
4. независимое ядро рассуждений;
5. Computer Control — вспомогательная способность, не центральная цель.

Под «потоком мышления» понимать наблюдаемый журнал реального выполнения: декомпозицию, статусы, гипотезы как явные рабочие артефакты, вычисления, обращения к инструментам, результаты, проверки, ошибки и исправления. Не имитировать скрытый chain-of-thought. Поток должен быть русскоязычным и опираться на реальные события TaskRuntime/SQLite/DurableEventBus.

Ближайшая задача — аудит существующих Reasoning Stream, Agent Factory и Agent Runtime, затем сквозной вертикальный срез с несколькими специализированными агентами и независимой проверкой. X11 Observer исправить позже, если не появится блокирующая зависимость.

