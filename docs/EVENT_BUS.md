# Event Bus ORIGIN

Реализация: origin/core/events.py. Использует только стандартную библиотеку Python. Не создаёт потоков, процессов, сетевых соединений или брокеров и не пишет на диск.

## Контракт

1. publish(event: EventRecord) добавляет событие в ограниченную FIFO-очередь и bounded in-memory history, затем возвращает EventPublishReceipt. Подписчики при publish не вызываются.
2. subscribe(handler, event_type, component, task_id, correlation_id) регистрирует callback и возвращает subscription_id. Фильтры необязательны и сравниваются точно, без wildcard.
3. dispatch_pending(limit=1000) извлекает события FIFO и синхронно вызывает подходящих подписчиков в порядке регистрации. Вызывающая сторона сама выбирает безопасное место цикла приложения, где выполнить dispatch.
4. Обычные исключения Exception конкретного обработчика попадают в EventDispatchReport.failures; следующий обработчик и следующие события продолжают выполняться. KeyboardInterrupt/SystemExit и другие BaseException не подавляются.
5. unsubscribe(subscription_id) удаляет подписку; повторное удаление возвращает false.
6. close() запрещает новые publish/subscribe. Уже принятые события остаются в очереди и могут быть обработаны через dispatch_pending() после close().
7. Очередь ограничена queue_limit. При переполнении publish бросает EventQueueFullError и не принимает/не скрывает новое событие. Последние события в memory history ограничиваются history_limit.
8. dispatch_pending не удерживает внутренний lock во время вызова callback. Одновременно допускается только один drainer; конкурентный вызов dispatch_pending получает EventBusBusyError.

## Почему два этапа

Публикация не ждёт выполнения callback и поэтому не блокирует вычислительную операцию пользовательским обработчиком. Доставка callback выполняется явно, синхронно и в FIFO-порядке в отдельной точке event loop. Это компромисс между low-latency enqueue, детерминированной доставкой и требованием не создавать фоновые worker threads.

## Границы и гарантии

- EventBus — только in-process механизм доставки, не durable event log.
- Bounded history — временный диагностический буфер; при вытеснении старые события исчезают из памяти.
- Queue overflow никогда не маскируется тихим удалением: вызывающий код получает исключение и должен решить, повторять ли публикацию/останавливать задачу.
- Изоляция subscribers относится к обычным Exception. Системные сигналы завершения процесса не перехватываются.
- Нет exactly-once между перезапусками, транзакций, SQLite, сетевого брокера или интеграции с TUI.
- Callbacks должны быть короткими; они исполняются внутри явного dispatch_pending. Медленный callback замедляет drainer, но не сам publish/вычислительный шаг, который поставил событие в очередь.


## Durable delivery

DurableEventBus использует SQLiteStore и stable consumer IDs; обычный EventBus остаётся in-memory вариантом. Их гарантии различаются. Подробности — в DURABLE_EVENT_BUS.md.
