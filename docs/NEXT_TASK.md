# Следующая задача ORIGIN

## P0 — Agent Planner & Explicit Approval Gate v0

Цель: дать ORIGIN возможность на основании структурированной задачи подобрать специализированных агентов, составить проверяемый workflow, объяснить выбор и запросить явное разрешение пользователя до исполнения.

### Исходная база

- Main HEAD: `39439fa265a93d661a17526acdacfec216241f87ccf6a1b4b776a92dba7f9764`.
- PR #23–#28 включены в main; PR/push/post-merge CI для PR #28 зелёные на Python 3.11–3.14.
- Приоритеты: `docs/PRIORITIES.md`.
- Workflow и verifier gate: `docs/AGENT_WORKFLOW_V0.md`.

### Требования

1. Принимать типизированный task request: task type, objective, inputs, constraints, required capabilities и желаемый verification level.
2. Просматривать только активных агентов и их immutable specs; учитывать capabilities, input/output contracts, budgets, autonomy level и policy.
3. Детерминированно подбирать исполнителя и отдельного verifier. Не выбирать агента только по совпадению имени или описания.
4. Строить bounded declarative workflow DAG, валидировать зависимости, контракты, version pins и независимый verifier gate до предложения пользователю.
5. Если capability/agent отсутствует, объяснить пробел и предложить создание кандидата; не создавать, не одобрять и не активировать его без разрешения.
6. Формировать понятное русскоязычное предложение: цель, какие агенты будут задействованы, почему выбраны, какие операции/данные затронуты, ограничения, ожидаемый результат и риски.
7. Перед исполнением создать durable proposal со статусом `proposed`; запросить явное разрешение пользователя.
8. Исполнять только неизменённый plan hash со статусом `approved`. Изменение плана после approval аннулирует approval.
9. Поддержать `approved`, `rejected`, `running`, `completed`, `failed`, `cancelled`; все переходы — durable events и provenance.
10. Повтор proposal/approval/execution идемпотентен; approval привязан к plan hash и actor.
11. Отображать реальные стадии подбора, проверки контрактов, построения DAG, approval и выполнения в русском live stream. Не имитировать скрытый chain-of-thought.
12. STOP/cancel должен оставаться независимым от planner и reasoning.

### Ограничения

- Никаких готовых LLM, чужих весов, distillation, Gradient Descent или обучения на корпусах.
- В v0 planner работает только с типизированными задачами и детерминированными recipes/capability matching; свободный natural-language decomposition не имитировать.
- Не запускать shell, компьютерное управление или внешние side effects без отдельной capability и approval.
- Не повышать autonomy level агента автоматически.
- Workflow execution остаётся в AgentCoordinator; planner не создаёт второй runtime.

### Acceptance

- Тесты выбора агента по capabilities/contracts, tie-break determinism, no-match, incompatible contract, distinct verifier, missing verifier, plan hash immutability, approval/rejection, replay/idempotency, cancel и STOP.
- Невозможно выполнить proposal без explicit approval и совпадения plan hash.
- Русский TUI показывает предложение и запрашивает approval до исполнения.
- Полный CI Python 3.11–3.14, bootstrap, doctor, platform detection и TUI smoke зелёные.

После planner/approval — расширять независимую verifier coverage на equations, logic, Horn deduction и graph search. Computer Control остаётся P2.
