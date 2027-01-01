# Agent Planner & Explicit Approval Gate v0

## Назначение

Planner принимает типизированный запрос, выбирает только активные неизменяемые agent candidates, проверяет capabilities и contracts, строит bounded workflow и создаёт durable proposal. Исполнение невозможно до явного approval, привязанного к точному plan SHA-256.

Поддерживаются legacy `math.evaluate` и четыре typed reasoning recipes:
- `equation` → `math.solve_equation` + `math.verify_equation`
- `propositional_logic` → `logic.propositional` + `logic.verify_propositional`
- `horn_deduction` → `logic.horn_deduction` + `logic.verify_horn`
- `graph_path` → `graph.shortest_path` + `graph.verify_shortest_path`

Для каждой recipe Planner обязан найти две отдельные активные identity: executor и verifier. У них должны различаться agent ID, immutable candidate ID, spec SHA-256 и capability sets (sets must be disjoint). Если пары нет, предложение блокируется. Никакие агенты автоматически не создаются, не одобряются и не активируются.

## Независимая проверка

Executor передаёт полный результат как artifact. Verifier получает исходные typed inputs, artifact и SHA-256, повторно вычисляет результат с независимым oracle и сверяет точное содержимое. Coordinator дополнительно проверяет, что verifier подтвердил SHA-256 именно output executor, фиксирует VerificationRecord с `independent=true` и блокирует workflow при verdict `failed` или `inconclusive`.

- Equation: Fraction linear-form reduction and substitution oracle.
- Propositional logic: separate recursive Boolean semantics and exhaustive truth-table oracle.
- Horn deduction: independent matcher, derivation-chain and fixed-point closure verification.
- Graph path: edge certificate checks and independent bounded Bellman-Ford-style relaxation.

Verifier capabilities создают собственные durable operation, verification, provenance и event records. Они не принимают решение об approval и не могут продолжить workflow при несовпадении artifact hash.

## Подготовка агентов

Создание candidate — отдельная операция:

```bash
python main.py agents create <agent-spec.json>
python main.py agents validate <candidate_id>
python main.py agents approve <candidate_id> --approved-by local_user --note "Проверенная спецификация"
python main.py agents activate <candidate_id> --activated-by local_user
```

Для recipe executor требуется capability `math.solve_equation`, `logic.propositional`, `logic.horn_deduction` или `graph.shortest_path`. Для verifier — соответствующая `*.verify_*` capability. Input/output contracts должны покрывать declared typed inputs, claimed artifact и output verdict. Открытые JSON-объекты в контрактах разрешаются только через явное `additionalProperties: true`; runtime сохраняет общие byte/complexity limits.

## Создание предложения

Пример typed recipe запроса:

```json
{
  "request_id": "equation-ru-001",
  "task_type": "equation",
  "title": "Решить линейное уравнение",
  "inputs": {"equation": "2*x + 3 = 7"}
}
```

Planner:
1. Валидирует typed input через recipe compiler.
2. Компилирует recipe в существующую декларативную reasoning operation.
3. Ищет совместимого активного executor и независимого verifier.
4. Проверяет input/output contracts обоих кандидатов.
5. Проверяет различие identity/candidate/spec и непересечение capabilities.
6. Детерминированно выбирает пару с минимальным autonomy level, затем agent ID и candidate ID.
7. Фиксирует обе immutable identity в `agent_pins`.
8. Строит DAG: executor → verifier; verifier зависит от executor и получает его artifact и output SHA-256.
9. Публикует `agent.plan_proposed`; ничего не исполняет.

Если executor/verifier отсутствует или пара не независима, публикуется `agent.plan_blocked` с недостающей capability/причиной и рекомендацией подготовить candidate. Независимую проверку отключить нельзя.

## Явное разрешение

```bash
python main.py agents show-plan <proposal_id>
python main.py agents approve-plan <proposal_id> --approved-by local_user --note "Разрешаю выполнить"
python main.py agents execute-plan <proposal_id>
```

Отклонить или отменить предложение:

```bash
python main.py agents reject-plan <proposal_id> --rejected-by local_user --reason "Не запускать"
python main.py agents cancel-plan <proposal_id> --cancelled-by local_user --reason "Отложить"
```

Поле `--approved-by` фиксируется как audit actor label; само по себе оно не является аутентификацией ОС. Исполнение сверяет plan SHA-256 с хэшем в approval event. Plan hash включает оба immutable agent pins. И при approval, и непосредственно перед запуском проверяются active pointers, candidate IDs, versions, spec hashes и capability sets. Если содержимое плана изменено, агент обновился после proposal/approval, approval отсутствует или относится к другому hash, запуск блокируется.

## Состояния и события

`proposed → approved → running → completed|failed|cancelled`

Основные события: `agent.plan_scan_started`, `agent.plan_candidate_checked`, `agent.plan_agent_selected`, `agent.plan_dag_built`, `agent.plan_proposed`, `agent.plan_blocked`, `agent.plan_approved`, `agent.plan_rejected`, `agent.plan_cancelled`, `agent.plan_execution_started`, `agent.plan_completed`, `agent.plan_failed`, `agent.workflow_verification_completed`, `agent.workflow_verification_failed`, `agent.workflow_verification_inconclusive`.

Все переходы durable и привязаны к `proposal_id`; proposal и approval имеют provenance. Повтор одинакового запроса, approval и terminal execution идемпотентен.

## Границы безопасности

- Planner не исполняет произвольный код из task request.
- Все recipe inputs ограничены compiler и capability validators.
- Независимая проверка обязательна и не может быть отключена.
- Нельзя автоматически повышать autonomy level или активировать кандидатов.
- Для proposal lifecycle используй `plan → approve-plan → execute-plan`.
- Computer Control, shell и внешние side effects не входят в recipe.
- Running workflow отменяется через независимый StopController.
- Русский live stream отображает реальные события подбора, approval, выполнения и проверки; скрытый chain-of-thought не подменяется фиктивными рассуждениями.
