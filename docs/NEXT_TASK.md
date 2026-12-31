# Следующая задача ORIGIN

Приоритет: P0
Статус: ready

## Durable Event Bus — реализация в PR #6
- Реализация: origin/core/events.py (DurableEventBus) и origin/core/storage.py (SQLite schema v2).
- Публикация атомарно записывает событие и fan-out deliveries; receipt возвращается только после commit.
- Stable consumer IDs, неизменяемые фильтры, explicit historical replay, persisted acknowledgement и retry.
- Семантика at-least-once; callback обязан быть идемпотентным по event_id.
- Один активный dispatcher process на БД; межпроцессные leases/claims не реализованы.
- Обычный EventBus остаётся отдельным in-memory API; TUI пока не подключён.
- Код и tests/test_durable_events.py отправлены в PR #6. Результат CI нужно записать после выполнения workflow; до этого проверки не считать пройденными.

## Следующая задача — Task Runtime v0
Создать application service, который связывает TaskEnvelope, TaskGraph, SQLiteStore и DurableEventBus без реализации solver или TUI.

### Критерии приёмки
1. TaskRuntime принимает TaskEnvelope, сохраняет его до публикации task.received и возвращает устойчивый task_id.
2. Управляет разрешёнными переходами TaskStatus; недопустимый переход отклоняется и не оставляет ложного события.
3. Сохраняет TaskGraph только для существующей задачи и атомарно обновляет trace через task.graph_created / task.status_changed.
4. На каждом событии сохраняются task_id и correlation_id; event sequence и provenance остаются доступны.
5. Restart/reopen восстанавливает task и последние события без дублирования event_id.
6. Тесты проверяют lifecycle, rollback, повторную команду, недопустимые переходы и восстановление.
7. main.py пока не получает сложную CLI-логику; TaskRuntime сначала тестируется как отдельный сервис.

## Ограничения
- Не подключать готовые LLM, pretrained weights, gradient descent или обучение на корпусах.
- Не начинать neural engine до измеримого математического/символического baseline.
- Не подключать TUI к потоку до готовности TaskRuntime.
- Не реализовывать клики/печать Computer Control до DesktopAdapter, permission diagnostics и read-only observation conformance tests.
- Не заявлять межпроцессный exactly-once или конкурентные claims в текущем DurableEventBus.

## Передача следующему агенту
Обновить PROJECT_STATE.md, WORK_LOG.md и NEXT_TASK.md; DECISIONS.md менять только при новом решении пользователя. Указать tests, branch, commit и PR. Не заявлять о проверках, которые не запускались.
