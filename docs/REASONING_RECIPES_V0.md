# Deterministic Reasoning Recipes v0

## Назначение

origin.agents.compile_reasoning_recipe converts an explicit typed request into the existing ReasoningEngine declarative request format. The compiler does not execute work, select agents, activate candidates, or grant approval.

The same four typed recipes are accepted by AgentPlanner.propose. Planner compiles the request, selects a compatible active agent for the exact capability, pins its immutable candidate/version/spec hash, and creates a durable proposal. Execution still requires the normal explicit approval flow.

## Supported typed task families

| task_type | Required inputs | Existing capability |
|---|---|---|
| equation | equation string | math.solve_equation |
| propositional_logic | formula, optional question (satisfiable or tautology) | logic.propositional |
| horn_deduction | typed facts and rules arrays | logic.horn_deduction |
| graph_path | typed graph, source, target | graph.shortest_path |

The compiled DAG contains one deterministic reasoning operation. The existing capability implementation invokes an independent audited solver path:
- equation: exact linear-form reduction and Fraction substitution/classification oracle;
- propositional logic: separate recursive Boolean semantics and exhaustive truth-table oracle;
- Horn deduction: independent rule matcher, derivation-chain checks and fixed-point closure check;
- graph path: edge certificate checks and independent bounded Bellman-Ford-style relaxation.

The audit is part of the capability execution path: a disagreement raises an execution error and does not return a successful operation result. Planner recipes cannot set requires_verification=false.

## Planner integration status and boundary

Planner now accepts all four typed task types, compiles each recipe and routes it to an active agent declaring the corresponding capability. Candidate selection remains deterministic and checks contracts before proposal creation. The plan hash includes the immutable agent pins. No work is executed before explicit approval.

For these four recipes, this increment uses the independent audit already embedded in each reasoning capability. It does **not yet** add four separate verifier-agent steps to the Coordinator DAG. The legacy math.evaluate flow continues to use its separate math.verify_rational agent and Coordinator verifier gate. The separate verifier-agent handoffs for equation, propositional logic, Horn deduction and graph search remain outstanding.

## Deliberate v0 boundaries

- Propositional entailment and caller-supplied variable lists are not supported; only satisfiability and tautology classification are accepted.
- Equation domain restrictions are not accepted. The current linear-equation capability has no domain-restriction contract, so Planner does not claim that restrictions were checked.
- Horn goals are not separately represented in the input contract yet; the capability computes the bounded closure and returns its derivation chain.
- The recipe compiler never starts execution. Callers must use the established Planner/Coordinator/STOP/approval flow.
- Search, logic and deduction remain bounded by their existing capability validators and resource limits. The compiler additionally caps the serialized recipe at 16 KiB, graph size at 4096 nodes / 16384 edges, Horn input at 4096 facts / 256 rules, and source strings according to underlying capability contracts.
