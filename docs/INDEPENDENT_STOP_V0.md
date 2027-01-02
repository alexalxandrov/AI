# Independent STOP & Workflow Cancellation v0

## Назначение

STOP — отдельный host/runtime control plane. Он не является reasoning capability, не принадлежит агенту, не зависит от TUI renderer и не может быть заблокирован ошибкой stream callback.

В v0 STOP действует кооперативно: фиксирует durable request и останавливает workflow на ближайшей безопасной границе. Произвольный Python/native код принудительно не прерывается.

## Архитектура

- CancellationToken — thread-safe локальный флаг для Ctrl+C/SIGTERM и кооперативных проверок.
- StopController — durable STOP plane поверх SQLite и DurableEventBus. Запрос сохраняется как agent.workflow_stop_requested с provenance типа user_input.
- AgentCoordinator проверяет STOP до workflow start, до запуска каждого шага, после завершения шага и перед terminal commit.
- AgentRuntime передаёт token в ReasoningEngine.
- ReasoningEngine проверяет token перед capability execution, фиксирует отменённые операции как OperationStatus.CANCELLED и переводит задачу в TaskStatus.CANCELLED.
- Coordinator сохраняет уже завершённые outputs, помечает все незапущенные workflow steps как cancelled и записывает agent.workflow_cancelled.
- AgentPlanner переводит proposal в cancelled после подтверждения Coordinator через agent.plan_execution_cancelled.

## Запуск и остановка

Обычный запуск одобренного proposal:

~~~sh
python main.py agents execute-plan <proposal_id>
~~~

Ctrl+C или SIGTERM запрашивает cooperative STOP. Для остановки из другого терминала или отдельного TUI-процесса:

~~~sh
python main.py agents stop <workflow_id> --requested-by operator --reason "Остановить выполнение"
~~~

Для running proposal можно использовать:

~~~sh
python main.py agents cancel-plan <proposal_id> --cancelled-by operator --reason "Остановить выполнение"
~~~

Команда TUI:

~~~text
ORIGIN> stop <workflow_id>
~~~

Workflow ID доступен в сохранённом plan JSON через:

~~~sh
python main.py agents show-plan <proposal_id>
~~~

Для низкоуровневого workflow команда agents coordinate также поддерживает Ctrl+C/SIGTERM и внешнюю команду agents stop. В интерактивном reasoning TUI Ctrl+C передаёт token в ReasoningEngine.

## Семантика принятия STOP и гонки

- STOP считается принятым после durable commit события agent.workflow_stop_requested.
- Если terminal workflow event уже зафиксирован раньше, новый STOP отклоняется.
- Запрос STOP и terminal success/failure сериализуются через SQLite transaction. Если STOP commit произошёл первым, workflow не может завершиться succeeded/failed; он завершается cancelled.
- Если terminal commit произошёл первым, STOP отклоняется как опоздавший.
- Replay и STOP требуют не более одного durable terminal workflow event. Несколько `agent.workflow_completed`, `agent.workflow_failed` или `agent.workflow_cancelled` означают противоречивую историю и приводят к fail-closed отказу; система не выбирает последнее событие по времени/порядку.
- Повторный STOP идемпотентен и возвращает существующий event ID.
- После STOP не выполняются новые agent steps. Уже завершённые outputs и provenance сохраняются; незапущенные шаги получают отдельные cancelled events.
- Нет автоматического restart. Повторный запуск требует нового явного решения пользователя.

### Проверенная матрица commit ordering

Для terminal success и terminal failure проверяются оба порядка фиксации. Все четыре направления покрыты; STOP-wins и terminal-wins сценарии используют независимые SQLite connections:

| Сначала фиксируется | Затем запрашивается | Ожидаемый результат |
|---|---|---|
| STOP | terminal success | workflow CANCELLED |
| terminal success | STOP | STOP отклонён как поздний |
| STOP | terminal failure | workflow CANCELLED |
| terminal failure | STOP | STOP отклонён как поздний |

Дополнительно проверяется конкурентная идемпотентность двух STOP requests. Cross-connection tests используют file-backed SQLite; terminal-wins сценарии удерживают terminal transaction и подтверждают, что второй connection дошёл до BEGIN IMMEDIATE до освобождения terminal commit.

## Stream callbacks

Renderer и event callbacks — presentation-only. Их исключения не должны:
- прерывать сохранение durable events;
- мешать фиксации STOP;
- заставлять Coordinator запускать следующий шаг;
- подменять terminal status.

Реальные STOP события отображаются по-русски: STOP запрошен, шаг отменён, операция отменена, сценарий отменён.

## Ограничения и безопасность

- Никакого принудительного убийства произвольного кода или процессов.
- Для коротких встроенных capabilities v0 проверяет STOP до и после операции. Долгие capabilities обязаны реализовать собственный cooperative cancellation contract.
- Если native capability не поддерживает отмену, STOP будет применён на ближайшей безопасной границе после её возврата.
- requested_by — audit label, не механизм аутентификации. Доступ к SQLite-файлу и команде STOP должен защищаться правами ОС.
- STOP не меняет capability permissions и не повышает autonomy.
- SQLite schema v3 расширяет допустимые operation statuses для durable cancelled records.

## Основные события

- agent.workflow_stop_requested
- agent.workflow_step_cancelled
- agent.execution_cancelled
- reasoning.operation_cancelled
- agent.workflow_cancelled
- agent.plan_stop_requested
- agent.plan_execution_cancelled

## Проверки

Тесты покрывают:
- token idempotency и fail-closed checker;
- STOP до workflow start;
- STOP между executor и verifier;
- callback exception во время STOP;
- STOP непосредственно перед terminal workflow success;
- повторный STOP и отказ после terminal event;
- ReasoningEngine cancellation между операциями;
- cancelled operation persistence и SQLite schema migration.
