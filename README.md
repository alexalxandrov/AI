# ORIGIN

**ORIGIN — Autonomous Reasoning & Intelligence Generation** — локальная платформа для создания проверяемых систем рассуждения и специализированных агентов без готовых LLM и заимствованных модельных весов.

Проект начинается с формального reasoning-ядра, математики, логики и проверки. Самостоятельное управление ПК, Agent Factory, собственная нейросеть и самоулучшение вводятся постепенно и только после тестирования.

## Быстрый запуск

Требуется Python 3.11+. Bootstrap использует только стандартную библиотеку.

    python main.py setup
    python main.py doctor
    python main.py platform
    python main.py

Корневой main.py — единая точка входа и оркестратор. Он связывает подсистемы из origin/, а не заменяет их монолитной реализацией.

## Mathematical/Symbolic Baseline

Текущий первый срез содержит точную рациональную арифметику, ограниченный парсер арифметических выражений и versioned benchmark:

    python -m origin.math.benchmark --manifest benchmarks/math-v0/manifest.json

Линейные уравнения одной переменной с независимой проверкой:

    python -m origin.math.equation_benchmark --manifest benchmarks/equations-v0/manifest.json

Пропозициональная логика с полным перебором таблицы истинности и независимой проверкой:

    python -m origin.math.logic_benchmark --manifest benchmarks/propositional-logic-v0/manifest.json

Дедукция по явным положительным Horn-правилам с трассировкой каждого вывода и независимой проверкой замыкания:

    python -m origin.math.deduction_benchmark --manifest benchmarks/deduction-v0/manifest.json

Поиск кратчайшего пути в типизированном графе (BFS/Dijkstra) с независимой проверкой оптимальности:

    python -m origin.math.graph_benchmark --manifest benchmarks/graph-path-v0/manifest.json

Интегрированный reasoning v0: реестр из шести механизмов, последовательный DAG executor, независимые verification gates, SQLite provenance и потоковые русские события:

    python -m origin.core.reasoning_benchmark --manifest benchmarks/reasoning-integration-v0/manifest.json
    python main.py capabilities
    python main.py reason examples/reasoning-request.json
    python main.py trace <task_id>

В TUI: команда «возможности» показывает реестр, «выполнить examples/reasoning-request.json» запускает типизированный план, а «trace» показывает журнал событий.

Форматы, грамматики, ограничения и статусы реализации описаны в docs/MATH_SYMBOLIC_BASELINE.md, docs/SIMPLE_EQUATIONS_V0.md и docs/PROPOSITIONAL_LOGIC_V0.md. Дедукция и графовый поиск добавляются отдельными проверяемыми этапами.

## Agent Factory v0

Agent Factory builds immutable declarative agent candidates from existing verified capabilities. It does not generate or execute candidate code. Candidate lifecycle: draft → validation → tests → tested → explicit approval → active; rejected/blocked states and rollback are durable. Every lifecycle event has provenance.

    python main.py agents create examples/agent-spec.json
    python main.py agents validate <candidate_id>
    python main.py agents approve <candidate_id> --approved-by "<reviewer>" --note "Проверено"
    python main.py agents activate <candidate_id> --activated-by "<operator>"
    python main.py agents list
    python main.py agents prepare arithmetic-helper inputs.json operations.json
    python main.py reason request.json
    python main.py agents execute arithmetic-helper examples/agent-inputs.json examples/agent-operations.json examples/agent-output-bindings.json
    python main.py agents check-output arithmetic-helper output.json
    python main.py agents rollback arithmetic-helper --target-version 0.1.0 --rolled-back-by "<operator>"

The six fixed regression suites cover exact math, equations, propositional logic, Horn deduction, graph search and integrated reasoning. Agent input/output contracts and operation budgets are enforced when preparing a typed request. Skill references require an active registry entry with matching version and SHA-256. Declared capability scopes are audit metadata only; they do not grant OS permissions. Memory policy is declarative only. See docs/AGENT_FACTORY_V0.md.

## Agent Runtime v0

Agent Runtime invokes an active declarative agent through the existing ReasoningEngine. The caller provides JSON inputs, a typed operation plan and explicit output bindings; the runtime checks the input/output contracts and budgets, persists the final verification/provenance/event and returns an idempotent execution record.

The output binding format uses `{"$ref":"node_id","path":["field"]}`. It only extracts fields from verified operation outputs; it does not evaluate expressions or run code. Failed reasoning produces a NOT_RUN output verification; output-contract failure produces a FAILED verification.

See `docs/AGENT_RUNTIME_V0.md` and the example inputs/operations/bindings above. The runtime does not spawn agents or use subprocesses, LLMs, external models or Computer Control.

## Agent Coordinator & Planner v0

AgentCoordinator executes bounded multi-agent DAG workflows with version-pinned agents, explicit handoffs, durable events and provenance. Required executor results can be gated by a separate verifier with disjoint capabilities; failed or inconclusive verification blocks downstream steps.

Agent Planner v0 supports the typed recipe `math.evaluate`. It selects compatible active agents, builds a deterministic workflow proposal, explains the selection, and requires explicit approval tied to the immutable plan SHA-256 before execution.

Example:

    python main.py agents create examples/agents/math-specialist.json
    python main.py agents create examples/agents/math-verifier.json
    python main.py agents validate <candidate_id>
    python main.py agents approve <candidate_id> --approved-by local_user --note "Проверено"
    python main.py agents activate <candidate_id> --activated-by local_user
    python main.py agents plan examples/tasks/math-evaluate.json
    python main.py agents approve-plan <proposal_id> --approved-by local_user --note "Разрешаю"
    python main.py agents execute-plan <proposal_id>

