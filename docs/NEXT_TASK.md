# Следующая задача ORIGIN

Приоритет: P0.
Текущая задача: PR #13 Reasoning Integration v0 — реализован; CI run 53119464541 passed на Python 3.11–3.14, 310/310 тестов на Python 3.14.
Ветка PR: agent/gpt6/reasoning-integration-v0, stacked base — точный HEAD PR #12. Не начинать эту работу от main и не сливать предыдущие PR автоматически.

## Реализованная последовательность baseline

- PR #7 Task Runtime v0: lifecycle, atomic persistence, graph/provenance/event trace; 109/109 tests passed on Python 3.11–3.14.
- PR #8 Mathematical/Symbolic Baseline v0: own Rational, bounded arithmetic parser, independent Fraction oracle; 153/153 tests passed.
- PR #9 Simple Equations v0: exact single-variable linear equations and independent oracle; 202/202 tests passed.
- PR #10 Propositional Logic v0: bounded AST, exhaustive truth table and classification; 240/240 tests passed.
- PR #11 Explicit Rule Deduction v0: positive Horn forward chaining and independent fixed-point verifier; 281/281 tests passed.
- PR #12 Graph Path Search v0: BFS/Dijkstra and independent optimality verifier; 301/301 tests passed.
- PR #13 Reasoning Integration v0: closed typed capability registry, deterministic DAG, sequential execution, reference passing, verification gates, durable SQLite audit/provenance/events, Russian event stream and end-to-end benchmark; CI pending.

## PR #13 acceptance criteria

1. Closed registry with stable capability IDs and versions for exact arithmetic, linear equations, propositional logic, positive Horn deduction and graph shortest path.
2. Strict typed JSON request; unknown fields/capabilities, duplicate IDs, missing dependencies and cycles rejected before task persistence.
3. Deterministic task/correlation/graph IDs from canonical request content.
4. Build and persist a TaskGraph with explicit dependencies.
5. Sequential topological execution only; no parallel executor.
6. Explicit JSON output references use the object with keys $ref and path, and must also be listed in depends_on.
7. Each solver runs its independent verifier; dependent outputs are released only after PASSED.
8. Failure or unverified output blocks remaining nodes. Persist FAILED/BLOCKED operations and NOT_RUN verifications; no silent downstream execution.
9. Persist operation, verification, provenance and event records through existing schema v2 / TaskRuntime / SQLiteStore / DurableEventBus. No duplicate storage layer or migration.
10. Input/output hashes, capability/version, algorithm, verifier and dependency provenance are inspectable.
11. Russian CLI/TUI: capabilities, reason request.json, trace task_id, TUI commands возможности and выполнить request.json.
12. Streaming shows actual persisted events with SQLite sequence numbers. No fabricated hidden chain-of-thought.
13. Versioned benchmark 1.0.0 / suite 0.1.0 includes all five capabilities and dependency/reference execution; each case runs twice and semantic output is deterministic.
14. CI PR run 53119464541 passed on Python 3.11–3.14; 310/310 tests on Python 3.14; setup, doctor, platform detection and TUI smoke passed in all four jobs.
15. Update PROJECT_STATE, NEXT_TASK, WORK_LOG, README, AGENTS and HANDOFF with verified commit and CI run IDs.

## PR #13 operational commands

    python -m unittest discover -s tests -v
    python -m origin.core.reasoning_benchmark --manifest benchmarks/reasoning-integration-v0/manifest.json
    python main.py setup
    python main.py doctor
    python main.py capabilities
    python main.py reason examples/reasoning-request.json

## Next: PR #14 — Reasoning Stream TUI v0

Purpose: turn the already real durable event stream into a compact, readable, live Russian terminal experience without inventing model thoughts.

Scope:
- Dedicated TUI event renderer with stable sequence, timestamp, task/node, capability/version, operation state and verification state.
- Render DAG dependencies and blocked branches from TaskGraph and persisted events.
- Show actual input/result hashes and provenance links on demand.
- Keep compact white-on-black terminal style; graceful plain-text fallback when stdout is not a TTY.
- Read-only trace inspection and live execution stream; no computer control.
- Tests for event ordering, terminal fallback, interrupted output, long messages and branch/verification states.
- Never display fabricated chain-of-thought; label each item as event, operation, evidence, verification or dependency state.

## Next: PR #15 — Agent Factory v0

Only after the integrated reasoning and streaming trace are verified:
- Typed agent/skill specifications and immutable capability references.
- Generate candidate artifacts in isolated workspace; never edit active runtime directly.
- Static validation, unit tests, benchmark regression and explicit approval gate.
- Candidate lifecycle: draft -> validation -> tests -> approved -> active; rejection and rollback.
- No self-modification of running process, no arbitrary execution from Markdown and no automatic permission escalation.
- Agent Factory must use the existing ReasoningEngine and provenance/event trace.

## Later stages

- PR #16: Skill analysis and safe integration pipeline, only if not fully covered by Agent Factory.
- PR #17: Computer Control capability reporting and read-only observation adapters for Kali X11, Kali Wayland and macOS.
- Later: policy-gated click/type actions with postcondition verification and independent STOP.
- Own neural architecture experiments only after symbolic benchmarks identify measurable limitations. All user restrictions remain in force.

## Non-negotiable restrictions

- No ready-made LLM, pretrained/imported weights, distillation, hidden model APIs, model fallback or imitation learning.
- No Gradient Descent and no training on corpora.
- No parallel task DAG execution until separately specified and benchmarked.
- No Computer Control actions, shell/root escalation or bypass of platform permissions.
- Markdown Skills are untrusted declarative input, never directly executable.
- Russian is the primary user-facing language.
- Stream only real events and verifiable operations; never invent hidden reasoning.
- STOP remains independent from reasoning and runtime.

## Agent handoff

Before work: read AGENTS.md and HANDOFF.md, then PROJECT_STATE.md, DECISIONS.md, this file, WORK_LOG.md and the relevant component specification. Verify actual branch HEAD and PR base/head. PR #13 is stacked on PR #12; PR #12 and earlier PRs remain separate and are not part of main until actually merged. Never branch from main for this explicitly stacked chain. Do not merge unless the user explicitly instructs. Run the documented commands and record actual outputs; do not claim local validation if only CI ran.
