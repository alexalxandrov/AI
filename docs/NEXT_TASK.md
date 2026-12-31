# Следующая задача ORIGIN

Приоритет: P0
Статус: ready

## Завершённый этап — in-process Event Bus
- Реализация: origin/core/events.py.
- Тип: origin/core/models.py / EventRecord.
- Публичный API: origin.core.EventBus.
- Контракт: docs/EVENT_BUS.md.
- Тесты: tests/test_event_bus.py.
- 54/54 теста пройдены в CI на Python 3.11, 3.12, 3.13 и 3.14; run 53029060686, commit ebdcf321755e233aae7ee977d81d0018b86a624e2aa02008df03e83be1ef29c4.
- Все matrix jobs также прошли setup, doctor, platform и TUI smoke test.
- PR #4 открыт поверх PR #3: https://github.com/alexalxandrov/AI/pull/4.
- EventBus пока не подключён к TUI и не обеспечивает persistence.

## Следующая инженерная задача — SQLite persistence
1. Спроектировать storage schema для TaskEnvelope, TaskGraph/TaskNode, OperationRecord, VerificationRecord, ProvenanceRecord и EventRecord.
2. Версионированные SQL migrations; migration ledger; транзакционные обновления; foreign keys и индексы.
3. Сохранение/чтение typed models через явный codec с JSON round-trip.
4. Не терять accepted events: определить storage transaction boundary прежде, чем связать EventBus с persistent journal.
5. Тестировать создание новой БД, миграции с каждой предыдущей версии, rollback транзакции, integrity checks, ссылки, уникальность ID, восстановление после reopen и конкурентные операции.
6. SQLite — отдельный PR; не добавлять storage в Event Bus PR.
7. Не подключать persistent store к TUI до проверки API, транзакций и миграций.

## Ограничения
- Не подключать Event Bus к TUI, пока не принята политика обработки ошибок и границы хранения.
- Не реализовывать клики и клавиатурный ввод до общего DesktopAdapter, permission diagnostics и conformance-тестов read-only observation.
- Не начинать собственную нейросеть раньше измеримой математической/символической baseline.
- Не добавлять зависимости, если задачу можно решить стандартной библиотекой Python.

## Передача следующему агенту
Обновить PROJECT_STATE.md, WORK_LOG.md и NEXT_TASK.md. DECISIONS.md менять только при новом решении пользователя. Указать тесты, branch, commit и PR. Не заявлять о проверках, которые не запускались.
