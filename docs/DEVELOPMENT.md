# Разработка и локальный запуск

Требуются Python 3.11+, Git и ANSI-совместимый терминал для полного оформления TUI. Bootstrap не требует дополнительных Python-пакетов.

Команды:

- python main.py setup
- python main.py doctor
- python main.py
- python main.py skills validate ./skill.md
- python main.py skills import ./skill.md
- python main.py skills list
- python -m unittest discover -s tests -v

main.py остаётся корневым launcher/orchestrator. Подсистемы располагаются в origin/ и не зависят от UI. TUI получает структурированные события. Каждая новая зависимость обосновывается и проверяется на отсутствие запрещённого LLM runtime. Никаких автоматических sudo, системных установок и контейнеров на bootstrap-этапе.

Перед PR запускать тесты, setup и doctor. В PR указывать изменённые полномочия, зависимости, тесты, ограничения и способ отката.
