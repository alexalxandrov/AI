# Состояние проекта ORIGIN

Дата актуализации: 2027-01-01  
Репозиторий: https://github.com/alexalxandrov/AI  
Каноническая ветка: `main`  
Проверенный HEAD: `b8861a3f3c336ca8440f2d88f06b240d988e25176dd20f7a64008e26704e1cc9`

## Последние интеграции

- PR #23 — `docs/PRIORITIES.md`: пользовательские приоритеты закреплены в репозитории. Merge commit `6a61b846832a1af3e1ed5d0aa84606e76425865a816f7985a165823ec4f1e952`. PR CI `53150613094`: success.
- PR #24 — поток жизненного цикла агентов. Merge commit `5728af5941062b0946b22b1c39c2f9c8be922a185ae4660cc105a1e699c93bcb`. PR CI `53151088253`: Python 3.11–3.14 success; post-merge main CI `53151177011`: success.
- PR #25 — `AgentCoordinator`, multi-agent workflow DAG. Merge commit `b8861a3f3c336ca8440f2d88f06b240d988e25176dd20f7a64008e26704e1cc9`. PR CI `53152601341`: Python 3.11–3.14 success; push CI `53152594502`: success; post-merge main CI `53152735363`: success.

## Продуктовые приоритеты

Канонический документ: [PRIORITIES.md](PRIORITIES.md).

1. P0 — потоковое мышление и фактический рабочий поток на русском языке.
2. P0 — специализированные агенты, кооперация, передача результатов и независимая проверка.
3. P1 — Agent Factory, контролируемое создание и улучшение агентов.
4. P1 — собственное проверяемое reasoning-ядро.
5. P2 — Computer Control как вспомогательное направление.

## Реализовано в main

### Reasoning и TUI
- Типизированные задачи и DAG, TaskRuntime, SQLite persistence и DurableEventBus.
- Математические и логические базовые механизмы: точная арифметика, уравнения, пропозициональная логика, Horn deduction и graph path search.
- Русский TUI отображает только реальные сохранённые события и статусы.
- AgentRuntime публикует события начала, внутренних операций и терминального результата в единый live callback.
- Поток не имитирует скрытый chain-of-thought.

### Агенты
- Agent Factory и Agent Runtime: декларативные спецификации, immutable candidates, validation/regression tests, explicit approval/activation и rollback.
- AgentCoordinator: workflow до 16 шагов, DAG-зависимости, детерминированная топологическая сортировка, последовательное исполнение, явные `$workflow_ref` handoffs.
- Активные версии, candidate IDs и spec SHA-256 фиксируются в workflow start event. Изменение версии блокирует дальнейшее выполнение.
- События назначения/завершения/ошибок и handoff сохраняются в общем SQLite/DurableEventBus.
- Provenance успешных шагов ссылается на provenance исходного agent execution.
- Повтор завершённого workflow идемпотентен; незавершённый workflow восстанавливает уже сохранённые шаги.
- CLI: `python main.py agents coordinate workflow.json`.
- Текущий output-contract check не считается независимой проверкой: `verification_independent=false`. Отдельный verifier gate — следующая задача.

Формат workflow: [AGENT_WORKFLOW_V0.md](AGENT_WORKFLOW_V0.md).

### Skills
- Markdown Skills — недоверенные декларативные документы; authored content не исполняется.
- Есть bounded parsing, policy analysis, candidate/approval/activation lifecycle, durable event/provenance audit.
- PR #22 (Skill audit hardening) остаётся открытым и не включён в main.

### Computer Observation
- В main есть read-only desktop detection/adapters и CLI.
- Пользовательская проверка на Kali XFCE/X11 подтвердила соединение с X11 и получение 17 записей окон, но обнаружила дефекты семантики: технические/служебные окна, неверная видимость части окон и несогласованность active/focused.
- Исправление EWMH client list, focus reconciliation, геометрии и метаданных отложено до выполнения P0 агентной архитектуры.
- Click/keyboard/text input/window mutation и pixel capture остаются disabled_by_policy.
- PR #21 содержит дальнейшие desktop observation изменения, но не включён в main; он основан на устаревшем состоянии и требует отдельной сверки/CI перед любым слиянием.

## Жёсткие ограничения

- Запрещены готовые LLM в runtime, чужие pretrained weights, distillation, imitation learning на ответах готовых моделей и скрытые model APIs.
- Запрещены Gradient Descent и обучение на корпусах.
- Разрешены собственные архитектуры, символические/математические/алгоритмические/поисковые методы и эволюционная оптимизация объяснимых параметров.
- Русский — основной пользовательский язык.
- Root `main.py` остаётся единой точкой запуска.
- Markdown, workflow JSON и agent specs — декларативные данные, не исполняемый код.
- Нет несанкционированного shell/root/uinput, автоматического запроса разрешений или обхода системных consent boundaries.
- Значимые результаты, версии, параметры и решения должны иметь provenance.

## Открытые PR

- PR #21 — desktop observation. Не сливать до актуализации относительно main, проверки diff и полного CI; направление P2.
- PR #22 — Skill audit hardening. Не сливать до актуализации относительно main, проверки diff и полного CI; направление P1.
- PR #21/#22 не являются частью текущего main.

## Следующая задача

Независимая проверка результатов агентами: verifier role/contract и verification gate для AgentCoordinator. Подробный scope — [NEXT_TASK.md](NEXT_TASK.md).
