# Журнал работ ORIGIN

Журнал дополняется; старые записи не переписываются.

## 2026-12-31 — Bootstrap и документация v1
- Создан root main.py с setup, doctor, базовым русским TUI и импортом Markdown Skills.
- Добавлены конституция, архитектура, требования, security, provenance, reasoning/TUI, action protocol и roadmap.
- Создан и слит PR #1.

## 2026-12-31 — Kali Linux и межагентная передача
- Подтверждена основная Linux-машина Kali Linux.
- Read-only runtime detection определила Kali GNU/Linux Rolling / XFCE / X11.
- Пользовательская проверка: Python 3.14.10, 9/9 bootstrap tests, setup/doctor/platform и TUI startup/exit.
- PR #2 исправил SHA-256 checkout; CI Python 3.11–3.14 прошёл.

## 2026-12-31 — Типизированные модели ядра данных
- Реализованы TaskEnvelope, TaskNode, TaskGraph, OperationRecord, VerificationRecord, ProvenanceRecord и EventRecord.
- 40/40 тестов CI прошли на Python 3.11–3.14; setup, doctor, platform, TUI smoke test также прошли.
- PR #3: https://github.com/alexalxandrov/AI/pull/3.

## 2026-12-31 — In-process Event Bus
- Реализован bounded FIFO EventBus с enqueue-only publish, explicit dispatch, фильтрами, изоляцией callback failures, close/drain и bounded in-memory history.
- 54/54 теста CI прошли на Python 3.11–3.14; setup, doctor, platform и TUI smoke test прошли.
- PR #4: https://github.com/alexalxandrov/AI/pull/4.

## 2026-12-31 — SQLite persistence
- Добавлен origin/core/storage.py с SQLiteStore и schema migration v1.
- Реализованы миграционный ledger, внешние ключи, индексы, BEGIN IMMEDIATE и вложенные SAVEPOINT.
- Typed records сохраняются как canonical JSON плюс индексируемые SQL-поля.
- TaskGraph и все relations записываются атомарно; operations/verifications/provenance/events append-only; TaskEnvelope перезаписывается только с overwrite=True.
- Event records получают возрастающий database sequence; доступны фильтры по task_id/correlation_id/event_type.
- Добавлены integrity_check и foreign_key_check; протестированы rollback, reopen и параллельная запись событий.
- Добавлены 21 storage tests; полный набор — 75 тестов.
- GitHub Actions run 53029744640 завершился success на Python 3.11, 3.12, 3.13 и 3.14. На Python 3.14 log подтверждает 75/75 tests; все четыре matrix jobs также успешно выполнили setup, doctor, platform и TUI smoke test.
- Commit проверенного кода: 7f63547643f2ff628a6200403fc7470b265575cf6adfbe89a14627cd8e3bb72a.
- PR #5: https://github.com/alexalxandrov/AI/pull/5, branch agent/gpt6/sqlite-persistence. Основан на PR #4; слияния ещё не было.


## 2026-12-31 — Durable Event Bus (PR #6)
- Создана SQLite schema migration v2: durable consumer registry и delivery ledger.
- Добавлена атомарная публикация event log + fan-out deliveries; commit завершается до выдачи publish receipt.
- Добавлены event_id idempotency и conflict detection при повторном ID с другим содержимым.
- Добавлены stable consumer IDs, immutable filters, explicit historical replay, persisted acknowledgement и retry attempts.
- Добавлен DurableEventBus отдельным от in-memory EventBus API.
- Гарантия at-least-once: crash после callback side effect, но до acknowledgement, может привести к повтору; exactly-once не заявляется.
- Ограничение: один активный dispatcher process на БД; межпроцессные leases/claims не реализованы.
- Добавлен tests/test_durable_events.py. Итоговый test count и CI conclusion будут внесены после выполнения workflow; пока эти тесты не объявлены пройденными.

- CI PR #6: run 53031337965 завершился success на Python 3.11–3.14; все четыре matrix jobs прошли Unit tests, setup, doctor, platform detection и TUI smoke test. Логи не раскрывают сводный test count в доступном API; количество здесь не выдумывается.


## 2026-12-31 — Task Runtime v0 (PR #7)
- Зафиксированы решения пользователя DEC-012–DEC-015: retry FAILED как новая child task, sequential v0, cooperative cancellation, mathematical/symbolic benchmark scope.
- Добавлен origin/core/task_runtime.py с submit, status lifecycle, child retries, task graph persistence, cancellation-at-safe-checkpoint, ordered trace recovery.
- Добавлены read APIs SQLiteStore для task graphs, task provenance и event records с DB sequence.
- Submit, status transition и graph creation связывают storage, provenance и durable event в общей транзакции; ошибки события откатывают изменения.
- Добавлены 20 тестов в tests/test_task_runtime.py; полный suite содержит 109 тестов по source count.
- GitHub Actions run 53046692027 завершился success на Python 3.11, 3.12, 3.13 и 3.14; все 109 unit tests прошли, также прошли setup, doctor, platform detection и TUI smoke test.
- TUI, solver, parallel executor и Computer Control не подключались.

- Кодовый commit PR #7: 27e00b3e9174180a06d96215a46bf799a45e8ef85a46e745c8dcd4dda9492e67. PR: https://github.com/alexalxandrov/AI/pull/7.

- Усилена provenance lineage для дочерних задач: child input provenance ссылается на parent input provenance, а get_trace рекурсивно возвращает предков; существующий retry test проверяет связь.

- Финальная проверка lineage commit 6a846519054918c6cae5e563c64d28c2552aa6113a8287b2260c567b741e26c7: Actions run 53046959025 — success на Python 3.11–3.14; все 109 unit tests и все setup/doctor/platform/TUI smoke steps прошли.
