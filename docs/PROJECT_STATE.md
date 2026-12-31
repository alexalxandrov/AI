# Состояние проекта ORIGIN

Дата актуализации: 2026-12-31.
Канонический репозиторий: https://github.com/alexalxandrov/AI
Каноническая ветка: main.
Основа текущей ветки проверки: `a0a5eb32b1e945367935f523f048ec8b4cf6d05b55ff04b4b0b565ae61960ba9` (коммит с добавлением пользовательского `OUT.txt`). Актуальный HEAD всегда проверять через Git.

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

Результат проверки основной машины пользователя от 2026-12-31 (файл `OUT.txt`):
- ОС: Linux, Kali GNU/Linux Rolling; `ID=kali` определяется платформенной диагностикой.
- Desktop environment: XFCE.
- Тип графической сессии: X11.
- GUI: обнаружен.
- Python: 3.14.10.
- Диагностика приложения сообщает `Linux / Kali GNU/Linux Rolling; DE=XFCE; сессия=x11; GUI=да`.
- Read-only обнаружение завершилось без ошибок; системные пакеты и настройки ОС не изменялись.
- Сырые значения `XDG_SESSION_TYPE`, `XDG_CURRENT_DESKTOP`, `DESKTOP_SESSION`, `DISPLAY` и `WAYLAND_DISPLAY` в OUT.txt отдельно не выведены. Зафиксирован результат распознавания приложения; при необходимости сырые значения можно собрать отдельной read-only командой.

## Что есть в репозитории
- `main.py`: bootstrap CLI/TUI, setup, doctor, импорт/список/проверка Markdown Skills.
- `docs/`: конституция, требования, архитектура, master plan, reasoning/action protocols, security, provenance, autonomy, TUI, platform support, skills, roadmap, open decisions.
- `tests/test_main.py`: 9 bootstrap/skills/platform migration tests; все 9 фактически пройдены на пользовательской Kali-машине с Python 3.14.10.
- Конфигурация Computer Control: схема v3; Kali — основная Linux-дистрибуция; целевые платформы X11, Wayland и macOS; адаптеры planned; управление выключено.

## Фактический статус
| Компонент | Статус |
|---|---|
| Bootstrap и root launcher | Implemented; локально проверен |
| Базовый русский TUI | Implemented; startup/exit smoke test выполнен; не полноценный live reasoning stream |
| Markdown Skill import/registry | Implemented; pending_review only; тесты пройдены |
| Конституция и архитектурные документы | Documented |
| Read-only обнаружение Linux/DE/session | Implemented; проверено на Kali/XFCE/X11 |
| Миграция config v2 → v3 | Тест пройден; пользовательские параметры сохраняются |
| Reasoning Engine | Planned |
| Symbolic/Mathematical Engine | Planned |
| Event Bus и TaskGraph | Planned |
| SQLite storage | Planned |
| Полноценная потоковая трассировка TUI | Planned |
| Agent Factory | Planned |
| Self-Improvement | Planned |
| Linux X11 / Wayland adapters | Planned |
| macOS adapter | Planned |

## Проверка CI
Workflow run `53024960588` завершился failure во всех трёх матричных job на шаге checkout. Шаги установки Python и тестирования были skipped; это **не** результат проваленных unit-тестов. Лог содержал `fatal: mismatched algorithms: client sha1; server sha256`: workflow использовал `actions/checkout@v4`, не совместимый с SHA-256 object format этого репозитория.

Исправление проверено в PR #2, workflow run `53027566625`: **success** на Python 3.11, 3.12, 3.13 и 3.14. Во всех четырёх job успешно выполнены checkout, установка Python, unit tests, setup, doctor, platform и TUI smoke test. Workflow использует actions checkout/setup-python v7. Результат подтверждён для commit `249a1cc6d940a1f6ceca32a39e302cbd7ac6f82a165fe5f20906195e67bb327b`.

Локальная проверка в пользовательской среде и CI покрывают разные контексты. CI status относится к commit PR #2; после последующих изменений необходимо сверять новый commit и соответствующий run.

## Проверенные команды и результаты
На пользовательской машине выполнены:
- `python3 -m unittest discover -s tests -v` — 9 tests, OK.
- `python3 main.py setup` — каталоги и конфигурация созданы.
- `python3 main.py doctor` — все применимые проверки OK; reasoning engine и OS adapters отсутствуют ожидаемо; Computer Control выключен.
- `python3 main.py platform` — Kali GNU/Linux Rolling, XFCE, X11, GUI detected.
- `python3 main.py`, затем `exit` — TUI запускается и штатно завершается.

