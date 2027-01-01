# Agent Planner & Explicit Approval Gate v0

## Назначение

Planner v0 принимает типизированный запрос, выбирает только активные неизменяемые agent candidates, проверяет их capabilities и contracts, строит bounded workflow и создаёт durable proposal. Исполнение невозможно до явного approval, привязанного к точному plan SHA-256.

В v0 поддерживается одна deterministic recipe: `math.evaluate`, с независимым verifier `math.verify_rational` по умолчанию.

Свободное разложение произвольного natural-language запроса не имитируется. Planner не использует LLM и не создаёт/одобряет/активирует агентов автоматически.

## Подготовка агентов

Сначала создать кандидатов:

```bash
python main.py agents create examples/agents/math-specialist.json
python main.py agents create examples/agents/math-verifier.json
```

Для каждого полученного candidate ID выполнить отдельно:

```bash
python main.py agents validate <candidate_id>
python main.py agents approve <candidate_id> --approved-by local_user --note "Проверенная спецификация"
python main.py agents activate <candidate_id> --activated-by local_user
```

Активация — отдельное явное действие. Planner рассматривает только ACTIVE кандидатов, у которых active pointer совпадает с immutable candidate и spec hash.

## Создание предложения

Пример запроса: [math-evaluate.json](../examples/tasks/math-evaluate.json).

```bash
python main.py agents plan examples/tasks/math-evaluate.json
```

Planner:
1. Проверяет структуру typed task request.
2. Находит активных исполнителей с capability `math.evaluate`.
3. Проверяет их input/output contracts через AgentFactory.
4. По умолчанию ищет отдельного verifier с capability `math.verify_rational`, отличной agent identity/version/candidate и непересекающимся capability set.
5. Детерминированно выбирает совместимую пару: сначала минимальный autonomy level, затем agent ID и candidate ID.
6. Строит workflow и фиксирует в самом plan поле `agent_pins`: candidate ID, version, spec SHA-256 и capability IDs для каждого используемого агента.
7. Публикует `agent.plan_proposed`; ничего не исполняет.

Если нужного агента нет, публикуется `agent.plan_blocked` с отсутствующими capabilities и причинами отказа кандидатов. Никакой новый кандидат автоматически не создаётся.

## Явное разрешение

После проверки предложения его можно повторно открыть по ID, затем одобрить отдельной командой:

```bash
python main.py agents show-plan <proposal_id>
python main.py agents approve-plan <proposal_id> --approved-by local_user --note "Разрешаю выполнить"
```

Отклонить предложение:

```bash
python main.py agents reject-plan <proposal_id> --rejected-by local_user --reason "Не запускать"
```

Отменить предложение до начала исполнения (в статусе proposed или approved):

```bash
python main.py agents cancel-plan <proposal_id> --cancelled-by local_user --reason "Отложить"
```

Уже запущенный workflow нельзя отменить через Planner v0. Независимый STOP для прерывания работающего workflow остаётся отдельной задачей; Planner v0 не заявляет такую возможность.

Запустить можно только одобренное предложение:

```bash
python main.py agents execute-plan <proposal_id>
```

Поле `--approved-by` фиксируется как audit actor label; само по себе оно не является аутентификацией ОС. Исполнение сверяет plan SHA-256 с хэшем в approval event. Сам plan hash включает `agent_pins`. И при approval, и непосредственно перед запуском проверяются active pointers, candidate IDs, versions, spec hashes и capability sets. Если содержимое плана изменено, агент обновился после предложения/approval, approval отсутствует или относится к другому hash, запуск блокируется; требуется новое предложение и новое разрешение.

## Состояния и события

`proposed → approved → running → completed|failed|cancelled`

Альтернативные переходы: proposed → rejected/cancelled, approved → cancelled; для running команда cancel делегирует запрос независимому STOP control plane. Proposal остаётся running, пока Coordinator не подтвердит безопасную остановку; после durable agent.plan_execution_cancelled статус становится cancelled. Отсутствие требуемого агента даёт blocked.

Все переходы durable и привязаны к `proposal_id`; proposal и approval имеют provenance. Повтор одинакового запроса, approval и terminal execution идемпотентен.

Основные события:
- `agent.plan_scan_started`
- `agent.plan_candidate_checked`
- `agent.plan_agent_selected`
- `agent.plan_dag_built`
- `agent.plan_proposed`
- `agent.plan_blocked`
- `agent.plan_approved`
- `agent.plan_rejected`
- `agent.plan_cancelled`
- `agent.plan_execution_started`
- `agent.plan_stop_requested`
- `agent.plan_execution_cancelled`
- `agent.plan_completed`
- `agent.plan_failed`

## Границы безопасности

- Planner не исполняет произвольный код из task request.
- В v0 только typed task type `math.evaluate`.
- По умолчанию включён независимый verifier gate.
- Нельзя автоматически повышать autonomy level или активировать кандидатов.
- Низкоуровневая команда `agents coordinate workflow.json` остаётся прямым явным запуском предоставленного пользователем workflow; для proposal lifecycle используй `plan → approve-plan → execute-plan`.
- Computer Control, shell и внешние side effects не входят в recipe.
- Running workflow отменяется только через независимый StopController; детали и безопасные границы — в [INDEPENDENT_STOP_V0.md](INDEPENDENT_STOP_V0.md).
- Русский live stream отображает реальные события подбора, approval и выполнения; скрытый chain-of-thought не подменяется фиктивными рассуждениями.
