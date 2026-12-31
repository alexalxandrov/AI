# Task Runtime v0

Реализация: origin/core/task_runtime.py. Публичный API экспортируется из origin.core. Используются только модели ядра, SQLiteStore и DurableEventBus; сторонние зависимости не добавляются.

## Назначение и границы

TaskRuntime отвечает за приём задачи, устойчивое хранение TaskEnvelope, lifecycle статусов, сохранение DAG-графов, provenance и ordered event trace.

TaskRuntime v0 не:
- выполняет TaskNode и не вызывает solver;
- запускает параллельные ветви;
- принимает решения reasoning;
- подключает TUI;
- управляет окнами, мышью, клавиатурой или ОС.

DAG в этой версии описывает план и зависимости, но не разрешает параллельное выполнение.

## Публичные операции

| API | Контракт |
|---|---|
| TaskRuntime(store) | Принимает SQLiteStore и создаёт DurableEventBus поверх того же connection owner. Store принадлежит вызывающему коду. |
| submit_task(TaskEnvelope) | Принимает новую задачу со статусом QUEUED. Сохраняет TaskEnvelope, input ProvenanceRecord и task.received в одной транзакции. |
| transition_task(task_id, status, reason=None) | Проверяет переход статуса, обновляет TaskEnvelope и публикует task.status_changed атомарно. |
| retry_failed_task(parent_task_id, child_task) | Разрешает повтор только для FAILED parent и только через новый QUEUED child с parent_task_id. |
| save_task_graph(TaskGraph) | Проверяет существование задачи; сохраняет graph, derived provenance и task.graph_created атомарно. |
| cancel_task(task_id, reason=...) | Кооперативно фиксирует CANCELLED. Вызывается только после достижения исполнителем безопасной контрольной точки. |
| get_trace(task_id) | Возвращает TaskEnvelope, DAG-графы, StoredEvent с DB sequence и связанные ProvenanceRecord. |
| dispatch_events(limit=...) | Явно доставляет durable subscriptions в выбранной вызывающим кодом точке приложения. |

## Lifecycle и переходы

| Текущий статус | Разрешённые следующие статусы |
|---|---|
| QUEUED | RUNNING, BLOCKED, CANCELLED, NEEDS_CLARIFICATION, UNSUPPORTED |
| RUNNING | SUCCEEDED, FAILED, BLOCKED, CANCELLED, NEEDS_CLARIFICATION |
| BLOCKED | QUEUED, FAILED, CANCELLED |
| NEEDS_CLARIFICATION | CANCELLED |
| SUCCEEDED | Нет; терминальный |
| FAILED | Нет; терминальный |
| CANCELLED | Нет; терминальный |
| UNSUPPORTED | Нет; терминальный |

Повторная команда на уже установленный статус является no-op и не создаёт событие. Любой другой недопустимый переход вызывает TaskTransitionError и не меняет task/event history.

FAILED не возвращается в QUEUED. Для повторной попытки создаётся новая задача с новым task_id и parent_task_id, равным ID исходной FAILED-задачи. История родителя не меняется. NEEDS_CLARIFICATION также не переводится обратно в QUEUED без отдельного trace изменения входа; уточнение оформляется новой дочерней задачей, сохраняющей связь с исходным запросом.

## Транзакционные гарантии

- Новая задача, input provenance и task.received коммитятся вместе либо не сохраняются.
- Смена статуса и task.status_changed коммитятся вместе.
- TaskGraph, derived provenance и task.graph_created коммитятся вместе.
- Ошибка записи event/delivery ledger откатывает изменение task/graph/provenance.
- task.received использует детерминированный event_id по task_id; повтор идентичного submit возвращает исходный durable event, не создаёт дубликат.
- Повторное использование task_id с другим содержимым или graph_id с другим графом отклоняется конфликтом.
- DB sequence событий сохраняется и восстанавливается после reopen.

## Provenance

На вход задачи создаётся provenance record типа user_input. Сохраняются request source, hash входного текста и task type; полный исходный текст дополнительно в provenance не дублируется, он находится в TaskEnvelope.

Для DAG создаётся derived_value provenance, связанный с input provenance через parent_ids. Если TaskEnvelope имеет parent_task_id, его input provenance также ссылается на input provenance родительской задачи. get_trace() рекурсивно поднимает эти provenance ancestors, поэтому lineage повторов и уточняющих дочерних задач доступен непосредственно в трассе. События содержат provenance_ids.

## Отмена

TaskRuntime не прерывает код, процессы, системные вызовы или внешние действия. Worker/solver обязан проверить запрос отмены на безопасной контрольной точке, остановить работу и только затем вызвать переход в CANCELLED. Emergency STOP для Computer Control остаётся независимым и может работать без reasoning/runtime.

## Проверки и ограничения

tests/test_task_runtime.py покрывает submit, replay idempotency, identity conflicts, transitions, terminal FAILED, rollback, graph/provenance atomicity, retries as child tasks, cooperative cancellation and trace recovery after reopen.

В v0 нет distributed locks, parallel executor, solver, TUI integration или exactly-once внешних side effects.
