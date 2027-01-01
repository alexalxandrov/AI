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

- Main HEAD: `39ab98977e08c1f283f1b3f188e3e40c80fbd8a9c946f58fc02c768d89033dd0`.
- PR #23: продуктовые приоритеты — merged.
- PR #24: поток жизненного цикла агента — merged.
- PR #25: AgentCoordinator / multi-agent workflow v0 — merged.
- PR #26: актуализация handoff/docs — merged.
- PR #27: независимая rational verification capability — merged.
- PR #28: независимый verifier gate — merged.
- PR #29: актуализация состояния и handoff — merged.
- PR #30: Agent Planner & Explicit Approval Gate v0 — merged; PR/push/post-merge CI Python 3.11–3.14 success.
- PR #28 PR/push/post-merge CI: Python 3.11–3.14 success.
- PR #21 desktop observation и PR #22 skill hardening остаются открытыми и не включены в main; проверяй актуальность и CI отдельно.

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

## Следующая задача

Independent STOP & Workflow Cancellation v0. STOP должен находиться в host/runtime control plane, быть независимым от reasoning и agent callbacks, блокировать новые шаги и сохранять durable cancellation на безопасной границе. Planner v0 сейчас умеет отменять только proposed/approved, но не прерывает running workflow. См. `docs/NEXT_TASK.md`.

## Текущее состояние Computer Observation

Пользовательская проверка на Kali XFCE/X11 подтвердила нативное подключение и получение 17 оконных записей, но выявила дефекты EWMH/focus/visibility/window metadata. Исправить их после P0 STOP и расширения agent reasoning. Все действия мышью/клавиатурой и мутации окон пока disabled_by_policy.

## Git workflow

Работай в отдельной ветке `agent/<agent-id>/<task-slug>` от актуального main. Не делай прямые коммиты в main. Не сливай PR до полного CI на Python 3.11–3.14 и post-merge проверки. Сверяй diff, не перезаписывай изменения других веток. В конце обновляй PROJECT_STATE, NEXT_TASK, WORK_LOG и при необходимости DECISIONS.

## Готовая инструкция следующему агенту

«Продолжай ORIGIN строго по актуальному main. Сначала изучи AGENTS.md, PRIORITIES.md, PROJECT_STATE.md, DECISIONS.md, NEXT_TASK.md и WORK_LOG.md. Реализуй следующую P0 задачу: Agent Planner & Explicit Approval Gate v0. Используй существующие AgentFactory, AgentRuntime, AgentCoordinator, TaskRuntime, SQLite и DurableEventBus. План должен быть детерминированным, typed, bounded, explainable и immutable после approval. Не исполняй его до явного разрешения. Не создавай и не активируй агента без разрешения. Отображай реальные стадии на русском. Добавь тесты, запусти полный CI, обнови документы и не сливай при красном CI».
