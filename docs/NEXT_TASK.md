# Следующая задача ORIGIN

Приоритет: P0.
Статус: PR #12 Graph Path Search v0 реализован; CI validation pending. Следующая задача начинается после проверки PR #12.

## Последовательность реализованных baseline-компонентов

- PR #7 Task Runtime v0: lifecycle, atomic persistence, graph/provenance/event trace; 109/109 tests passed on Python 3.11–3.14.
- PR #8 Mathematical/Symbolic Baseline v0: own Rational, bounded arithmetic parser, independent Fraction oracle; 153/153 tests passed.
- PR #9 Simple Equations v0: exact single-variable linear equations, independent substitution/classification oracle; 202/202 tests passed.
- PR #10 Propositional Logic v0: bounded AST, exhaustive truth table, SAT/UNSAT and tautology classification; 240/240 tests passed.
- PR #11 Explicit Rule Deduction v0: positive range-restricted Horn rules, bounded forward chaining, derivation provenance and independent fixed-point verifier; 281/281 tests passed.
- PR #12 Graph Path Search v0: typed directed/undirected graph, BFS/Dijkstra, deterministic tie-breaking, independent Bellman-Ford-style optimality verifier; 301/301 tests passed on Python 3.11–3.14.

## PR #12 acceptance

- Typed immutable Graph and Edge records; unique node and edge identifiers; endpoint validation.
- Either all edges unweighted or all weighted with non-negative integer costs; mixed and negative weights rejected.
- BFS for unweighted graphs, Dijkstra for weighted graphs.
- Deterministic equal-cost tie: lexicographically smallest complete node sequence, then edge-ID sequence.
- Directed/undirected support; parallel edges, cycles and zero-weight edges handled deterministically.
- Explicit source=target and unreachable semantics; no partial path on unreachable.
- Resource limits for nodes, edges and expanded nodes; limit breach raises, never returns a partial optimum.
- Independent verifier checks edge-by-edge validity, exact cost, reachability and optimality using a different bounded relaxation algorithm.
- In-memory linked OperationRecord, VerificationRecord, ProvenanceRecord and EventRecord.
- Versioned benchmark format 1.0.0 / suite 0.1.0, 20 cases, repeated execution for determinism.
- CI push run 53118460200 and PR run 53118461742 passed on Python 3.11–3.14; 301/301 tests on Python 3.14 log; setup, doctor, platform detection and TUI smoke test passed in all jobs.
- Update docs/PROJECT_STATE.md, docs/NEXT_TASK.md, docs/WORK_LOG.md, README.md and PR description with verified commit/run IDs.
- Do not merge PR #12 or any earlier stacked PR without explicit user instruction.

## Next: PR #13 — Reasoning Integration v0

Purpose: connect existing verified primitives through TaskRuntime without introducing a general LLM or opaque planner.

### Scope
- Add a bounded deterministic orchestration layer that accepts a typed task request, not free-form execution instructions.
- Represent a reasoning plan as a TaskGraph with explicit dependencies and typed operation inputs/outputs.
- Register only existing capabilities: exact arithmetic, single-variable linear equations, propositional logic, Horn deduction and graph path search.
- Method selection must be explicit and inspectable: task kind / declared operation type maps to a registered capability. No model-based classification, hidden APIs or implicit fallback.
- Execute sequentially in v0. Parallel DAG execution remains disabled.
- Persist task transitions, operation records, verification records, provenance and events using the existing SQLiteStore / TaskRuntime / DurableEventBus contracts. First inspect current storage schema and transaction APIs; do not invent a parallel persistence layer.
- Each operation output must be verified before dependent nodes are released.
- Failed verification blocks downstream nodes and records a failed/blocked task state; never silently continue with an unverified result.
- Record input/output hashes, selected capability, algorithm/version, parent artifact IDs, verification status and event sequence.
- Deterministic replay of the same typed request must preserve plan structure and operation selection. UUID/timestamps may differ and must be excluded from semantic determinism comparison.
- Cancellation is cooperative at safe checkpoints. Emergency STOP remains independent.

### Acceptance criteria
1. Typed request schema and strict validation; unknown operation types rejected.
2. Capability registry exposes stable IDs, versions, input/output schemas and verification requirement.
3. Planner builds a DAG with stable node IDs and explicit data dependencies.
4. Sequential executor runs ready nodes only and persists every state transition.
5. No dependent operation runs before all dependency verifications pass.
6. Independent tests cover success, invalid input, unsupported capability, dependency failure, verifier failure, retry/child-task behaviour, cancellation and deterministic plan generation.
7. Versioned benchmark contains fixed end-to-end tasks spanning at least arithmetic, equation, logic, deduction and graph path search.
8. Every completed task has a recoverable trace through TaskRuntime and SQLite; audit data must not remain only in process memory.
9. No TUI, Computer Control, agent self-modification or neural training in PR #13.

## After PR #13

- PR #14: durable audit integration / recovery gaps only if PR #13 reveals missing contracts; avoid duplicating TaskRuntime storage.
- PR #15: streaming TUI event/trace viewer, read-only first.
- Later: capability-scoped Agent Factory and skill integration; isolated candidates, tests, approval and rollback.
- Computer Control stays separate: platform adapters, permission diagnostics and read-only observation conformance before any click/type action.
- Own neural architecture experiments only after the symbolic baseline and benchmark evidence justify a measurable gap.

## Non-negotiable restrictions

- No ready-made LLM, pretrained weights, imported weights, distillation, hidden model APIs, model fallback or imitation learning.
- No Gradient Descent and no training on corpora.
- No parallel task DAG execution until separately decided and benchmarked.
- No Computer Control actions, shell/root escalation or bypass of platform permissions.
- Markdown Skills are untrusted declarative input, never directly executable.
- Preserve STOP as independent from reasoning and runtime.

## Agent handoff

Before work: read AGENTS.md and HANDOFF.md, then PROJECT_STATE.md, DECISIONS.md, this file, WORK_LOG.md and the relevant component specification. Verify actual branch HEAD and PR base/head. PR #12 is stacked on PR #11; neither is part of main. Never branch from main for this stacked task. Do not merge unless the user explicitly instructs. Run the documented commands and record actual outputs; do not claim local validation if only CI ran.
