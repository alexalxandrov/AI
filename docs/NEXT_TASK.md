# Следующая задача ORIGIN

Приоритет: P0.

## Состояние интегрированного ядра

- PR #2–#13 включены в `main` через итоговый PR #13.
- PR #13 merge commit: `a30c33a8a5077e61d08399db821d24e17d04ae020e8789aba540cd9c6c28954e`.
- Reasoning integration HEAD до merge: `423d34ed2a0efb48c72f4f311c625189de02493fbde7c57b9d5614b62e9d469a`.
- Main push CI run `53136891587`: success.
- Python 3.11–3.14 PR matrix run `53119577771`: success; 310/310 tests on Python 3.14; setup, doctor, platform detection and TUI smoke test passed.

## Реализованная база в main

- Typed core models, bounded in-process EventBus, SQLite schema v2 and durable event delivery.
- Task Runtime v0: atomic lifecycle, DAG persistence, provenance and durable trace.
- Exact rational arithmetic and bounded expression parser.
- Single-variable linear equations with independent substitution oracle.
- Propositional logic with bounded parser and exhaustive truth table.
- Positive range-restricted Horn deduction with independent fixed-point verifier.
- BFS/Dijkstra graph path search with independent optimality verifier.
- Reasoning Integration v0: closed five-capability registry, typed JSON DAG, deterministic IDs, sequential executor, explicit references, independent verification gates, durable operations/verifications/provenance/events, end-to-end benchmark.
- Root `main.py` remains the only entrypoint. Natural-language understanding is not claimed; reasoning v0 accepts typed JSON plans.

## Текущая задача: PR #14 — Reasoning Stream TUI v0

Branch: `agent/gpt6/reasoning-stream-tui-v0`, based on main merge commit `a30c33a8a5077e61d08399db821d24e17d04ae020e8789aba540cd9c6c28954e`. Code head `50c71c33c231757afccd13541d965ada7c3a91f44aa5057bb028d94f2a27a3fb`; PR CI run `53138172723` passed on Python 3.11–3.14, 321/321 tests on Python 3.14. PR #14 is open, not merged.

Purpose: provide a compact Russian view of real durable reasoning events, operation states, verification states, provenance and dependency DAG.

Acceptance:
1. Dedicated renderer under `origin/tui/`, no external UI dependencies.
2. Live stream follows actual durable event sequence and timestamp.
3. Events show node, capability/version, input/result hashes and operation/verification status when persisted.
4. DAG rendered in topological order with explicit dependency edges.
5. Missing records remain explicitly missing; no guessed success/failure.
6. `main.py reason` and TUI «выполнить» use the shared renderer.
7. `main.py trace TASK_ID` renders event history, DAG and audit states.
8. `main.py trace TASK_ID --details` additionally displays operation provenance and parent links.
9. Non-TTY output contains no ANSI; terminal output is compact; long messages are truncated; terminal control characters are sanitized.
10. Broken pipe disables renderer output without cancelling or corrupting reasoning execution.
11. Tests cover durable ordering, non-TTY fallback, long messages, broken pipe, graph branches, blocked nodes and verification status.
12. CI passed: run 53138172723, Python 3.11–3.14, 321/321 unit tests on Python 3.14, setup, doctor, platform detection and TUI smoke in all four jobs.
13. Update README, TUI_SPEC, PROJECT_STATE, NEXT_TASK, WORK_LOG and handoff docs with actual commit/run IDs.

## Следующая задача: PR #15 — Agent Factory v0

Only after PR #14 is validated:
- Typed agent and skill specifications with immutable capability references.
- Candidate generation in an isolated workspace; active runtime files remain untouched.
- Static validation, unit tests, benchmark regression and explicit approval.
- Candidate lifecycle: draft -> validation -> tests -> approved -> active; rejection and rollback.
- Agent Factory uses existing ReasoningEngine, TaskRuntime and provenance/event trace.
- Markdown is untrusted declarative input and never directly executable.
- No self-modification of the running process or automatic permission escalation.

## Later stages

- PR #16: separate skill analysis/integration pipeline only if not covered by Agent Factory.
- PR #17: capability reporting and read-only Computer Control adapters for Kali X11, Kali Wayland and macOS.
- Later: policy-gated click/type actions with postcondition verification and independent STOP.
- Own neural architecture experiments only after symbolic benchmarks identify measurable limitations.

## Non-negotiable restrictions

- No ready-made LLM, pretrained/imported weights, distillation, hidden model APIs, model fallback or imitation learning.
- No Gradient Descent and no corpus training.
- No unbounded parallel DAG execution.
- No Computer Control actions, shell/root escalation or permission bypass.
- No fabricated chain-of-thought. Stream only actual events and verified operations.
- Russian is the primary user-facing language.
- STOP remains independent of reasoning and runtime.

## Agent handoff

Read `AGENTS.md`, `HANDOFF.md`, `docs/PROJECT_STATE.md`, `docs/DECISIONS.md`, this file and `docs/WORK_LOG.md`. Verify actual main and branch HEAD before further changes. New work normally starts from current main in a dedicated branch and is delivered through a PR. Never claim unmerged changes are in main. Do not merge without explicit user instruction.
