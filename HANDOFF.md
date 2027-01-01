# ORIGIN — переносимый handoff

ORIGIN — независимая русскоязычная система рассуждения и фабрика специализированных агентов. Репозиторий — единственный источник истины; не полагайся на старые чаты.

## Порядок чтения

1. `AGENTS.md` — обязательные правила разработки.
2. `docs/PRIORITIES.md` — продуктовые приоритеты.
3. `docs/PROJECT_STATE.md` — фактическое состояние main.
4. `docs/DECISIONS.md` — решения пользователя и архитектурные ограничения.
5. `docs/NEXT_TASK.md` — следующая задача.
6. `docs/WORK_LOG.md` — журнал реальных изменений и проверок.
7. `docs/AGENT_WORKFLOW_V0.md` — multi-agent workflow и verifier gate.

## Продуктовые приоритеты

1. P0 — реальный потоковый reasoning/work stream на русском языке.
2. P0 — специализированные агенты, кооперация, handoff и независимая проверка.
3. P1 — Agent Factory и контролируемое улучшение агентов.
4. P1 — собственное проверяемое reasoning-ядро.
5. P2 — Computer Control как вспомогательный инструмент.

Поток отображает реальные операции, гипотезы/ветви только если они созданы явными объектами системы, статусы, ошибки, provenance и проверки. Не генерировать фиктивный прогресс и не выдавать скрытый chain-of-thought модели за внутренний процесс ORIGIN.

## Запреты

- Нет готовых LLM в runtime, чужих pretrained weights, distillation, imitation learning на ответах готовых моделей или скрытых model APIs.
- Нет Gradient Descent и обучения на корпусах.
- Не исполнять Markdown Skills, workflow JSON или agent specs как код.
- Не обходить permissions, не выдавать shell/root/uinput capabilities автоматически.
- Root `main.py` — единая точка запуска.
- Русский — основной язык пользовательского интерфейса и TUI.

## Текущий Git

- Текущий проверенный main HEAD: `1e2f4eb8ad07a820422f2def753a769544f6f601ef88623abd7233ce40227b35`; PR #40 merged, post-merge CI #53199675664 success Python 3.11–3.14.
- PR #23: продуктовые приоритеты — merged.
- PR #24: поток жизненного цикла агента — merged.
- PR #25: AgentCoordinator / multi-agent workflow v0 — merged.
- PR #26: актуализация handoff/docs — merged.
- PR #27: независимая rational verification capability — merged.
- PR #28: независимый verifier gate — merged.
- PR #29: актуализация состояния и handoff — merged.
- PR #30: Agent Planner & Explicit Approval Gate v0 — merged; PR/push/post-merge CI Python 3.11–3.14 success.
- PR #32: Independent STOP & Workflow Cancellation v0 — squash-merged as `2643fa16f85200f8835cc6a1f7dde519f9d07cb2ae3469bf079c4380186a33f6`; PR CI `53161362632`, push CI `53161357760`, post-merge CI `53161505987` all success Python 3.11–3.14.
- PR #35: deterministic typed reasoning recipe compiler and executor/verifier DAG support — merged in `7f679c3a73f1246dfd91dbf5d393b728dcb22e4db026986aa1437c083a912e04`.
- PR #36: durable hypotheses/branches and Russian renderer — merged in `e70056ea04faa3e594fecc6defc19dccc8371927925e944fded12f0c4a4b62c0`.
- PR #37: integrated durable hypotheses with AgentCoordinator and independent verifier — merged.
- PR #39: expanded all four typed reasoning recipes; merged as `49196cf05e5cd37e3d77fef75ac81b2750a918526db4f8e914c259abf86fa3f3`; post-merge CI #53195706109 success.
- PR #40: durable truth-table assignment branches/evidence; squash-merged as `1e2f4eb8ad07a820422f2def753a769544f6f601ef88623abd7233ce40227b35`; post-merge CI #53199675664 success Python 3.11–3.14.
- PR #28 PR/push/post-merge CI: Python 3.11–3.14 success.
- PR #21 desktop observation закрыт как superseded: актуальный main уже содержит `origin.desktop` read-only adapters, capability reporting, CLI и tests; старая ветка конфликтовала с более новым API и её CI `53148389805` завершился failure.
- PR #22 Skill audit hardening закрыт как superseded: strict `skills validate`, `REQUIRED_SKILL_SECTIONS` и control-character/DEL validation уже находятся в main; старая ветка и её CI `53146828397` с неуспешной матрицей не переносились поверх актуальной реализации.
- На 2027-01-01 открытых PR нет; ветки #21/#22 и их история сохранены.

