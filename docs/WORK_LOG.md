# Журнал работ ORIGIN

Журнал дополняется; старые записи не переписываются.

## 2026-12-31 — Bootstrap и документация v1
- Создан root main.py с setup, doctor, базовым русским TUI и импортом Markdown Skills.
- Добавлены конституция, архитектура, требования, security, provenance, reasoning/TUI, action protocol и roadmap.
- Создан и слит PR #1.
- Базовый bootstrap ранее был описан как проверенный тремя тестами; это относится только к предыдущему состоянию.

## 2026-12-31 — Целевые платформы Computer Control
- В main записаны Linux X11, Linux Wayland и macOS.
- Добавлена спецификация DesktopAdapter и Platform Support.
- Конфигурация обновлена до schema v2; Computer Control остаётся выключенным.

## 2026-12-31 — Kali Linux и межагентная передача
- Подтверждена основная Linux-машина Kali Linux.
- Read-only runtime detection определила Kali GNU/Linux Rolling / XFCE / X11.
- Пользовательская проверка: Python 3.14.10, 9/9 bootstrap tests, setup/doctor/platform и TUI startup/exit.
- PR #2 обновил CI на SHA-256-совместимые GitHub Actions; Python 3.11–3.14 проверены.

## 2026-12-31 — Типизированные модели ядра данных
- Реализованы TaskEnvelope, TaskNode, TaskGraph, OperationRecord, VerificationRecord, ProvenanceRecord и EventRecord.
- 40/40 тестов CI прошли на Python 3.11–3.14; setup, doctor, platform, TUI smoke test также прошли.
- PR #3: https://github.com/alexalxandrov/AI/pull/3.

## 2026-12-31 — In-process Event Bus
- Реализован bounded FIFO EventBus с enqueue-only publish, explicit dispatch, фильтрами, изоляцией callback failures, close/drain и ограниченной in-memory history.
- 54/54 теста CI прошли на Python 3.11–3.14; setup, doctor, platform и TUI smoke test прошли.
- PR #4: https://github.com/alexalxandrov/AI/pull/4.

## 2026-12-31 — SQLite persistence (пакет в PR #5)
- Добавлен origin/core/storage.py с SQLiteStore и schema migration v1.
- Реализованы транзакции BEGIN IMMEDIATE, вложенные SAVEPOINT, миграционный ledger, FK и индексы.
- Typed records хранятся как canonical JSON плюс нормализованные индексные поля.
- Добавлены round-trip, atomic graph writes, append-only operations/verifications/provenance/events, explicit overwrite for TaskEnvelope, sequence ordering for events, integrity checks.
- Добавлены тесты тестовой БД, rollback, nested transactions, reopen, concurrent event appends, FK and schema-version compatibility.
- SQLite не подключён автоматически к EventBus и TUI.
- Код/тесты/документы отправляются отдельным PR поверх PR #4; CI результата пока нет.
