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
- Реализованы семь frozen dataclasses; контракты и инварианты описаны в CORE_DATA_MODELS.md.
- Добавлены 31 тест модели; вместе с 9 bootstrap-тестами полный набор — 40 тестов.
- CI run 53028585938 завершился success на Python 3.11–3.14. Все 40 тестов пройдены; setup, doctor, platform и TUI smoke test также успешны.
- PR #3: https://github.com/alexalxandrov/AI/pull/3, branch agent/gpt6/typed-core-models. Он основан на PR #2.

## 2026-12-31 — In-process Event Bus
- Добавлен origin/core/events.py; публичные экспорты EventBus добавлены в origin/core/__init__.py.
- publish() выполняет только enqueue, не запускает callbacks; обработка вызывается явно через dispatch_pending().
- Реализованы FIFO queue с ограничением размера, bounded in-memory history, фильтры event_type/component/task_id/correlation_id, регистрация и удаление подписчиков, отчёт о сбоях callbacks и close/drain.
- Переполнение очереди и конкурентный drainer обозначаются явными исключениями; события не теряются молча.
- Добавлено 14 тестов Event Bus; полный набор стал 54 теста.
- CI run 53029060686 завершился success на Python 3.11, 3.12, 3.13 и 3.14. Все 54 теста пройдены; setup, doctor, platform и TUI smoke test также успешны.
- На Python 3.14 CI использовал Python 3.14.11; это runner version, пользовательская Kali-машина проверена с Python 3.14.10.
- PR #4: https://github.com/alexalxandrov/AI/pull/4, branch agent/gpt6/in-process-event-bus. Основан на PR #3; интегрировать после PR #3.
