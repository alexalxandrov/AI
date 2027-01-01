# Состояние проекта ORIGIN

Дата актуализации: 2027-01-01.
Канонический репозиторий: https://github.com/alexalxandrov/AI
Каноническая ветка: `main`.

## Каноническая история main

- PR #2–#13 включены через PR #13; merge commit: `a30c33a8a5077e61d08399db821d24e17d04ae020e8789aba540cd9c6c28954e`.
- PR #14 Reasoning Stream TUI v0 включён в main; merge commit: `a9f0afbdff898de4e3d6969b94d285aaa98f3bcd52b117e0644c53d544786323`.
- PR #14 final matrix run `53138264567`: success Python 3.11–3.14; 321/321 tests on Python 3.14; setup/doctor/platform/TUI smoke passed in all four jobs.
- Main push runs after PR #14: `53139056959` and `53138987978`, both success.
- Main includes reasoning baseline and structured Russian durable-event TUI. No PR #15 Agent Factory changes are in main yet.

## Назначение

ORIGIN — локальная платформа независимого reasoning и создания специализированных агентов без готовых LLM и заимствованных весов.

Hard limits:
- Готовые LLM, чужие веса, дистилляция, скрытые вызовы моделей и fallback запрещены.
- Gradient Descent и обучение на корпусах запрещены.
- Разрешены символические, математические, алгоритмические, поисковые методы, собственные нейросетевые архитектуры и эволюционная оптимизация объяснимых параметров.
- Русский — основной язык; TUI белым по чёрному.
- Корневой `main.py` — постоянная единая точка запуска.
- Markdown Skills — недоверенные декларативные документы, не исполняются напрямую.
- Computer Control выключен по умолчанию; необходимы native permissions, Policy Gate, postcondition checks и независимый STOP.

## Целевые среды

Первая линейка Computer Control: Kali Linux / X11, Kali Linux / Wayland и macOS; Windows не включён.
Ранее на основной машине пользователя read-only detection подтвердила Kali GNU/Linux Rolling, XFCE, X11 и Python 3.14.10; системные пакеты и настройки ОС не менялись.

## Реализовано в main

- `main.py`: bootstrap setup, doctor, platform detection, русский TUI, Markdown Skill import/validate/list, reasoning CLI.
- `origin/core/models.py`: immutable typed TaskEnvelope, TaskNode, TaskGraph, OperationRecord, VerificationRecord, ProvenanceRecord, EventRecord.
- `origin/core/events.py`: bounded in-process EventBus и SQLite-backed DurableEventBus.
- `origin/core/storage.py`: SQLiteStore schema v2, migrations, transactional writes, DAG/provenance relations, append-only records, durable delivery ledger.
- `origin/core/task_runtime.py`: task lifecycle, atomic transitions, graph persistence, child retry policy, durable trace.
- `origin/math/rational.py`, `parser.py`: собственная точная рациональная арифметика и bounded expression parser.
- `origin/math/equations.py`: линейные уравнения одной переменной с независимой подстановочной проверкой.
- `origin/math/logic.py`: bounded propositional parser/AST, exhaustive truth table, SAT/UNSAT, tautology/contradiction.
- `origin/math/deduction.py`: bounded positive Horn forward chaining, derivation provenance и независимая проверка fixed point.
- `origin/math/graph.py`: BFS/Dijkstra, deterministic tie-breaking и независимая проверка оптимальности.
- `origin/core/reasoning.py`: closed registry пяти capabilities, typed JSON DAG, deterministic IDs, sequential executor, explicit references, independent verification gates, SQLite operations/verifications/provenance/events.
- `origin/tui/reasoning_stream.py`: compact Russian durable event renderer, operation/verification states, DAG, trace, opt-in provenance, non-TTY output, terminal sanitization and broken-pipe tolerance.
- Versioned benchmark suites для математических, логических, дедуктивных, графовых и end-to-end reasoning components.
- Computer Control остаётся не реализованным и выключенным.

## Статус компонентов

| Компонент | Статус |
|---|---|
| Bootstrap/root launcher | Implemented; CI passed |
| Markdown Skill intake | Implemented; pending_review only |
| Runtime platform detection | Implemented; read-only detection verified on Kali/XFCE/X11 |
| Typed core models / EventBus / SQLite schema v2 | Implemented; CI passed |
| Task Runtime v0 | Implemented; CI passed 109 tests |
| Exact math / expression parser | Implemented; CI passed 153 tests |
| Simple equations v0 | Implemented; CI passed 202 tests |
| Propositional logic v0 | Implemented; CI passed 240 tests |
| Explicit Horn deduction v0 | Implemented; CI passed 281 tests |
| Graph path search v0 | Implemented; CI passed 301 tests |
| Reasoning integration v0 | Merged to main; CI passed 310 tests |
| Reasoning Stream TUI v0 | Merged to main; PR matrix run 53138264567 passed 321 tests on Python 3.14 |
| Agent Factory v0 | Implemented on PR #15 branch; CI run 53140669982 passed Python 3.11–3.14, 344/344 tests on Python 3.14; PR #15 remains open/unmerged |
| Agent Runtime v0 | Implemented on stacked PR #16 branch; CI pending; not in main |
| Skill analysis/integration pipeline | Planned PR #17 |
| Kali X11 / Wayland / macOS Computer Control adapters | Planned PR #18 |

