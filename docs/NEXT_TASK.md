# Следующая задача ORIGIN

Приоритет: P0
Статус: ready

## Завершённый этап — SQLite persistence
- Реализация: origin/core/storage.py.
- Публичный API: origin.core.SQLiteStore.
- Контракт: docs/SQLITE_STORAGE.md.
- Тесты: tests/test_storage.py.
- Schema v1, migration ledger, foreign keys, индексы, canonical JSON payloads и транзакционные операции.
- Полный suite: 75/75 tests в CI на Python 3.11, 3.12, 3.13 и 3.14; run 53029744640.
- На каждом Python matrix также прошли setup, doctor, platform и TUI smoke test.
- Проверенный кодовый commit: 7f63547643f2ff628a6200403fc7470b265575cf6adfbe89a14627cd8e3bb72a.
- PR #5 открыт поверх PR #4: https://github.com/alexalxandrov/AI/pull/5.
- SQLiteStore пока не подключён автоматически к EventBus/TUI.

## Следующая задача — durable EventBus integration
1. Спроектировать explicit adapter/publisher, связывающий EventBus и SQLiteStore.
2. Событие нельзя считать durable accepted, пока append в SQLite не завершён commit.
3. Повторные попытки должны быть идемпотентны по event_id; duplicate event handling явно определить.
4. Определить порядок persist/enqueue и поведение при отказе БД, переполнении in-memory queue и закрытии EventBus.
5. Не обещать атомарность SQLite + in-memory queue при падении процесса; определить восстановление pending records по durable log.
6. Тестировать повторные event_id, БД failure, recovery/replay после reopen, FIFO и рассогласование между durable history и in-memory delivery queue.
7. TUI интеграция — отдельный этап после durable EventBus integration.

## Ограничения
- Не начинать собственную нейросеть раньше измеримой математической/символической baseline.
- Не реализовывать клики и keyboard input до общего DesktopAdapter, permission diagnostics и read-only observation conformance tests.
- Не добавлять зависимости, если задачу можно решить стандартной библиотекой Python.

## Передача следующему агенту
Обновить PROJECT_STATE.md, WORK_LOG.md и NEXT_TASK.md; DECISIONS.md менять только при новом решении пользователя. Указать tests, branch, commit и PR. Не заявлять о проверках, которые не запускались.
