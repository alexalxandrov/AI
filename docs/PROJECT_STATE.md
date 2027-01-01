# Состояние проекта ORIGIN

Дата: 2027-01-01.
Репозиторий: https://github.com/alexalxandrov/AI
Каноническая ветка: main.

## Каноническая история main

- PR #2–#13 включены в main через PR #13. Merge commit: a30c33a8a5077e61d08399db821d24e17d04ae020e8789aba540cd9c6c28954e.
- PR #14 Reasoning Stream TUI v0 включён в main. Merge commit: a9f0afbdff898de4e3d6969b94d285aaa98f3bcd52b117e0644c53d544786323.
- PR #14 CI run 53138264567: success Python 3.11–3.14; 321/321 tests on Python 3.14.
- Main push runs 53139056959 and 53138987978: success.
- PR #15 Agent Factory v0 реализован и CI-валидирован, но остаётся open/unmerged. Final code head 3292112ae51c3fbae19f5ff8c5f351925534db553ae0465bab887c632a148af9; CI run 53140669982: success Python 3.11–3.14, 344/344 tests on Python 3.14. PR #15 changes are not in main.
- PR #16 Agent Runtime v0 построен stacked branch поверх PR #15. Его изменения не входят в main.

## Назначение и ограничения

ORIGIN — локальная платформа независимого reasoning и создания специализированных агентов без готовых LLM и заимствованных весов.

- Готовые LLM, чужие веса, distillation, hidden model APIs and fallback запрещены.
- Gradient Descent и обучение на корпусах запрещены.
- Разрешены символические, математические, алгоритмические, поисковые методы, собственные neural architectures и эволюционная оптимизация объяснимых параметров.
- Русский — основной язык; TUI белым по чёрному.
- Корневой main.py — единая точка запуска.
- Markdown Skills — недоверенные декларативные документы, не исполняются напрямую.
- Computer Control выключен по умолчанию; нужны native permissions, Policy Gate, postcondition checks и независимый STOP.

## Целевые платформы

Первая линейка Computer Control: Kali Linux/X11, Kali Linux/Wayland и macOS; Windows пока не включён.
Ранее на основной машине пользователя read-only detection подтвердила Kali GNU/Linux Rolling, XFCE, X11 и Python 3.14.10; системные пакеты и настройки ОС не менялись.

## Реализовано в main

- main.py: bootstrap setup, doctor, platform detection, русский TUI, Markdown Skill import/validate/list, reasoning CLI.
- origin/core/models.py: immutable typed TaskEnvelope, TaskNode, TaskGraph, OperationRecord, VerificationRecord, ProvenanceRecord, EventRecord.
- origin/core/events.py: bounded in-process EventBus и SQLite-backed DurableEventBus.
- origin/core/storage.py: SQLiteStore schema v2, migrations, transactional writes, DAG/provenance relations, append-only records, durable delivery ledger.
- origin/core/task_runtime.py: task lifecycle, atomic transitions, graph persistence, child retry policy, durable trace.
- origin/math/rational.py, parser.py: точная рациональная арифметика и bounded expression parser.
- origin/math/equations.py: linear equations with independent substitution verification.
- origin/math/logic.py: bounded propositional parser/AST, exhaustive truth table, SAT/UNSAT, tautology/contradiction.
- origin/math/deduction.py: bounded positive Horn forward chaining, derivation provenance and independent fixed-point verification.
- origin/math/graph.py: BFS/Dijkstra, deterministic tie-breaking and independent optimality verification.
- origin/core/reasoning.py: closed registry of five capabilities, typed JSON DAG, deterministic IDs, sequential executor, explicit references, independent verification gates, SQLite operations/verifications/provenance/events.
- origin/tui/reasoning_stream.py: Russian durable-event renderer, operation/verification states, DAG, trace, opt-in provenance, non-TTY output, terminal sanitization and broken-pipe tolerance.
- Versioned benchmarks for mathematical, logical, deduction, graph and end-to-end reasoning components.
- Computer Control remains unimplemented and disabled.

## Статус компонентов

