# Состояние проекта ORIGIN

Дата актуализации: 2027-01-01  
Репозиторий: https://github.com/alexalxandrov/AI  
Каноническая ветка: `main`  
Проверенный HEAD: `e70056ea04faa3e594fecc6defc19dccc8371927925e944fded12f0c4a4b62c0`

## Последние интеграции

- PR #23 — `docs/PRIORITIES.md`: продуктовые приоритеты закреплены. Merge `6a61b846832a1af3e1ed5d0aa84606e76425865a816f7985a165823ec4f1e952`; CI success.
- PR #24 — русский live stream жизненного цикла AgentRuntime. Merge `5728af5941062b0946b22b1c39c2f9c8be922a185ae4660cc105a1e699c93bcb`; Python 3.11–3.14 и post-merge CI success.
- PR #25 — AgentCoordinator / multi-agent workflow v0. Merge `b8861a3f3c336ca8440f2d88f06b240d988e25176dd20f7a64008e26704e1cc9`; PR и post-merge CI success.
- PR #26 — актуализация PROJECT_STATE/NEXT_TASK/WORK_LOG/DECISIONS/HANDOFF. Merge `ce5ba7cc4570eb4a6de0849ce9e1ac04385e0ed7b568f3fef1a91b3820fef9ee`; CI success.
- PR #27 — независимая capability `math.verify_rational`. Merge `7467b81d51295386c36c96a9450d90ce6a4a9136809e56fb5566029313463519`; PR/push/post-merge CI success.
- PR #28 — обязательный independent verifier gate в AgentCoordinator. Merge `39439fa265a93d661a17526acdacfec216241f87ccf6a1b4b776a92dba7f9764`; PR CI `53155890859`, push CI `53155888788`, post-merge main CI `53155969631`: все success на Python 3.11–3.14.
- PR #29 — синхронизация состояния и handoff после verifier gate. Merge `06651a09b0374a17f688e3a43932feddac000b2d3ff2c00db0abdf4189a56ea6`; PR CI success.
- PR #30 — Agent Planner & Explicit Approval Gate v0. Squash merge `39ab98977e08c1f283f1b3f188e3e40c80fbd8a9c946f58fc02c768d89033dd0`; PR CI `53158005715`, push CI `53158003555`, post-merge main CI `53158080740`: success Python 3.11–3.14.
- PR #32 — Independent STOP & Workflow Cancellation v0. Squash merge `2643fa16f85200f8835cc6a1f7dde519f9d07cb2ae3469bf079c4380186a33f6`; PR CI `53161362632`, push CI `53161357760`, post-merge main CI `53161505987`: success Python 3.11–3.14.
- PR #35 — Deterministic Reasoning Recipes & Independent Verifier Coverage v0. Merge commit `7f679c3a73f1246dfd91dbf5d393b728dcb22e4db026986aa1437c083a912e04`; added typed recipe compiler and executor/verifier workflow support.
- PR #36 — Durable hypotheses and Russian reasoning branches. Merge commit / current main HEAD `e70056ea04faa3e594fecc6defc19dccc8371927925e944fded12f0c4a4b62c0`; CI #53171299724 passed Python 3.11–3.14 with 465 tests per interpreter and bootstrap/doctor/platform/TUI smoke.

## Продуктовые приоритеты

Канонический документ: [PRIORITIES.md](PRIORITIES.md).

1. P0 — потоковое мышление и фактический рабочий поток на русском языке.
2. P0 — специализированные агенты, кооперация, передача результатов и независимая проверка.
3. P1 — Agent Factory, контролируемое создание и улучшение агентов.
4. P1 — собственное проверяемое reasoning-ядро.
5. P2 — Computer Control как вспомогательное направление.

## Реализовано в main

### Reasoning и TUI
- Типизированные задачи и DAG, TaskRuntime, SQLite persistence и DurableEventBus.
- Точная арифметика, уравнения, пропозициональная логика, Horn deduction и graph path search.
- Русский TUI отображает только реальные сохранённые события и статусы; скрытый chain-of-thought не имитируется.
- AgentRuntime публикует события начала, внутренних операций и терминального результата в единый live callback.

