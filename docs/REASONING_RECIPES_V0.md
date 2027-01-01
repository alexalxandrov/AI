# Deterministic Reasoning Recipes v0

## Назначение

`origin.agents.compile_reasoning_recipe` converts an explicit typed request into the existing `ReasoningEngine` declarative request format. The compiler does not execute work, select agents, activate candidates, or grant approval.

`AgentPlanner.propose` accepts the same four task types and constructs a two-agent workflow: executor → independent verifier. Proposal execution remains behind the established explicit approval gate.

## Supported typed task families

| task_type | Required inputs | Executor capability | Independent verifier |
|---|---|---|---|
| `equation` | `equation` string | `math.solve_equation` | `math.verify_equation` |
| `propositional_logic` | `formula` for SAT/tautology; `premises` + `conclusion` for entailment; optional exact `variables` list | `logic.propositional` | `logic.verify_propositional` |
| `horn_deduction` | typed `facts` and `rules` arrays | `logic.horn_deduction` | `logic.verify_horn` |
| `graph_path` | typed `graph`, `source`, `target` | `graph.shortest_path` | `graph.verify_shortest_path` |

For propositional entailment, the compiler lowers premises and conclusion into an implication without changing the logical semantics; every falsifying row in the complete truth table is a counterexample. An optional caller variable list must exactly match the variables parsed from the resulting formula. The recipe tests cover a valid entailment, a concrete counterexample for an invalid consequence, and rejection of malformed or inconsistent variable declarations. The executor produces a typed result artifact. The verifier receives the original inputs, the complete artifact and its output SHA-256. It independently recomputes the answer and returns `verdict`, `checked_output_sha256`, `evidence`, and `method_id`. Coordinator checks the checked hash against the exact executor output, records an independent VerificationRecord, and fails the workflow unless the verdict is `passed`.

Independent methods:
- equation: exact Fraction linear-form reduction and substitution oracle;
- propositional logic: separate recursive Boolean semantics and exhaustive truth-table oracle;
- Horn deduction: independent rule matcher, derivation-chain checks and fixed-point closure;
- graph path: edge certificate checks and independent bounded Bellman-Ford-style relaxation.

## Identity and approval invariants

Executor and verifier must have different agent IDs, candidate IDs, spec hashes and disjoint capability sets. Both immutable candidates are pinned into the plan hash. The verifier step depends on the executor and receives the artifact and its output hash via explicit workflow references.

Planner never creates, approves or activates agents. Missing verifier candidates or a non-independent pair block proposal creation. Recipe verification cannot be disabled. No operation runs until the user explicitly approves the immutable proposal; version drift or changed hashes block execution.

## Deliberate v0 boundaries

- Propositional entailment is compiled to the equivalent implication `(premise1 & ... & premiseN) -> conclusion`; a false truth-table row is a concrete counterexample. Supplied variable lists are checked against the parsed formula and the solver retains the complete bounded truth table.
- Equation domain restrictions are not accepted.
- Horn goals are not separately represented; the capability computes bounded closure and returns its derivation chain.
- The compiler never starts execution. Callers use Planner/Coordinator/STOP/approval flow.
- Computer Control, shell and external side effects are outside recipes.
- JSON contract `additionalProperties: true` is opt-in and remains subject to bounded JSON/byte validation.
