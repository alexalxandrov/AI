# Состояние проекта ORIGIN

Дата актуализации: 2026-12-31.
Канонический репозиторий: https://github.com/alexalxandrov/AI
Каноническая ветка: main.
Базовый коммит перед текущим пакетом изменений: 669c7ad47dd2a8dae2f2c52d286aeec00051935ac991fbf2eb08d90db9890052. Для актуального SHA всегда используй Git.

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

## Платформы
Охват Computer Control: Kali Linux / X11, Kali Linux / Wayland и macOS. Windows не входит в первую линейку. Kali Linux — основная Linux-среда разработки и первичной проверки. Конкретные desktop environment, compositor и session type в репозитории пока не подтверждены — требуется read-only диагностика на машине пользователя.

## Что есть в репозитории
- main.py: bootstrap CLI/TUI, setup, doctor, импорт/список/проверка Markdown Skills.
- docs/: конституция, требования, архитектура, master plan, reasoning/action protocols, security, provenance, autonomy, TUI, platform support, skills, roadmap, open decisions.
- tests/test_main.py: bootstrap/skills/platform migration tests. После текущих изменений тестовый набор содержит 9 тестов; их фактический запуск на текущем commit ещё должен быть записан в WORK_LOG.
- Конфигурация Computer Control: схема v3; Kali — основная Linux-дистрибуция; целевые платформы X11, Wayland и macOS; адаптеры planned; управление выключено.

## Фактический статус
| Компонент | Статус |
|---|---|
| Bootstrap и root launcher | Implemented |
| Базовый русский TUI | Implemented; не полноценный live reasoning stream |
| Markdown Skill import/registry | Implemented; pending_review only |
| Конституция и архитектурные документы | Documented |
| Read-only обнаружение Linux/DE/session | Реализовано в коде; tests pending |
| Reasoning Engine | Planned |
| Symbolic/Mathematical Engine | Planned |
| Event Bus и TaskGraph | Planned |
| SQLite storage | Planned |
| Полноценная потоковая трассировка TUI | Planned |
| Agent Factory | Planned |
| Self-Improvement | Planned |
| Linux X11 / Wayland adapters | Planned |
| macOS adapter | Planned |

Не переносить статус tests-passed на новые коммиты. После каждого изменения выполнять проверки и записывать точный результат.
