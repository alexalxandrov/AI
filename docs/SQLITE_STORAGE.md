# SQLite persistence ORIGIN

Реализация: `origin/core/storage.py`. API экспортируется из `origin.core`. Используется только стандартная библиотека `sqlite3`; сторонние зависимости и фоновые службы не нужны.

## Назначение и границы

SQLiteStore — первый локальный транзакционный persistence layer для typed core records. Он хранит полную каноническую JSON-запись и отдельные индексированные поля, необходимые для поиска и внешних ограничений. Он не запускает reasoning, EventBus, TUI, OS control и не отправляет данные по сети.

EventBus пока не подключён к SQLite. Его FIFO-очередь и history остаются только in-memory; сохранение событий выполняется отдельным явным вызовом `append_event()`. Семантика durable publish/dispatch будет отдельным этапом.

## Схема и миграции

- Текущая версия схемы: `SCHEMA_VERSION = 2`.
- Таблица `schema_migrations` содержит применённые версии и UTC timestamp.
- При открытии `SQLiteStore(path)` применяются отсутствующие миграции.
- Каждая миграция применяется в транзакции; набор DDL и запись версии атомарны.
- База с номером schema version выше поддерживаемой отклоняется через `UnsupportedSchemaVersionError`; downgrade и автоматическое удаление/перестройка данных не выполняются.
- Версия 1 создаёт таблицы tasks, task_graphs, task_nodes, task_node_dependencies, task_node_parents, operations, verifications, provenance, provenance_parents, events и индексы. Версия 2 добавляет event_consumers и event_deliveries для durable fan-out, retry и acknowledgement.
- Для SQLite включены foreign keys, busy timeout и synchronous=FULL. Родительский каталог файла БД должен уже существовать; setup не создаёт произвольные директории за пользователя.

## Транзакции

`with store.transaction():` выполняет `BEGIN IMMEDIATE`. Вложенные transaction-блоки используют SAVEPOINT. Исключение откатывает соответствующую транзакцию или savepoint; исключение внешнего блока откатывает также вложенные успешные записи.

Каждый публичный save/append метод атомарен самостоятельно и может участвовать во внешней транзакции.

## Модели и методы

| Метод | Поведение |
|---|---|
| `save_task(TaskEnvelope, overwrite=False)` | Добавляет задачу. Повторный task_id отклоняется; перезапись только при явном `overwrite=True`. |
| `get_task(task_id)` | Восстанавливает TaskEnvelope из canonical JSON. |
| `save_task_graph(TaskGraph)` | Одной транзакцией пишет graph, все nodes, dependency edges и parent links. |
| `get_task_graph(graph_id)` | Восстанавливает TaskGraph из canonical JSON. |
| `save_operation(OperationRecord)` / `get_operation(id)` | Append-only операция; node_id, если указан, должен принадлежать графу той же задачи. |
| `save_verification(VerificationRecord)` / `get_verification(id)` | Append-only запись проверки. task_id, если указан, должен существовать. |
| `save_provenance(ProvenanceRecord)` / `get_provenance(id)` | Append-only provenance. Родительские записи должны существовать до сохранения child. |
| `append_event(EventRecord)` | Append-only событие; возвращает монотонный в рамках БД sequence. |
| `get_event(event_id)` | Восстанавливает EventRecord. |
| `list_events(...)` | Читает события в порядке возрастания sequence; поддерживает task_id, correlation_id, event_type и limit. |
| `register_event_consumer(...)` / `deactivate_event_consumer(id)` | Сохраняет стабильный consumer ID и фильтры; деактивация не удаляет pending deliveries. |
| `publish_event(EventRecord)` | Атомарно записывает event и все fan-out delivery rows; одинаковый event_id/content идемпотентен. |
| `pending_event_deliveries(...)` / `count_pending_event_deliveries(...)` | Возвращает незавершённые доставки в порядке event sequence. |
| `acknowledge_event_delivery(...)` / `fail_event_delivery(...)` | Фиксирует успешную доставку или ошибку и увеличивает attempt_count. |
| `integrity_check()` | Возвращает результат SQLite PRAGMA integrity_check. |
| `foreign_key_check()` | Возвращает строки PRAGMA foreign_key_check; пустой tuple означает отсутствие обнаруженных нарушений. |

Таблица event_consumers хранит consumer ID, неизменяемые фильтры и active flag. Таблица event_deliveries имеет составной ключ consumer_id/event_id и хранит pending/acknowledged, attempt_count, last_error и timestamps. Внешние ключи связывают delivery ledger с реестром и журналом событий.

## Внешние ограничения

- task.parent_task_id → tasks.task_id.
- task_graph.task_id → tasks.task_id.
- TaskNode принадлежит TaskGraph; dependency и parent links проверяются composite foreign keys внутри того же graph_id.
- OperationRecord.task_id → tasks.task_id; node_id должен ссылаться на узел графа той же задачи (проверка приложения плюс FK).
- VerificationRecord.task_id, если присутствует, → tasks.task_id.
- ProvenanceRecord.parent_ids → ранее сохранённые provenance records.
- EventRecord.task_id, если присутствует, → tasks.task_id.
- ID для append-only записей уникальны; дубликаты не перезаписываются.

## Отказоустойчивость и конкурентность

Один экземпляр SQLiteStore защищает доступ к connection через RLock и использует один SQLite connection с `check_same_thread=False`. Параллельные вызовы из нескольких потоков сериализуются на объекте. Для нескольких процессов/экземпляров применяются SQLite locking и `busy_timeout=5000`; вызывающая сторона должна обрабатывать исчерпание времени ожидания/OperationalError и решать, допустим ли повтор операции.

`close()` идемпотентен. После закрытия новые операции возвращают StorageClosedError. Нельзя закрывать объект внутри активной транзакции.

## Формат и доверие к данным

- Полное тело модели хранится как JSON, создаваемый моделью через `to_json()`; round-trip проверяется тестами.
- В SQL отдельно дублируются ID, статусы, timestamps и search keys. JSON остаётся каноническим payload record.
- Модели уже проверяют JSON-safe payloads, статусы, timezone и hashes. SQLite добавляет referential integrity, уникальность и атомарность.
- Сохранённый JSON не следует рассматривать как исполняемый код; чтение вызывает только строго заданные `from_json()` конкретных dataclasses.
- Текст запросов/данные задач сохраняются локально в незашифрованном SQLite-файле. ОС-права доступа и резервное копирование файла остаются ответственностью пользователя/следующего слоя.

## Проверка

`tests/test_storage.py` покрывает создание и повторное применение миграций, round-trip всех типов, графовую целостность, внешние ссылки, дубликаты, транзакционный rollback, savepoints, reopen, параллельные записи, integrity checks, закрытие и отказ при более новой schema version.



Durable delivery реализован через DurableEventBus; его семантика, recovery и ограничения описаны в DURABLE_EVENT_BUS.md.
