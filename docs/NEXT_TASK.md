# Следующая задача ORIGIN

## P0 — Independent STOP & Workflow Cancellation v0

### Зачем

Agent Planner v0 уже требует явного approval до запуска, но после перехода workflow в running его нельзя безопасно прервать через Planner. Нужен независимый STOP-механизм, который не зависит от состояния reasoning, агента, TUI renderer или LLM.

### Исходная база

- Main HEAD: 39ab98977e08c1f283f1b3f188e3e40c80fbd8a9c946f58fc02c768d89033dd0.
- PR #23–#30 включены в main; PR/push/post-merge CI для PR #30 зелёные на Python 3.11–3.14.
- Agent Planner и approval lifecycle: docs/AGENT_PLANNER_V0.md.
- Multi-agent coordinator и verifier gate: docs/AGENT_WORKFLOW_V0.md.
- Продуктовые приоритеты: docs/PRIORITIES.md.

### Требования

1. Ввести независимый cancellation token / STOP state, который принадлежит host/runtime control plane, а не reasoning graph и не агенту.
2. STOP должен быть доступен из CLI/TUI и не зависеть от успешности текущего агента, парсера, renderer или reasoning engine.
3. AgentCoordinator проверяет STOP до начала workflow и между шагами; не запускает новые шаги после запроса остановки.
4. AgentRuntime и capability boundary проверяют cancellation до и после каждой операции. Долгие capabilities постепенно получают cooperative cancellation API.
5. Не пытаться насильно прерывать произвольный Python/native код, если capability не поддерживает безопасную отмену. В таком случае STOP фиксируется сразу, а workflow останавливается на ближайшей безопасной границе.
6. Durable lifecycle: agent.workflow_stop_requested и agent.workflow_cancelled; итоговый статус не может быть succeeded, если STOP был принят до terminal commit.
7. Сохранять уже завершённые outputs, event history и provenance; незавершённый шаг отмечать cancelled/interrupted, не выдавать частичный output за успешный.
8. Идемпотентность STOP: повторный запрос не создаёт конфликтующих terminal events; после terminal status STOP не переписывает историю.
9. AgentPlanner.cancel остаётся для proposed/approved до исполнения; для running workflow он должен делегировать независимому STOP control, а не пытаться менять состояние через reasoning.
10. Русский live stream должен немедленно показывать STOP request, безопасную точку остановки и финальный статус.
11. STOP должен работать даже при исключении/зависании обычного event callback; минимальный путь остановки не должен требовать callback.
12. Не добавлять автоматический restart после STOP. Возобновление — отдельное явное решение пользователя.

### Ограничения

- Никаких готовых LLM, чужих pretrained weights, distillation, Gradient Descent или обучения на корпусах.
- Никакого принудительного убийства произвольного кода или чужих процессов как штатного STOP.
- Не обходить capability policy и permissions.
- Не допускать, чтобы агент мог отменить или заблокировать внешний STOP.
- Workflow orchestration остаётся в AgentCoordinator; второй runtime не создавать.
- Сохранять main.py единой точкой запуска и русский TUI.

### Acceptance

- STOP до workflow start: ни один agent step не стартует.
- STOP во время DAG: текущая безопасная операция завершается/отменяется по контракту; следующий шаг не стартует.
- STOP одновременно с workflow completion: ровно один согласованный terminal status, без success после принятого STOP.
- STOP при callback exception: cancellation всё равно фиксируется.
- Повторный STOP и replay workflow идемпотентны.
- Planner не может обойти STOP и не выдаёт cancelled workflow как succeeded.
- Тесты для CLI/TUI, AgentRuntime, AgentCoordinator, DurableEventBus и SQLite.
- Полный CI Python 3.11–3.14, bootstrap, doctor, platform detection и TUI smoke зелёные.

После STOP — расширять deterministic recipes и independent verifier coverage на equations, propositional logic, Horn deduction и graph search. Computer Control остаётся P2.
