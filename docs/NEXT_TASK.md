# Следующая задача ORIGIN

Приоритет: P0.

## Каноническая база main

- PR #2–#13 включены через PR #13; merge commit `a30c33a8a5077e61d08399db821d24e17d04ae020e8789aba540cd9c6c28954e`.
- PR #14 Reasoning Stream TUI v0 включён в main; merge commit `a9f0afbdff898de4e3d6969b94d285aaa98f3bcd52b117e0644c53d544786323`.
- PR #14 matrix run `53138264567`: success Python 3.11–3.14; 321 tests on Python 3.14.
- Main push runs `53139056959` and `53138987978`: success.
- PR #15 Agent Factory v0 is implemented and CI-validated but remains open/unmerged. Final PR #15 code head `3292112ae51c3fbae19f5ff8c5f351925534db553ae0465bab887c632a148af9`; run `53140669982` passed 344/344 tests on Python 3.14 and full matrix. PR #15 updates are not in main.
- PR #16 is deliberately stacked on PR #15 final docs head `c8ab167e5fafb7f3a1169bd8f3ec6116888dcc4d269f5cb8db2a543d19cbe337`.

## Реализованная база в main

- Typed core models, in-process EventBus, SQLite schema v2, durable event delivery.
- Task Runtime v0 with atomic lifecycle, DAG persistence, provenance and durable trace.
- Exact rational arithmetic, expression parsing, linear equations, propositional logic, positive Horn deduction and BFS/Dijkstra graph search with independent verification.
- Reasoning Integration v0: five stable capabilities, strict typed JSON DAG, sequential execution, explicit references, independent verification gates and durable records.
- Reasoning Stream TUI v0: Russian durable-event stream, capability/version, hashes, operation/verification status, DAG view, trace, opt-in provenance, terminal fallback/sanitization.
- Root `main.py` remains the single launcher.

## PR #15 — Agent Factory v0 (implemented, CI green, not merged)

Branch: `agent/gpt6/agent-factory-v0-main`. Base is main merge commit PR #14.
Final validated code head: `3292112ae51c3fbae19f5ff8c5f351925534db553ae0465bab887c632a148af9`.
PR #15 docs head: `c8ab167e5fafb7f3a1169bd8f3ec6116888dcc4d269f5cb8db2a543d19cbe337`.
CI run `53140669982`: success Python 3.11–3.14; 344/344 tests on Python 3.14; unit tests, setup, doctor, platform detection and TUI smoke passed across all jobs.

Agent Factory creates immutable declarative candidates, checks pinned capabilities and exact active Skill refs, runs six fixed baseline suites, requires explicit approval and provides version activation/rollback. It validates typed inputs/outputs, creates typed ReasoningEngine requests and persists lifecycle provenance/events. Scope and memory policy remain metadata only.

## Текущая задача: PR #16 — Agent Runtime v0

Branch: `agent/gpt6/agent-runtime-v0`, based on PR #15 docs head `c8ab167e5fafb7f3a1169bd8f3ec6116888dcc4d269f5cb8db2a543d19cbe337`. PR #15 remains open/unmerged. PR #16 is intentionally stacked; its diff includes PR #15 ancestry but PR #15 is separately tested.

### Реализовано на текущей ветке

- Active Agent Spec is loaded through AgentFactory; active candidate/spec hash is checked before and after plan preparation/execution.
- Typed JSON invocation is validated through existing Factory input contract, capability allowlist/version and resource budgets.
- Explicit `$ref` + `path` output bindings map values only from current ReasoningEngine node outputs.
- Existing ReasoningEngine performs all calculations and emits real stream events; no second solver/executor.
- Output contract is checked after successful operation verification.
- Successful/failed/not-run contract outcomes are persisted as VerificationRecord with method/evidence and `independent=false` for structural contract checks.
- Provenance links Agent candidate lineage to operation provenance and final output hash.
- Durable event records agent/version/candidate/task/execution IDs, input/request/output hashes and result.
- Deterministic execution identity and event replay provide idempotency; if Agent Runtime journal write fails after the Reasoning task succeeded, retry reuses ReasoningEngine's idempotent completed task and writes the missing Agent Runtime outcome.
- Invocation is serialized within one AgentRuntime instance. No cross-process leases or parallel DAG.
- CLI: `main.py agents execute AGENT_ID inputs.json operations.json output-bindings.json`.

### PR #16 acceptance criteria

1. Only active immutable candidate versions may execute.
2. Input contract, byte budget, operation count, capability ID/version allowlist are enforced before task intake.
3. Output bindings are closed declarative refs to existing node IDs and bounded JSON key/index paths; no eval or expressions.
4. ReasoningEngine is the only executor; real stream events are forwarded synchronously.
5. Output contract pass is recorded PASSED; contract/binding failure is FAILED; reasoning execution failure is NOT_RUN.
6. Output-contract verification is not mislabeled as independent mathematical verification.
7. Verification, provenance and agent outcome event are stored atomically in SQLite.
8. Provenance includes active candidate lineage and operation provenance; hashes are preserved.
9. Execution identity includes active spec hash, inputs, operations, output bindings and title; completed result replay is idempotent.
10. Retry after Agent Runtime outcome journal failure recovers from the completed ReasoningEngine task and stores the missing outcome.
11. Active agent version changes during invocation cause fail-closed rejection of the result.
12. Concurrent invocations through one runtime instance serialize; no parallel DAG.
13. CLI execute works end-to-end through root main.py.
14. Tests cover success, reasoning failure, output binding failure, output contract failure, idempotency, journal failure recovery, active version changes, concurrency and CLI.
15. CI must pass Python 3.11–3.14, full unit suite, setup, doctor, platform detection and TUI smoke.

## Следующая задача после PR #16: PR #17 — Skill Analysis / Integration v0

- Parse Markdown Skills as untrusted declarative documents.
- Check required sections, metadata, limits, syntax and provenance hash.
- Compare requested capabilities/rules against current registry and report supported/missing/conflicting items.
- Produce a declarative Integration Proposal with required code/algorithm/test work.
- Any code candidate stays isolated, is never executed from Markdown and passes static checks/tests/benchmarks/explicit approval before activation.
- Never grant privileges from Skill content.

## Later

- PR #18: capability reporting and read-only observation adapters for Kali X11, Kali Wayland and macOS.
- Later: policy-gated click/type with postcondition verification and independent STOP.
- Own neural architecture experiments only after symbolic benchmarks identify measurable limitations.

## Hard restrictions

- No ready-made LLM, pretrained/imported weights, distillation, hidden model APIs, model fallback or imitation learning.
- No Gradient Descent or corpus training.
- No shell/subprocess/arbitrary code from agent or Skill specs.
- No Computer Control actions, OS/root escalation or permission bypass.
- No fabricated chain-of-thought; only actual operations, evidence and verifications.
- Russian is primary user-facing language.
- STOP remains independent of reasoning/runtime.

## Agent handoff

Read AGENTS.md, HANDOFF.md, docs/PROJECT_STATE.md, docs/DECISIONS.md, this file and docs/WORK_LOG.md. Verify branch/PR/base/head and CI. New work starts from current main unless explicitly stacked on a documented unmerged PR. Never call unmerged changes part of main. Do not merge unless the user explicitly instructs.
