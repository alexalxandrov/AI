# Следующая задача ORIGIN

Приоритет: P0.

## Каноническая база

- PR #2–#13 включены в main через PR #13; merge commit `a30c33a8a5077e61d08399db821d24e17d04ae020e8789aba540cd9c6c28954e`.
- PR #14 Reasoning Stream TUI v0 включён в main; merge commit `a9f0afbdff898de4e3d6969b94d285aaa98f3bcd52b117e0644c53d544786323`.
- PR #14 matrix CI run `53138264567`: success на Python 3.11–3.14; 321 тест на Python 3.14; unit tests, setup, doctor, platform detection, TUI smoke прошли во всех jobs.
- Main push runs после PR #14: `53139056959` и `53138987978` — success.
- Текущий main на старте Agent Factory: `a9f0afbdff898de4e3d6969b94d285aaa98f3bcd52b117e0644c53d544786323`.

## Уже реализованная база в main

- Typed core records, in-process EventBus, SQLite schema v2, durable event delivery.
- Task Runtime v0: atomic lifecycle, task DAG persistence, provenance and durable trace.
- Exact rational arithmetic, expression parsing, linear equations, propositional logic, explicit Horn deduction and BFS/Dijkstra graph search; each has a bounded implementation and independent verification/benchmark.
- Reasoning Integration v0: five immutable capability IDs/versions, strict typed JSON DAG, sequential executor, reference passing, independent verification gates, durable operations/verifications/provenance/events.
- Reasoning Stream TUI v0: compact Russian event stream, sequence/timestamps, operation/verification states, DAG display, trace and opt-in provenance, plain-text fallback and terminal sanitization.
- Root `main.py` remains the only entrypoint. Reasoning v0 does not claim free-form natural-language understanding.

## Текущая задача: PR #15 — Agent Factory v0

Branch: `agent/gpt6/agent-factory-v0-main`, created from the latest main merge commit above. PR #15 HEAD `3292112ae51c3fbae19f5ff8c5f351925534db553ae0465bab887c632a148af9`; CI run `53140669982` passed Python 3.11–3.14 (344/344 tests on Python 3.14); PR is open and not merged.

Purpose: create and govern immutable declarative specialist-agent candidates built only from existing verified capabilities.

### Current implementation scope

- Agent Spec 1.0.0: pinned capability ID/version/scope, exact Skill refs (id/version/SHA-256), A0/A1 declaration, memory policy metadata, input/output JSON contracts and resource budgets.
- Candidate lifecycle: draft → validation → tests → tested → explicit human approval → active; rejection, blocking and rollback.
- Isolated candidate workspace, immutable active-version artifacts, current pointer/history, path containment and symlink rejection.
- Durable EventRecord and linked ProvenanceRecord for each lifecycle change.
- Static reference checks: exact capability version; Skill must be active, exact version/hash, present under project root and byte-hash verified.
- Regression gate runs six fixed built-in suites: exact math, linear equations, propositional logic, Horn deduction, graph path search, reasoning integration. No user-selectable runner or shell command.
- Active-agent input contract validation, bounded `$input` field-path binding, declared capability allowlist, exact versions, max operation/input budgets and deterministic ReasoningEngine request preparation.
- Output contract and max-output-size validation.
- CLI commands: agents create/list/show/validate/approve/activate/reject/rollback/prepare/check-output/benchmarks.
- Candidate JSON/Markdown is declarative. No candidate code is executed. Scope is metadata only; memory policy is metadata only; no runtime permission grant or agent memory store.

### PR #15 acceptance criteria

1. Strict JSON parser rejects duplicate keys, unknown fields, malformed versions, invalid scopes, unsupported autonomy and invalid budgets.
2. Candidate ID is derived from canonical spec SHA-256; nested spec/contracts cannot mutate after parsing.
3. Candidate creation writes only to `agents/candidates`; active runtime remains unchanged.
4. Capability references are closed against CapabilityRegistry and pinned to exact versions.
5. Skill references require active status, exact version/hash, contained source path and matching source bytes.
6. Input/output contract subset validates supported JSON types, required fields, enum, max length/items, minimum/maximum; unknown object properties are rejected.
7. `$input` references resolve only existing object field paths; no eval, imports, code, arbitrary path access or template execution.
8. Prepared request uses only the agent-declared capabilities and exact versions, enforces operation and input budgets, and passes ReasoningEngine request validation.
9. Candidate lifecycle transition table prevents activation before tested + explicit approval.
10. Every lifecycle event has a durable provenance record and a parent link to the previous candidate provenance where applicable.
11. Six fixed benchmark suites run as validation gate; any failed/partial/nondeterministic suite blocks the candidate.
12. Activation writes immutable version artifacts and updates a pointer; switching versions updates previous candidate state.
13. Rollback targets only an earlier activated immutable artifact and revalidates its hashes/references.
14. CLI lifecycle and prepare/check-output paths work from root `main.py`.
15. Tests cover malformed/duplicate spec, path/symlink containment, skill status/hash, event atomicity, candidate persistence, approval gate, regression block/pass, version switching, rollback, input binding, capability allowlist, contracts and budgets.
16. CI passed: run 53140669982, Python 3.11–3.14, 344/344 tests on Python 3.14, setup/doctor/platform detection/TUI smoke all green in four jobs.

## Следующая задача после PR #15: PR #16 — Agent Runtime v0

- Execute an activated Agent Spec using existing ReasoningEngine only.
- Keep input binding, capability allowlist, exact versions and budgets as enforced boundaries.
- Validate and persist final output contract verification with provenance and durable events.
- Fail closed on stale capabilities, invalid skill references, unsupported contracts, budget exhaustion and failed verification.
- No new solver code execution, model fallback, subprocess, shell or arbitrary dynamic modules.
- Agent execution should be traceable from active agent/version and spec hash to task, operations, output and contract verification.

## Later stages

- PR #17: safe Skill analysis/integration pipeline (parse declarative Markdown, report missing capabilities/conflicts, propose isolated code candidates, tests and human approval).
- PR #18: capability reporting and read-only Computer Control adapters for Kali X11, Kali Wayland and macOS.
- Later: policy-gated click/type with postcondition verification and independent STOP.
- Own neural architecture experiments only after symbolic benchmarks identify measurable limits.

## Non-negotiable restrictions

- No ready-made LLM, pretrained/imported weights, distillation, hidden model APIs, model fallback or imitation learning.
- No Gradient Descent and no corpus training.
- No unbounded parallel DAG execution.
- No Computer Control actions, shell/root escalation or permission bypass.
- No fabricated chain-of-thought. Show only actual events, operations, evidence and checks.
- Russian is the primary user-facing language.
- STOP remains independent of reasoning and runtime.

## Agent handoff

Read `AGENTS.md`, `HANDOFF.md`, `docs/PROJECT_STATE.md`, `docs/DECISIONS.md`, this file and `docs/WORK_LOG.md`. Verify actual main and branch HEAD before further changes. New work normally starts from current main in a dedicated branch. Do not merge unless the user explicitly requests it. Record exact commits, CI run IDs, test totals and limitations.