### Агенты
- Agent Factory: декларативные спецификации, immutable candidates, validation/regression tests, explicit approval/activation и rollback.
- AgentRuntime исполняет только активные версии через существующий ReasoningEngine.
- AgentCoordinator: workflow до 16 шагов, детерминированная топологическая сортировка, последовательное исполнение, явные handoffs.
- Версии, candidate IDs, spec SHA-256 и capability sets фиксируются в workflow start event.
- `$workflow_ref` передаёт поля результата только от объявленных зависимостей; ограниченные `$meta` references предоставляют проверяемые metadata, включая output SHA-256.
- Workflow может пометить executor `requires_verification: true`; требуется ровно один отдельный verifier step.
- Verifier должен иметь отдельную agent identity/version/candidate и непересекающийся набор capabilities. Downstream шаги обязаны зависеть и от target, и от verifier.
- Coordinator проверяет verdict `passed|failed|inconclusive`, точное совпадение checked output hash, evidence и method ID.
- Independent VerificationRecord и provenance сохраняются durable; только `passed` открывает downstream и выставляет target `verification_independent=true`. Failed/inconclusive/malformed evidence останавливают workflow.
- Capability `math.verify_rational` использует отдельный `fractions.Fraction` oracle для точной проверки рационального результата.
- Agent Planner v0: typed recipe math.evaluate, deterministic candidate selection by capability/contracts/autonomy, Russian live candidate-check stream, durable proposal/approval/rejection/cancellation lifecycle.
- Deterministic reasoning recipe compiler supports equation, propositional logic, Horn deduction and graph path typed inputs; Planner builds an executor → independent verifier DAG and blocks proposals without a compatible pair.
- Durable hypothesis/branch base: `origin.core.hypotheses.HypothesisManager`, immutable read models, legal lifecycle transitions, append-only SQLite events and provenance; Russian stream renders real hypothesis/branch events. In main this manager is available but not yet automatically connected to Coordinator.
- Proposal plan hash включает immutable agent_pins: candidate ID, version, spec SHA-256 и capability IDs. Pins проверяются при approval и перед запуском; AgentCoordinator повторно сверяет их до workflow_started.
- Исполнение proposal возможно только после explicit approval, связанного с тем же plan hash. Missing agents дают recommendation, но автоматически не создаются и не активируются.
- CLI: agents plan, show-plan, approve-plan, reject-plan, cancel-plan, execute-plan, stop; прямой agents coordinate остаётся низкоуровневым явным запуском.
- Independent STOP: CancellationToken и StopController отделены от reasoning/agent callbacks; durable stop request с provenance, идемпотентность, terminal race arbitration, cooperative cancellation через AgentCoordinator → AgentRuntime → ReasoningEngine. Все незапущенные workflow steps получают cancelled events; завершённые outputs сохраняются. Ctrl+C/SIGTERM поддерживаются в TUI, execute-plan и coordinate; TUI-команда stop <workflow_id> и CLI agents stop доступны из отдельного процесса. См. [INDEPENDENT_STOP_V0.md](INDEPENDENT_STOP_V0.md).
- Эталонные спецификации: examples/agents/math-specialist.json, examples/agents/math-verifier.json; запрос: examples/tasks/math-evaluate.json.
- Документация: [AGENT_WORKFLOW_V0.md](AGENT_WORKFLOW_V0.md), [AGENT_PLANNER_V0.md](AGENT_PLANNER_V0.md).

### Skills
- Markdown Skills — недоверенные декларативные документы; authored content не исполняется.
- Есть bounded parsing, policy analysis, candidate/approval/activation lifecycle, durable event/provenance audit.
- PR #22 (Skill audit hardening) остаётся открытым и не включён в main.

### Computer Observation
- В main есть read-only desktop detection/adapters и CLI.
- Пользовательская проверка на Kali XFCE/X11 подтвердила нативное соединение и получение 17 оконных записей, но выявила дефекты семантики: технические/служебные окна, неверная видимость части окон, несогласованность active/focused.
- Исправление EWMH client list, focus reconciliation, геометрии и метаданных отложено до выполнения P0/P1 агентных задач.
- Click/keyboard/text input/window mutation и pixel capture остаются disabled_by_policy.
- PR #21 содержит дальнейшие desktop observation изменения, но не включён в main; требует отдельной сверки и полного CI.

## Жёсткие ограничения

- Запрещены готовые LLM в runtime, чужие pretrained weights, distillation, imitation learning на ответах готовых моделей и скрытые model APIs.
- Запрещены Gradient Descent и обучение на корпусах.
- Разрешены собственные архитектуры, символические/математические/алгоритмические/поисковые методы и эволюционная оптимизация объяснимых параметров.
- Русский — основной язык пользовательского интерфейса и TUI.
- Root `main.py` — единая точка запуска.
- Markdown, workflow JSON и agent specs — декларативные данные, не исполняемый код.
- Нет несанкционированного shell/root/uinput, автоматического запроса разрешений или обхода consent boundaries.
- Значимые результаты, версии, параметры и решения должны иметь provenance.

## Открытые PR

- PR #21 — desktop observation. Не сливать до актуализации относительно main, проверки diff и полного CI; направление P2.
- PR #22 — Skill audit hardening. Не сливать до актуализации относительно main, проверки diff и полного CI; направление P1.
- PR #21/#22 не являются частью текущего main.

## Следующая задача

Расширение deterministic reasoning recipes и independent verifier coverage для equations, propositional logic, Horn deduction и graph search. Требования в [NEXT_TASK.md](NEXT_TASK.md).


## P0 рабочая ветка — интеграция гипотез с AgentCoordinator

PR #36 уже включён в main: `e70056ea04faa3e594fecc6defc19dccc8371927925e944fded12f0c4a4b62c0`.

- `HypothesisManager` хранит явные гипотезы/ветви через существующие durable events и provenance; это не отдельная БД или runtime.
- Текущая ветка `agent/gpt6/p0-hypothesis-workflow-integration-v1` создана от указанного HEAD.
- В ветке Coordinator создаёт гипотезу только после фактического успешного результата executor step с обязательной независимой проверкой.
- Гипотеза и ветвь получают стабильные IDs, исходные provenance операции/исполнения и русский durable event.
- Независимый verifier переводит их в supported/rejected/inconclusive; workflow failure или STOP до verdict приводит к inconclusive.
- Добавлены тестовые ожидания для успешного, отклонённого и неопределённого verdict, включая provenance lineage.
- PR #37 CI passed: push #53175551176 и PR #53175554927; Python 3.11–3.14, 465 unit tests на каждой версии, setup, diagnostics, platform detection и TUI smoke — success.

Канонический HEAD main на момент начала ветки: `e70056ea04faa3e594fecc6defc19dccc8371927925e944fded12f0c4a4b62c0`.
