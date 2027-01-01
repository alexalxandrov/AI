# ORIGIN — переносимый handoff

ORIGIN — независимая русскоязычная система рассуждения и фабрика специализированных агентов. Репозиторий — единственный источник истины; не полагайся на старые чаты.

## Порядок чтения

1. `AGENTS.md` — обязательные правила разработки.
2. `docs/PRIORITIES.md` — продуктовые приоритеты.
3. `docs/PROJECT_STATE.md` — фактическое состояние main.
4. `docs/DECISIONS.md` — решения пользователя и архитектурные ограничения.
5. `docs/NEXT_TASK.md` — следующая задача.
6. `docs/WORK_LOG.md` — журнал реальных изменений и проверок.
7. Профильные документы, включая `docs/AGENT_WORKFLOW_V0.md`.

## Продуктовые приоритеты

1. P0 — реальный потоковый reasoning/work stream на русском языке.
2. P0 — специализированные агенты, кооперация, handoff и независимая проверка.
3. P1 — Agent Factory и контролируемое улучшение агентов.
4. P1 — собственное проверяемое reasoning-ядро.
5. P2 — Computer Control как вспомогательный инструмент.

Поток отображает реальные операции, гипотезы/ветви только если они созданы явными объектами системы, статусы, ошибки, provenance и проверки. Не генерировать фиктивный прогресс и не выдавать скрытый chain-of-thought модели за внутренний процесс ORIGIN.

## Запреты

- Нет готовых LLM в runtime, чужих pretrained weights, distillation, imitation learning на ответах готовых моделей или скрытых model APIs.
- Нет Gradient Descent и обучения на корпусах.
- Не исполнять Markdown Skills, workflow JSON или agent specs как код.
- Не обходить permissions, не выдавать shell/root/uinput capabilities автоматически.
- Root `main.py` — единая точка запуска.
- Русский — основной язык пользовательского интерфейса и TUI.

## Текущий Git

- Main HEAD: `b8861a3f3c336ca8440f2d88f06b240d988e25176dd20f7a64008e26704e1cc9`.
- PR #23: продуктовые приоритеты — merged.
- PR #24: поток жизненного цикла агента — merged.
- PR #25: AgentCoordinator / multi-agent workflow v0 — merged.
- PR #25 CI `53152601341` и post-merge main CI `53152735363`: success Python 3.11–3.14.
- PR #21 desktop observation и PR #22 skill hardening остаются открытыми и не включены в main; проверяй их актуальность и CI отдельно.

## Текущее ядро агентов

- Agent Factory создаёт декларативных кандидатов; тестирование, явное одобрение и активация обязательны.
- AgentRuntime исполняет только активные версии через существующий ReasoningEngine.
- AgentCoordinator запускает до 16 шагов workflow DAG последовательно, фиксирует agent pins, передаёт output через явные `$workflow_ref`, журналирует события и provenance.
- Текущий output contract check не является независимой проверкой. Следующая задача — verifier role/contract и строгий verification gate.
- Workflow v0: `docs/AGENT_WORKFLOW_V0.md`.

## Git workflow

Работай в отдельной ветке `agent/<agent-id>/<task-slug>` от актуального main. Не делай прямые коммиты в main. Не сливай PR до полного CI на Python 3.11–3.14 и post-merge проверки. Сверяй diff, не перезаписывай изменения других веток. В конце обновляй PROJECT_STATE, NEXT_TASK, WORK_LOG и при необходимости DECISIONS.

## Текущее состояние Computer Observation

Пользовательская проверка на Kali XFCE/X11 подтвердила нативное подключение и получение 17 оконных записей, но выявила дефекты EWMH/focus/visibility/window metadata. Исправить их после P0 agent verification/routing. Все действия мышью/клавиатурой и мутации окон пока disabled_by_policy.

## Готовая инструкция следующему агенту

«Продолжай ORIGIN строго по актуальному main. Сначала изучи AGENTS.md, PRIORITIES.md, PROJECT_STATE.md, DECISIONS.md, NEXT_TASK.md и WORK_LOG.md. Реализуй следующую P0 задачу: независимая проверка результатов специализированными агентами. Используй существующие AgentFactory, AgentRuntime, AgentCoordinator, TaskRuntime, SQLite и DurableEventBus. Не создавай параллельные подсистемы и не заявляй независимую проверку без отдельного verifier identity и evidence. Добавь тесты, запусти полный CI, обнови документы и не сливай при красном CI».
