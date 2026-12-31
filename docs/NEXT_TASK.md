# Следующая задача ORIGIN

Приоритет: P0
Статус: verification_pending

## Текущий этап — SQLite persistence
- Реализация: origin/core/storage.py.
- Публичный API: origin.core.SQLiteStore.
- Контракт: docs/SQLITE_STORAGE.md.
- Тесты: tests/test_storage.py.
- Схема v1, migration ledger, foreign keys, индексы, canonical JSON payloads и транзакционные операции.
- Проверить 75 тестов (9 bootstrap + 31 model + 14 event-bus + 21 storage) на Python 3.11–3.14, а также setup, doctor, platform, TUI smoke test.
- До CI успеха не объявлять storage verified.
- PR #5 основан на PR #4; порядок интеграции: #2 → #3 → #4 → #5.

## Следующая инженерная задача после проверки SQLite — durable event integration
1. Спроектировать explicit adapter/publisher, который связывает EventBus с SQLite.
2. Успешно принятые durable events не должны считаться опубликованными, пока SQLite append не зафиксирован.
3. Повторные попытки должны быть идемпотентны по event_id; duplicate event handling — явный, без потери.
4. Определить порядок append vs enqueue и поведение при отказе БД/переполнении очереди/закрытии EventBus.
5. Не обещать атомарность SQLite + in-memory queue при аварийном завершении процесса; определить восстановление pending records.
6. Добавить тесты crash/reopen/replay, повторных event_id и failure path.
7. TUI интеграция — отдельным этапом после durable event integration.

## Ограничения
- Не начинать собственную нейросеть раньше измеримой математической/символической baseline.
- Не реализовывать клики и keyboard input до общего DesktopAdapter, permission diagnostics и read-only observation conformance tests.
- Не добавлять зависимости, если задачу можно решить стандартной библиотекой Python.

## Передача следующему агенту
Обновить PROJECT_STATE.md, WORK_LOG.md и NEXT_TASK.md; DECISIONS.md менять только при новом решении пользователя. Указать tests, branch, commit и PR. Не заявлять о проверках, которые не запускались.
