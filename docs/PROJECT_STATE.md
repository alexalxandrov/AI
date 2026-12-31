# Состояние проекта ORIGIN

Дата актуализации: 2026-12-31.
Канонический репозиторий: https://github.com/alexalxandrov/AI
Каноническая ветка: main.
Текущий инженерный пакет разрабатывается поверх PR #2; PR #3 содержит core models. Незлитые ветки не считать частью main.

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

Результат проверки основной машины пользователя от 2026-12-31 (файл OUT.txt):
- ОС: Kali GNU/Linux Rolling; приложение определило DE=XFCE, session=x11, GUI=yes.
- Python: 3.14.10.
- Read-only обнаружение завершилось без ошибок; системные пакеты и настройки ОС не изменялись.
- Сырые значения XDG/DISPLAY/WAYLAND_DISPLAY в OUT.txt отдельно не выведены.

## Что реализовано
- main.py: bootstrap CLI/TUI, setup, doctor, импорт/список/проверка Markdown Skills.
- Bootstrap-тесты: 9/9 пройдены на пользовательской Kali/XFCE/X11 с Python 3.14.10.
- origin/core/models.py: семь типизированных frozen dataclasses, сгруппированных в шесть контрактов (TaskEnvelope, TaskNode/TaskGraph, OperationRecord, VerificationRecord, ProvenanceRecord, EventRecord).
- Модели имеют JSON round-trip, UTC timestamp, стабильные ID, JSON-safe immutable payloads, валидацию статусов, SHA-256, жизненного цикла операций и DAG-графа.
- Компьютерное управление: schema v3, цели Linux X11 / Linux Wayland / macOS, выключено по умолчанию.
- Документация: конституция, архитектура, требования, security, provenance, reasoning protocol, platform support, skills и handoff.

## Статус компонентов
| Компонент | Статус |
|---|---|
| Bootstrap и root launcher | Implemented; локально проверен |
| Базовый русский TUI | Implemented; smoke test пройден |
| Markdown Skill import/registry | Implemented; pending_review only; тесты пройдены |
| Read-only обнаружение Linux/DE/session | Implemented; Kali/XFCE/X11 |
| Типизированные core data models | Implemented; 40 тестов пройдены в CI |
| Reasoning Engine | Planned |
| Symbolic/Mathematical Engine | Planned |
| Event Bus | Planned |
| SQLite storage и миграции | Planned |
| Полноценная потоковая трассировка TUI | Planned |
| Agent Factory / Self-Improvement | Planned |
| Linux X11 / Wayland adapters, macOS adapter | Planned |

## CI
- PR #2: run 53027566625 — success на Python 3.11, 3.12, 3.13 и 3.14.
- Core models: run 53028585938 для commit 8da2c4fb35407519fb28d4fe9f74db2a089116bcf766e031790082e5ac343924 — success на Python 3.11, 3.12, 3.13 и 3.14.
- На Python 3.14 лог подтвердил 40/40 тестов; во всех четырёх матричных job также успешно завершились tests, setup, doctor, platform и TUI smoke test.
- PR #3: https://github.com/alexalxandrov/AI/pull/3. Ветка stacked поверх PR #2; слияние в main ещё не выполнялось.