| Компонент | Статус |
|---|---|
| Bootstrap / root launcher | Implemented; CI passed |
| Markdown Skill intake | Implemented; pending_review only |
| Runtime platform detection | Implemented; read-only detection verified on Kali/XFCE/X11 |
| Typed core / EventBus / SQLite v2 | Implemented; CI passed |
| Task Runtime v0 | Implemented; CI passed 109 tests |
| Exact math / expression parser | Implemented; CI passed 153 tests |
| Simple equations v0 | Implemented; CI passed 202 tests |
| Propositional logic v0 | Implemented; CI passed 240 tests |
| Explicit Horn deduction v0 | Implemented; CI passed 281 tests |
| Graph path search v0 | Implemented; CI passed 301 tests |
| Reasoning Integration v0 | Merged to main; CI passed 310 tests |
| Reasoning Stream TUI v0 | Merged to main; PR CI passed 321 tests |
| Agent Factory v0 (PR #15) | Implemented; CI passed 344 tests; PR open/unmerged |
| Agent Runtime v0 (PR #16) | Implemented in stacked branch; CI pending; not in main |
| Skill analysis/integration | Planned PR #17 |
| Read-only Computer Control adapters | Planned PR #18 |

## PR #15 — Agent Factory v0

Branch: agent/gpt6/agent-factory-v0-main, based on latest main merge commit PR #14.
Final code HEAD: 3292112ae51c3fbae19f5ff8c5f351925534db553ae0465bab887c632a148af9.
CI run 53140669982: success Python 3.11–3.14; 344 tests on Python 3.14; full unit/setup/doctor/platform/TUI matrix passed.
PR remains open/unmerged.

Implementation:
- Agent Spec 1.0.0 with canonical SHA-256, pinned capability ID/version/scope, exact active Skill references, A0/A1 autonomy, memory metadata, input/output contracts and budgets.
- Isolated candidate workspace; immutable active artifacts; explicit approval, rejection, activation, supersession and rollback lifecycle.
- Durable candidate snapshots in SQLite event journal; recovery of missing/stale JSON workspace snapshots.
- Exact active Skill status/version/hash/path/bytes verification.
- Six fixed repository regression suites as the testing gate.
- Typed input/output validation and deterministic typed ReasoningEngine request preparation.
- CLI main.py agents create/list/show/validate/approve/activate/reject/rollback/prepare/check-output/benchmarks.
- No candidate code generation or arbitrary execution; scope is metadata only, memory policy is metadata only.

## Текущая работа — PR #16 Agent Runtime v0

Branch: agent/gpt6/agent-runtime-v0.
Base: PR #15 docs head c8ab167e5fafb7f3a1169bd8f3ec6116888dcc4d269f5cb8db2a543d19cbe337.
PR #15 remains open/unmerged; PR #16 is intentionally stacked and is not part of main.

Implemented so far:
- Active Agent Spec and immutable candidate version checks before/after plan preparation and execution.
- Reuses AgentFactory for input contract, exact capability/version allowlist, operation/input budgets and explicit input-field references.
- Explicit output bindings map required contract fields from existing ReasoningEngine node outputs using bounded reference/path traversal.
- ReasoningEngine is the only computation executor; its real StreamEvent callback is forwarded.
- Output-contract verification is structurally validated and marked independent=false; mathematical correctness remains the responsibility of capability verifiers.
- Reasoning failures create NOT_RUN agent-output verification; binding/contract failures create FAILED; success creates PASSED.
- Final outcome is persisted atomically as VerificationRecord + ProvenanceRecord + durable EventRecord.
- Provenance links active candidate lineage, operation provenance and result/input/request hashes.
- Deterministic execution identity and durable result replay provide idempotency.
- Retry after Agent Runtime journal failure reuses a successful ReasoningEngine task without re-running computation.
- Same-instance invocations are serialized; active-version changes during execution fail closed.
- CLI: main.py agents execute AGENT_ID inputs.json operations.json output-bindings.json.
- Tests added for success, engine failure, output mapping/contract failure, idempotency, journal failure recovery, active-version change, concurrent invocation and CLI.
- CI pending for this branch.

Limits:
- No separate agent processes, scheduler, worker pool, parallel DAG or multi-agent delegation.
- No cross-process leases. One writer process per project DB is assumed.
- An interrupted TaskStatus.RUNNING task is not auto-resumed; its durable trace remains available.
- No user-supplied code or Markdown execution, shell, subprocess, external model, OS permissions or Computer Control.

## CI history

- PR #16: pending for current head.
- PR #15: run 53140669982, success Python 3.11–3.14; 344 tests on Python 3.14.
- PR #14: run 53138264567, success Python 3.11–3.14; 321 tests on Python 3.14.
- Main push runs after PR #14: 53139056959, 53138987978, both success.
- PR #13: run 53119577771, success Python 3.11–3.14; 310 tests on Python 3.14.
- Earlier component CI runs are detailed in docs/WORK_LOG.md.

## Следующие этапы

1. Complete and validate Agent Runtime v0 (PR #16).
2. PR #17: safe declarative Skill analysis/integration pipeline.
3. PR #18: capability reporting and read-only adapters for Kali X11, Kali Wayland and macOS.
4. Later: policy-gated click/type actions with postcondition verification and independent STOP.
5. Own neural architecture experiments only after symbolic benchmarks identify measurable limits.

## Межагентная передача

Repository is the source of truth. Read AGENTS.md, HANDOFF.md, docs/DECISIONS.md, docs/PROJECT_STATE.md, docs/NEXT_TASK.md and docs/WORK_LOG.md. Verify actual remote refs, PR base/head and CI. New work normally starts from current main; stacked work is allowed only when explicitly documented and must not be called part of main. Record exact commits, CI run IDs, test totals and limitations.
