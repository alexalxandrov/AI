# Agent Planner & Explicit Approval Gate v0

## Назначение

Planner принимает типизированный запрос, выбирает только активные неизменяемые agent candidates, проверяет capabilities и contracts, строит bounded workflow и создаёт durable proposal. Исполнение невозможно до явного approval, привязанного к точному plan SHA-256.

Поддерживаются legacy math.evaluate и четыре typed reasoning recipes:
- equation → math.solve_equation
- propositional_logic → logic.propositional
- horn_deduction → logic.horn_deduction
- graph_path → graph.shortest_path

Для четырёх recipes используются audited capability paths: каждая capability выполняет solver и независимый oracle до возврата успешного результата. Расхождение oracle приводит к ошибке операции; Coordinator не получает успешный handoff.

**Важная граница текущего этапа:** эти четыре recipe пока используют независимую проверку внутри capability, а не отдельного verifier-agent step в workflow. Только legacy math.evaluate использует отдельную пару executor + math.verify_rational через Coordinator verifier gate. Отдельные verifier capabilities и agent handoffs для остальных четырёх доменов остаются следующим этапом.

Свободное разложение произвольного natural-language запроса не имитируется. Planner не использует LLM и не создаёт/одобряет/активирует агентов автоматически.

## Подготовка агентов

Создание candidate — отдельная операция:

```bash
python main.py agents create <agent-spec.json>
python main.py agents validate <candidate_id>
python main.py agents approve <candidate_id> --approved-by local_user --note "Проверенная спецификация"
python main.py agents activate <candidate_id> --activated-by local_user
```

Активация — отдельное явное действие. Planner рассматривает только ACTIVE кандидатов, у которых active pointer совпадает с immutable candidate и spec hash.

Для recipe-агента capability и input contract должны соответствовать домену, а output contract — объекту с полем result (object). Sample output проверяется до включения кандидата в proposal.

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
3. Ищет активного агента с точной capability и совместимыми input/output contracts.
4. Детерминированно выбирает минимальный autonomy level, затем agent ID и candidate ID.
5. Фиксирует candidate ID, version, spec SHA-256 и полный capability set в agent_pins.
6. Публикует agent.plan_proposed; ничего не исполняет.

Если совместимого агента нет, публикуется agent.plan_blocked с отсутствующей capability и рекомендацией подготовить candidate. Никакой новый кандидат автоматически не создаётся.

Для recipe типов независимая проверка обязательна: requires_verification: false отклоняется. В текущем этапе она выполняется audited capability path. Для legacy math.evaluate Planner по умолчанию ищет отдельного verifier с math.verify_rational, отличной agent identity/version/candidate и непересекающимся capability set.

## Явное разрешение

После проверки предложения его можно повторно открыть по ID, затем одобрить отдельной командой:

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

Поле --approved-by фиксируется как audit actor label; само по себе оно не является аутентификацией ОС. Исполнение сверяет plan SHA-256 с хэшем в approval event. Сам plan hash включает agent_pins. И при approval, и непосредственно перед запуском проверяются active pointers, candidate IDs, versions, spec hashes и capability sets. Если содержимое плана изменено, агент обновился после предложения/approval, approval отсутствует или относится к другому hash, запуск блокируется.

## Состояния и события

proposed → approved → running → completed|failed|cancelled

Все переходы durable и привязаны к proposal_id; proposal и approval имеют provenance. Повтор одинакового запроса, approval и terminal execution идемпотентен.

Основные события: agent.plan_scan_started, agent.plan_candidate_checked, agent.plan_agent_selected, agent.plan_dag_built, agent.plan_proposed, agent.plan_blocked, agent.plan_approved, agent.plan_rejected, agent.plan_cancelled, agent.plan_execution_started, agent.plan_stop_requested, agent.plan_execution_cancelled, agent.plan_completed, agent.plan_failed.

## Границы безопасности

- Planner не исполняет произвольный код из task request.
- Все recipe inputs ограничены compiler и capability validators.
- Независимая проверка для recipes не отключается.
- Нельзя автоматически повышать autonomy level или активировать кандидатов.
- Низкоуровневая команда agents coordinate workflow.json остаётся прямым явным запуском предоставленного пользователем workflow; для proposal lifecycle используй plan → approve-plan → execute-plan.
- Computer Control, shell и внешние side effects не входят в recipe.
- Running workflow отменяется только через независимый StopController.
- Русский live stream отображает реальные события подбора, approval и выполнения; скрытый chain-of-thought не подменяется фиктивными рассуждениями.
