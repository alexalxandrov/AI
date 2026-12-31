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
- После сохранения текущего пакета тесты должны быть запущены; до фактического запуска результат неизвестен.

## 2026-12-31 — Приём результатов проверки основной Kali-машины
Источник: пользовательский файл `OUT.txt`, сохранённый в репозитории коммитом `a0a5eb32b1e945367935f523f048ec8b4cf6d05b55ff04b4b0b565ae61960ba9`.
- Подтверждён локальный clone репозитория и чистое состояние ветки `main` на SHA `fa40bba` в момент запуска.
- Python 3.14.10.
- `python3 -m unittest discover -s tests -v`: 9/9 tests passed, включая обнаружение Kali/X11, приоритет Wayland над XWayland, TTY, macOS, миграцию v2→v3 и импорт Skills.
- `python3 main.py setup`: каталоги и базовая конфигурация созданы; системные пакеты/настройки ОС не изменялись.
- `doctor`: конфигурация, registry, целевые платформы, Python и текущая среда диагностированы; reasoning engine отсутствует ожидаемо; Computer Control disabled.
- `platform`: Linux / Kali GNU/Linux Rolling; DE=XFCE; session=x11; GUI=yes.
- TUI startup и штатный `exit` проверены.
- По выводу приложения подтверждена реальная среда Kali/XFCE/X11. Сырые значения XDG/DISPLAY/WAYLAND_DISPLAY не присутствуют в OUT.txt и отдельно не фиксировались.
- GitHub Actions run `53024960588`: все три job остановились на checkout до установки Python/тестов с ошибкой `mismatched algorithms: client sha1; server sha256`. Это ошибка совместимости checkout action с SHA-256 Git repository, а не провал тестов.
- В PR #2 workflow обновлён до `actions/checkout@v7` и `actions/setup-python@v7`, в матрицу добавлен Python 3.14.
- GitHub Actions run `53027566625` для commit `249a1cc6d940a1f6ceca32a39e302cbd7ac6f82a165fe5f20906195e67bb327b` завершился **success** на всех четырёх версиях Python (3.11–3.14). Во всех job прошли checkout, setup-python, 9 unit tests, setup, doctor, platform и TUI smoke test.
- PR #2: https://github.com/alexalxandrov/AI/pull/2. PR открыт; слияние в main не выполнялось.

