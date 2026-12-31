# Состояние проекта ORIGIN

Дата актуализации: 2026-12-31.
Канонический репозиторий: https://github.com/alexalxandrov/AI
Каноническая ветка: main.
Текущая разработка ведётся последовательными ветками/PR поверх предыдущих. Незлитые ветки не считать частью main.

## Назначение
Локальная платформа независимого reasoning и создания специализированных агентов без готовых LLM и заимствованных весов.

## Утверждённые ограничения
- Готовые LLM, чужие веса, дистилляция и скрытые вызовы моделей запрещены.
- Gradient Descent и обучение на корпусах запрещены.
- Разрешены символические, математические, алгоритмические, поисковые методы, собственные нейросетевые архитектуры и эволюционная оптимизация объяснимых параметров.
- Русский — основной язык; TUI белым по чёрному.
- Корневой main.py — постоянная единая точка запуска.
- Markdown Skills импортируются как недоверенные документы; напрямую не исполняются.
- Computer Control выключен по умолчанию; требуются Policy Gate, явные permissions, postcondition checks и STOP.

## Платформы и фактически проверенная среда
Охват Computer Control: Kali Linux / X11, Kali Linux / Wayland и macOS. Windows не входит в первую линейку.
На пользовательской машине подтверждены Kali GNU/Linux Rolling, XFCE, X11 и Python 3.14.10; read-only detection не меняло ОС.

## Реализовано в текущей последовательности веток
- main.py: bootstrap CLI/TUI, setup, doctor, импорт/список/проверка Markdown Skills.
- origin/core/models.py: семь frozen data classes в шести контрактах.
- origin/core/events.py: bounded FIFO in-process EventBus; enqueue-only publish и explicit dispatch.
- origin/core/storage.py: SQLiteStore, schema version 1, migration ledger, transactional writes, graph and provenance foreign keys, append-only records and sequence-ordered event journal.
- Публичные API экспортируются из origin.core.
- Стандартная библиотека Python; сторонних зависимостей для core не добавлено.
- Computer Control остаётся выключенным по умолчанию.

## Статус компонентов
| Компонент | Статус |
|---|---|
| Bootstrap и root launcher | Implemented; локально проверен |
| Базовый русский TUI | Implemented; smoke test пройден |
| Markdown Skill import/registry | Implemented; pending_review only; тесты пройдены |
| Read-only обнаружение Kali/XFCE/X11 | Implemented; проверено в среде пользователя |
| Typed core models | Implemented; 40 тестов пройдены в CI |
| In-process Event Bus | Implemented; 54 теста пройдены в CI |
| SQLite persistence | Implemented in code; storage tests/CI pending |
| Reasoning Engine / Symbolic and Mathematical baseline | Planned |
| Потоковая трассировка TUI | Planned |
| Agent Factory / Self-Improvement | Planned |
| Linux X11 / Wayland adapters, macOS adapter | Planned |

## Проверенные CI результаты
- PR #2: run 53027566625 — success на Python 3.11–3.14.
- Typed models: run 53028585938 — success на Python 3.11–3.14; 40 тестов.
- Event Bus: run 53029060686 — success на Python 3.11–3.14; 54 теста.
- SQLite storage PR #5: проверки ожидают завершения; до результата не объявлять storage verified.
