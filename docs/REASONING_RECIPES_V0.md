# Deterministic Reasoning Recipes v0

## Назначение

origin.agents.compile_reasoning_recipe converts an explicit typed request into the existing ReasoningEngine declarative request format. The compiler does not execute work, select agents, activate candidates or grant approval.

AgentPlanner.propose accepts four task families and constructs an executor → independent verifier workflow. Proposal execution remains behind the existing explicit approval gate.

## Поддерживаемые task families

| task_type | Required inputs | Executor capability | Independent verifier |
|---|---|---|---|
| equation | equation string and optional declared variables/domain | math.solve_equation | math.verify_equation |
| propositional_logic | formula + question, or premises + conclusion for entailment | logic.propositional | logic.verify_propositional |
| horn_deduction | typed facts, rules and optional ground goals | logic.horn_deduction | logic.verify_horn |
| graph_path | typed graph, source, target and optional constraints | graph.shortest_path | graph.verify_shortest_path |

For propositional entailment, the compiler lowers premises and conclusion into an equivalent implication. The complete bounded truth table retains counterexamples. Equation domain restrictions, declared variables and excluded values are checked by the recipe oracle. Horn goal queries expose proof chains. Graph recipes apply blocked-node and cost constraints around the shortest-path solver.

## Independent verification and workflow invariants

Executor and verifier must have different agent IDs, candidate IDs, spec hashes and disjoint capability sets. Both immutable candidates are pinned into the plan hash. The verifier receives the original typed input, complete artifact and exact output SHA-256. Coordinator checks the verdict, checked hash, evidence and method ID, and records an independent VerificationRecord. Only passed confirms the output. Failed or inconclusive blocks downstream execution and cannot be presented as a verified result.

Planner never creates, approves or activates agents. Missing verifier candidates or a non-independent pair block proposal creation. Recipe verification cannot be disabled. No operation runs until the user explicitly approves the immutable proposal; version drift or changed hashes block execution.

## Durable algorithmic branch evidence

Branch records are created only from actual algorithm events. They are children of the existing verification branch, carry executor operation/execution provenance, and store append-only bounded JSON evidence through HypothesisManager.record_branch_evidence. Status transitions happen only after the independent workflow verifier returns a verdict.

### Propositional truth table

- Up to 256 real variable assignments become child branches.
- After verifier passed, true rows become supported, false rows become rejected. False rows in tautology/entailment questions are explicit counterexamples.
- Assignments beyond the branch cap are represented by one explicit inconclusive trace-limit branch. Omitted assignments are not represented as evaluated rows.

### Graph frontier decisions

The graph solver records real frontier actions:
- queued: candidate route was inserted into the frontier;
- pruned: a finalized route to the node was no worse than the candidate;
- stale: a popped frontier entry had already been superseded by a no-worse finalized route.

Each record contains the candidate walk, edge IDs and cost, optional incumbent route and cost, the decision reason, and a contiguous sequence number. The independent graph auditor checks both walks against the supplied graph, recalculates edge costs, verifies the local route comparison, and checks the final shortest path with its independent bounded relaxation oracle.

After verifier passed, queued records become supported branches; pruned and stale records become pruned branches.

### Horn rule-match alternatives

For every actual premise/fact comparison, the matcher records the round, rule, premise index, typed premise and candidate fact, bindings before/after, match flag and exact mismatch class (predicate_mismatch, arity_mismatch, constant_mismatch, variable_conflict or matched). The independent Horn verifier reconstructs deterministic forward-chaining rounds with a separate reference unifier and compares the exact recorded prefix and omitted count.

After verifier passed, successful matches become supported branches; unsuccessful premise/fact comparisons become pruned branches.

### Shared trace bounds and failure semantics

- At most 128 detailed records per graph or Horn trace.
- At most 4 KiB per serialized record and 64 KiB across the retained trace.
- Recording stops at the first record/aggregate limit; the solver continues counting actual decisions and exposes total_count and omitted_count.
- Omitted decisions produce one explicit inconclusive trace-limit branch.
- If the independent verifier returns failed or inconclusive, all materialized algorithmic decision branches remain/become inconclusive. A later replay can only follow legal lifecycle transitions.
- TUI renders evidence kind, Russian decision/reason labels and evidence ID from durable events; it does not infer unrecorded internal reasoning.

## Deliberate boundaries

- No synthetic branch records are created for equation solving unless the equation algorithm later exposes genuine alternatives.
- A queued graph route is evidence of a real frontier insertion, not a claim that it belongs to the final shortest path.
- A failed Horn match is a local rule/premise alternative, not a claim that the fact itself is globally false.
- Computer Control, shell access and external side effects remain outside reasoning recipes.
- All recipe inputs, runtime operations, branch traces and evidence remain bounded; malformed evidence fails closed.
