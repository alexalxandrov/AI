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
- Добавлены тесты целевых платформ и миграции. Полный повторный запуск после этого изменения не подтверждён.

## 2026-12-31 — Kali Linux и межагентная передача
- Пользователь сообщил: основная Linux-машина — Kali Linux.
- Сохранён охват Kali X11, Kali Wayland и macOS.
- Добавляется read-only определение дистрибутива, DE и session type; добавляется CLI-команда platform.
- Добавляются переносимые handoff-файлы для ChatGPT, Claude и иных агентов.
- Конфигурация обновляется до schema v3 с сохранением пользовательских параметров.

## 2026-12-31 — Приём результатов проверки основной Kali-машины
Источник: пользовательский файл OUT.txt, сохранённый в репозитории коммитом a0a5eb32b1e945367935f523f048ec8b4cf6d05b55ff04b4b0b565ae61960ba9.
- Python 3.14.10; 9/9 unit tests passed.
- setup, doctor, platform и TUI startup/exit выполнены.
- Среда распознана как Kali GNU/Linux Rolling / XFCE / X11.
- GitHub Actions первоначально не смог выполнить checkout из-за SHA-1 client / SHA-256 server. Исправление внесено в PR #2.
- PR #2 CI run 53027566625 прошёл Python 3.11–3.14 полностью.

## 2026-12-31 — Типизированные модели ядра данных
- Добавлены origin/core/models.py и публичные экспорты из origin.core.
- Реализованы семь frozen dataclasses: TaskEnvelope, TaskNode, TaskGraph, OperationRecord, VerificationRecord, ProvenanceRecord, EventRecord.
- Модели используют только стандартную библиотеку Python; JSON-поля проверяются и рекурсивно замораживаются.
- Реализованы JSON round-trip, канонически стабильная сериализация, UUID4 ID при создании, UTC-нормализация timestamp, SHA-256 checks, enum/status validation, временные инварианты OperationRecord, проверка ссылок и циклов TaskGraph.
- Добавлены 31 тест модели (положительные/отрицательные кейсы); вместе с 9 bootstrap-тестами полный набор составляет 40 тестов.
- Обновлены ARCHITECTURE.md, PROJECT_STATE.md, NEXT_TASK.md; контракт описан в CORE_DATA_MODELS.md.
- CI run 53028585938 завершился success на Python 3.11, 3.12, 3.13 и 3.14. Все 40 тестов пройдены; setup, doctor, platform и TUI smoke test также успешны.
- Кодовый commit: 1dbc56ea6859646a5cb1601d22f9318f8e0f212ff98978b6ee3f5b9b2aa8a6d1; workflow включения agent-веток: 8da2c4fb35407519fb28d4fe9f74db2a089116bcf766e031790082e5ac343924.
- PR #3: https://github.com/alexalxandrov/AI/pull/3, branch agent/gpt6/typed-core-models. Основан на PR #2, поэтому порядок интеграции: сначала PR #2 в main, затем обновить base PR #3 на main и провести его финальную проверку.
