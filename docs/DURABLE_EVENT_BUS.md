# Durable Event Bus ORIGIN

Реализация: origin/core/events.py (DurableEventBus) и origin/core/storage.py (SQLiteStore schema v2). Используется только стандартная библиотека Python.

## Публикация и атомарность

DurableEventBus.publish(event) синхронно записывает EventRecord и строки доставки для всех активных consumers в одной SQLite-транзакции. Receipt возвращается только после успешного commit. При ошибке БД исключение передаётся вызывающему коду; временный in-memory fallback отсутствует.

event_id — ключ идемпотентности:
- Повтор идентичного EventRecord возвращает исходный sequence и duplicate=True, не создавая новые доставки.
- Повторное использование event_id с другим содержимым вызывает StorageConflictError.

Существующий append_event() остаётся низкоуровневой записью журнала и сам по себе не создаёт fan-out deliveries.

## Consumers и replay

Каждый consumer имеет стабильный consumer_id длиной не более 128 символов, без пробелов. Фильтры event_type, component, task_id, correlation_id записываются в SQLite и неизменяемы для этого ID. Для изменённых фильтров создаётся новый consumer_id.

По умолчанию subscribe(..., replay_existing=False) принимает только новые события после регистрации. replay_existing=True явно добавляет подходящие исторические события. Уникальный ключ consumer_id/event_id и INSERT OR IGNORE предотвращают сброс уже acknowledged deliveries при повторной регистрации.

Повторная регистрация с тем же ID и фильтрами реактивирует consumer и сохраняет pending deliveries. unsubscribe() деактивирует consumer, не удаляя pending rows. События, опубликованные в период деактивации, можно получить позднее только через явный replay_existing=True.

## Семантика доставки

- Гарантия — at-least-once.
- Успешный callback подтверждается в SQLite после возврата callback.
- Если процесс завершится после внешнего side effect callback, но до commit acknowledgement, callback может получить событие повторно.
- Exactly-once для произвольных внешних side effects не обещается. Обработчики должны быть идемпотентны по event_id.
- Ошибка callback увеличивает attempt_count, записывает ограниченный last_error и оставляет delivery pending.
- Следующие события этого же consumer не обгоняют failed event в рамках текущего dispatch; другие consumers продолжают обработку.
- Публикация события и fan-out rows атомарна: crash до commit не оставляет событие; crash после commit оставляет записи для восстановления.

## Ограничения первой версии

- Поддерживается один активный dispatcher process на одну БД. Межпроцессные leases/claims не реализованы.
- dispatch_pending(limit=...) ограничивает число попыток за вызов. Backlog хранится на диске, а не в ограниченной RAM очереди.
- SQLiteStore принадлежит вызывающему коду; закрытие DurableEventBus не закрывает store.
- Обычный EventBus остаётся отдельным in-memory API. TUI пока не подключён к DurableEventBus.
- Нет фоновых потоков, брокеров, сетевых служб и дополнительных зависимостей.

## Тесты

tests/test_durable_events.py покрывает commit-before-delivery, reopen recovery, acknowledgement, FIFO/retry, duplicate/conflict, explicit replay, filter matching, DB failure, rollback, deactivation, close и schema v1→v2 migration. Результат тестов определяется CI workflow PR #6.