## Текущая работа — Agent Runtime v0 (PR #16)\n\nBranch: `agent/gpt6/agent-runtime-v0`, based on final PR #15 head `c8ab167e5fafb7f3a1169bd8f3ec6116888dcc4d269f5cb8db2a543d19cbe337`. PR #15 remains open/unmerged; this is a documented stacked branch, not part of main.\n\nImplemented so far: active Agent Spec loading and version checks; typed invocation preparation via AgentFactory; explicit output binding map; existing ReasoningEngine execution and live event callback; output contract validation; durable VerificationRecord/ProvenanceRecord/EventRecord; deterministic execution identity and idempotent result replay; recovery path after Agent Runtime journal-write failure; same-instance execution serialization; fail-closed on active version changes. CLI command `main.py agents execute`. Tests are added; CI pending.\n\n## Реализовано в main — baseline + TUI\n\n## Текущая работа — Agent Factory v0

Branch: `agent/gpt6/agent-factory-v0-main`.
Base: main merge commit `a9f0afbdff898de4e3d6969b94d285aaa98f3bcd52b117e0644c53d544786323`.
PR #15 code HEAD: `3292112ae51c3fbae19f5ff8c5f351925534db553ae0465bab887c632a148af9`; CI run `53140669982` passed 344 tests on Python 3.14 and full Python 3.11–3.14 setup/doctor/platform/TUI matrix. PR is open and unmerged.

Implementation currently includes:
- Agent Spec 1.0.0 with canonical SHA-256 identity, pinned capability version/scope, exact Skill refs, A0/A1 autonomy, memory metadata, input/output contracts and budgets.
- Candidate lifecycle with explicit approval/rejection/block, immutable active versions, pointer/history and rollback.
- Isolated candidate workspace, root containment and symlink checks.
- Exact active Skill validation and source bytes SHA-256 verification.
- Durable EventRecord + ProvenanceRecord on lifecycle transitions.
- Fixed six-suite repository regression gate.
- Typed input/output contract validation, explicit `$input` placeholders and deterministic ReasoningEngine request preparation.
- CLI integration through `main.py agents`: create/list/show/validate/approve/activate/reject/rollback/prepare/check-output/benchmarks.

Important current limits:
- No code generation or arbitrary code execution.
- No Agent Runtime executing the spec; prepared typed JSON is passed to the existing `main.py reason` / ReasoningEngine.
- Capability scopes are audit metadata only, not runtime/system permissions.
- Memory policy is metadata; no agent memory store exists.
- Candidate code and Markdown Skills are never executed.

## CI history

- PR #14 final matrix run `53138264567`: success Python 3.11–3.14; 321 tests on Python 3.14; setup/doctor/platform/TUI smoke success.
- Main push runs `53139056959` and `53138987978`: success.
- PR #13 run `53119577771`: success Python 3.11–3.14; 310 tests.
- PR #12 runs `53118460200` / `53118461742`: success, 301 tests.
- PR #11 runs `53051445689`, `53051450896`, `53051452027`: success, 281 tests.
- PR #10 runs `53050169289`, `53050187258`: success, 240 tests.
- PR #9 run `53048705246`: success, 202 tests.
- PR #8 run `53047650522`: success, 153 tests.
- PR #7 run `53046959025`: success, 109 tests.
- PR #6 run `53031337965`: success Python 3.11–3.14.
- Earlier infrastructure CI details remain in `docs/WORK_LOG.md`.

## Следующие этапы

1. Agent Factory v0 (PR #15) implemented and CI-validated; await merge.
2. Agent Runtime v0 (PR #16): execute active specs using ReasoningEngine, validate/persist output-contract evidence and budgets.
3. Safe Skill analysis/integration pipeline (PR #17).
4. Read-only observation adapters for Kali X11, Kali Wayland and macOS (PR #18).
5. Later: policy-gated click/type, postcondition verification and independent STOP.
6. Own neural architecture experiments after symbolic baselines show measurable limits.

## Межагентная передача

Repository is source of truth. Start with AGENTS.md, HANDOFF.md, docs/DECISIONS.md, docs/PROJECT_STATE.md, docs/NEXT_TASK.md and docs/WORK_LOG.md. Verify actual remote refs. New work normally starts from current main in a separate branch and goes through a PR. Never call unmerged work part of main. Record exact commits, CI run IDs, test totals and remaining limits.
