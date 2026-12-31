# Следующая задача ORIGIN

Приоритет: P0
Статус: verification_pending

## Текущий этап — in-process Event Bus
- Реализация: origin/core/events.py.
- Типы: origin/core/models.py / EventRecord.
- Публичный API: origin.core.EventBus.
- Контракт: docs/EVENT_BUS.md.
- Тесты: tests/test_event_bus.py.
- Гарантии: FIFO bounded queue; publish только enqueue; dispatch_pending вызывает subscribers явно; фильтры точные по event_type/component/task_id/correlation_id; ошибки обычных callbacks изолированы; close запрещает новую работу, но pending events остаются drainable.
- Нет фоновых потоков, брокера, сети, SQLite или интеграции с TUI.
- Пройти полный CI на Python 3.11–3.14, включая прежние 40 tests и Event Bus tests, плюс setup/doctor/platform/TUI smoke test.

## Следующая инженерная задача после проверки Event Bus — SQLite persistence
1. Спроектировать storage schema для TaskEnvelope, TaskGraph/TaskNode, OperationRecord, VerificationRecord, ProvenanceRecord и EventRecord.
2. Версионированные SQL migrations; migration ledger; транзакционные обновления; foreign keys и индексы.
3. Сохранение/чтение typed models через явный codec с round-trip.
4. Не терять accepted events: определить storage transaction boundary прежде, чем связать EventBus с persistent journal.
5. Тестировать создание новой БД, миграции с каждой предыдущей версии, rollback транзакции, integrity checks, ссылки, уникальность ID, восстановление после reopen и конкурентные операции.
6. SQLite — отдельный PR; не добавлять storage в текущий Event Bus пакет.

## Ограничения
- Не подключать Event Bus к TUI, пока не принята политика обработки ошибок и границы хранения.
- Не реализовывать клики и клавиатурный ввод до общего DesktopAdapter, permission diagnostics и conformance-тестов read-only observation.
- Не начинать собственную нейросеть раньше измеримой математической/символической baseline.
- Не добавлять зависимости, если задачу можно решить стандартной библиотекой Python.

## Передача следующему агенту
Обновить PROJECT_STATE.md, WORK_LOG.md и NEXT_TASK.md. DECISIONS.md менять только при новом решении пользователя. Указать тесты, branch, commit и PR. Не заявлять о проверках, которые не запускались.