A proposal can be rejected with `agents reject-plan` or cancelled before execution with `agents cancel-plan`. Planner v0 does not interrupt running workflows; an independent STOP mechanism is separate work. Missing agents are reported; Planner never creates or activates them automatically.

See `docs/AGENT_WORKFLOW_V0.md` and `docs/AGENT_PLANNER_V0.md`.

## Интерфейс

Первый интерфейс — русский TUI: белый текст на чёрном фоне. Планируемые режимы: Stream, Graph, Task, Verify, Provenance, Desktop, Skills и Agents.

TUI показывает реальные операции, ветви поиска, статусы проверки и происхождение результатов. Он не имитирует скрытые рассуждения.

## Computer Control

Целевой охват первой линейки: Kali Linux X11, Kali Linux Wayland и macOS. Для каждой среды предусмотрен отдельный нативный адаптер. На Wayland применяются штатные portal-механизмы, на macOS — системные Accessibility/ScreenCapture permissions. Управление выключено по умолчанию и начнётся с read-only диагностики.

## Межагентная передача

Проект может передаваться между ChatGPT, Claude и другими агентами. Начало каждой сессии: прочитать AGENTS.md и HANDOFF.md, затем docs/PROJECT_STATE.md, docs/DECISIONS.md, docs/NEXT_TASK.md и docs/WORK_LOG.md. Репозиторий, а не история чата, является источником истины.

По умолчанию каждый агент работает в отдельной ветке от актуального main и передаёт результат через PR. CLAUDE.md — указатель для Claude-compatible tools; универсальные правила находятся в AGENTS.md и HANDOFF.md.

## Kali Linux

Kali Linux — основная Linux-среда разработки и первичной проверки. ORIGIN определяет реальную DE и тип сессии автоматически; нельзя предполагать Xfce/X11 по одному названию дистрибутива.

## Markdown Skills — safe integration v0

    python main.py skills validate ./my_skill.md
    python main.py skills import ./my_skill.md
    python main.py skills analyze my-skill --version 1.0.0
    python main.py skills propose my-skill --version 1.0.0
    python main.py skills build-candidate my-skill --version 1.0.0
    python main.py skills test my-skill --version 1.0.0
    python main.py skills approve my-skill --version 1.0.0 --approved-by "<reviewer>" --note "Проверено"
    python main.py skills activate my-skill --version 1.0.0 --activated-by "<operator>"

Lifecycle: pending_review → parsed → integration_proposed → candidate_built → tested → approved → active. Unsupported capabilities/required sections make a Skill incompatible; policy conflicts block the candidate. Active versions are immutable and pinned by exact ID/version/SHA-256. External links are listed, never fetched. Markdown, code fences, examples and tests are never executed. See docs/SAFE_SKILL_INTEGRATION_V0.md.

## Принципы

- Готовые LLM, чужие веса, дистилляция, скрытые вызовы моделей и обучение на корпусах запрещены.
- Gradient Descent запрещён.
- Разрешены собственные нейросетевые эксперименты, символические методы, поиск и эволюционная оптимизация объяснимых параметров.
- Значимые вычисления, числа, параметры и решения должны иметь проверяемую трассу происхождения.
- Управление ПК выключено по умолчанию; каждое действие требует плана, проверки контекста и postcondition.
- Самоизменение ядра безопасности запрещено; кандидаты проходят тесты и rollback-контур.

## Документация

- MASTER_PLAN.md — мастер-план.
- CONSTITUTION.md — конституция.
- REQUIREMENTS.md — технические требования.
- ARCHITECTURE.md — архитектура.
- MATH_SYMBOLIC_BASELINE.md, SIMPLE_EQUATIONS_V0.md, PROPOSITIONAL_LOGIC_V0.md EXPLICIT_RULE_DEDUCTION_V0.md и GRAPH_PATH_SEARCH_V0.md и REASONING_INTEGRATION_V0.md — математика, уравнения, логика, дедукция, графовый поиск и интегрированный reasoning.
- REASONING_PROTOCOL.md — протокол рассуждения.
- TUI_SPEC.md — спецификация TUI.
- REASONING_STREAM_TUI_V0.md — фактический контракт renderer для durable reasoning events и DAG.
- ACTION_PROTOCOL.md и PLATFORM_SUPPORT.md — управление действиями и платформы.
- SKILL_LIFECYCLE.md — жизненный цикл Skills.
- AUTONOMY_MODEL.md — автономность и самоулучшение.
- AGENT_FACTORY_V0.md и AGENT_RUNTIME_V0.md — создание, проверка, активация и исполнение декларативных агентов.
- AGENT_PLANNER_V0.md — typed planning, immutable agent pins и явное approval.
- INDEPENDENT_STOP_V0.md — независимый STOP control plane, durable cancellation и безопасные границы.
- SAFE_SKILL_INTEGRATION_V0.md — анализ и безопасная интеграция Markdown Skills.
- PROJECT_STATE.md, DECISIONS.md, WORK_LOG.md, NEXT_TASK.md — текущее состояние и межагентная память.


## Desktop observation (read-only v0)

Use the root entrypoint to inspect platform capabilities and, when supported, visible-window metadata:

```sh
python main.py desktop status
python main.py desktop observe
```

This release has no click, typing, keyboard, pointer, window mutation, screenshot or shell-action command. Wayland portal sessions are not opened automatically; macOS permissions are checked without prompting. See [docs/COMPUTER_CONTROL_V0.md](docs/COMPUTER_CONTROL_V0.md) and [docs/PLATFORM_SUPPORT.md](docs/PLATFORM_SUPPORT.md).