## Текущее ядро агентов

- Agent Factory создаёт декларативных кандидатов; тестирование, явное одобрение и активация обязательны.
- AgentRuntime исполняет только активные версии через существующий ReasoningEngine.
- AgentCoordinator запускает до 16 шагов workflow DAG последовательно, фиксирует agent pins, передаёт output через явные references, журналирует события и provenance.
- Для обязательной независимой проверки executor ставит `requires_verification=true`, а отдельный verifier — `role=verifier` и `verifies=<step_id>`.
- Верификатор должен иметь distinct agent identity/version/candidate и disjoint capabilities; downstream обязан зависеть от verifier.
- Coordinator проверяет verdict, exact output SHA-256, evidence и method ID. Только passed считается подтверждением; failed/inconclusive блокируют workflow.
- Первая независимая capability: `math.verify_rational` с Fraction oracle.
- Workflow v0: `docs/AGENT_WORKFLOW_V0.md`.
- Agent Planner v0: typed recipe `math.evaluate`, deterministic selection by capabilities/contracts/autonomy, Russian live selection stream, durable proposal/approval lifecycle.
- Plan hash includes exact agent pins: candidate ID, version, spec SHA-256 and capability IDs. Active pins are rechecked at approval and before execution; Coordinator checks them again before workflow start.
- Proposal execution requires explicit approval; missing agents are recommended, never auto-created/activated.
- Reference specs and request are in `examples/agents/` and `examples/tasks/math-evaluate.json`; planner commands and limits are in `docs/AGENT_PLANNER_V0.md`.

## Независимый STOP — реализован

CancellationToken и StopController работают вне reasoning/agent callback plane. Durable STOP request имеет provenance и идемпотентность; Coordinator атомарно арбитрирует STOP против terminal commit, сохраняет завершённые outputs и помечает незапущенные шаги cancelled. AgentRuntime/ReasoningEngine кооперативно проверяют token. CLI: `agents stop <workflow_id>`; TUI: `stop <workflow_id>`; Ctrl+C/SIGTERM поддерживаются. Ограничение: произвольный native-код не прерывается насильно, STOP применяется на ближайшей безопасной границе. Спецификация: `docs/INDEPENDENT_STOP_V0.md`.

## Следующая задача

P0 — Graph/Horn Algorithmic Branch Evidence v1: durable truth-table branches are merged in PR #40. Branch `agent/gpt6/p0-graph-horn-branch-evidence-v1` commit `427576bd400b80f63a281327c62751b2ce03b1d17dc89376898c6cd2c42f3412` passed CI #53207179686 on Python 3.11–3.14, including unit tests/bootstrap/diagnostics/platform/TUI checks. A subsequent SQLite restart/replay and contradictory-verifier-history test increment is in progress and requires its own CI. Continue from docs/NEXT_TASK.md; do not describe that increment as verified until Actions pass.

## Текущее состояние Computer Observation

Пользовательская проверка на Kali XFCE/X11 подтвердила нативное подключение и получение 17 оконных записей, но выявила дефекты EWMH/focus/visibility/window metadata. Исправлять после P0 reasoning recipes; Computer Control остаётся P2. Все действия мышью/клавиатурой и мутации окон пока disabled_by_policy.

## Git workflow

Работай в отдельной ветке `agent/<agent-id>/<task-slug>` от актуального main. Не делай прямые коммиты в main и не force push. Если GitHub Actions jobs queued/in_progress, немедленно остановись, передай ссылку и жди пользователя. Создавай PR после успешного полного CI на Python 3.11–3.14 и остальных обязательных checks. Не сливай собственный PR без явного указания пользователя или принятой проектной политики. Обновляй PROJECT_STATE, NEXT_TASK, WORK_LOG и при необходимости HANDOFF.

## Готовая инструкция следующему агенту

«Продолжай ORIGIN со свежей ветки от текущего main. Сначала читай AGENTS.md и HANDOFF.md целиком, затем PROJECT_STATE.md, DECISIONS.md, NEXT_TASK.md, последние WORK_LOG.md и необходимые спецификации. Текущий инкремент graph/Horn branch evidence подготовлен, но требует полного CI и отрицательных тестов: STOP до verifier, verifier disagreement, malformed evidence, replay/recovery и лимиты. Сохраняй реальные алгоритмические события; не создавай синтетические гипотезы. Используй существующие AgentCoordinator, HypothesisManager, TaskRuntime, SQLite и DurableEventBus; verifier provenance обязателен. Соблюдай немедленный STOP при queued/in_progress Actions. Не сливай PR без явного согласия пользователя или утверждённой политики».
