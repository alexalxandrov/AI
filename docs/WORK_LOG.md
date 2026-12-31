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

## 2026-12-31 — Типизированные модели ядра данных (пакет в отдельном PR)
- Добавлены origin/core/models.py и экспорт моделей из origin.core.
- Реализованы TaskEnvelope, TaskNode, TaskGraph, OperationRecord, VerificationRecord, ProvenanceRecord и EventRecord.
- Модели используют только стандартную библиотеку Python; JSON поля ограничены безопасными JSON-типами и рекурсивно заморожены.
- Реализованы детерминированные JSON методы, UUID4 ID при создании, UTC нормализация timestamp, SHA-256 checks, enum/status validation, временные инварианты OperationRecord, проверка ссылок и циклов TaskGraph.
- Добавлены отдельные позитивные/негативные тесты в tests/test_models.py.
- Обновлены ARCHITECTURE.md, PROJECT_STATE.md, NEXT_TASK.md; полный контракт вынесен в CORE_DATA_MODELS.md.
- CI и локальный прогон моделей для этого commit на момент записи ещё не завершены; не считать модели verified до получения результатов.
