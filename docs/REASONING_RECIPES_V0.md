# Deterministic Reasoning Recipe Compiler v0

`origin.agents.compile_reasoning_recipe` converts an explicit typed request into the existing `ReasoningEngine` declarative request format. It is a deterministic compiler only: it does not execute tasks, select agents, activate candidates, or grant approval.

## Supported typed task families

| task_type | Required inputs | Existing capability |
|---|---|---|
| `equation` | `equation` string | `math.solve_equation` |
| `propositional_logic` | `formula`, optional `question` (`satisfiable` or `tautology`) | `logic.propositional` |
| `horn_deduction` | typed `facts` and `rules` arrays | `logic.horn_deduction` |
| `graph_path` | typed `graph`, `source`, `target` | `graph.shortest_path` |

The compiled DAG contains one deterministic reasoning operation. Existing capability implementations call their independent audited solver paths. The compiler validates the resulting request with `validate_request` before returning it.

## Deliberate v0 boundaries

- Propositional entailment and caller-supplied variable lists are not yet supported by this adapter; only satisfiability and tautology questions are accepted.
- Equation domain restrictions are not accepted yet. The current linear-equation capability does not expose a domain-restriction contract, so the compiler must not imply that such restrictions were checked.
- The recipe compiler is not yet wired into `AgentPlanner.propose`. Agent selection, immutable pins, multi-agent verifier steps, explicit approval, and live Russian workflow events remain a separate integration step.
- The compiler never starts execution. Callers must use the established Planner/Coordinator/STOP/approval flow.

All four families are bounded by their existing capability validators and resource limits. This adapter additionally caps the serialized recipe at 16 KiB, graph size at 4096 nodes / 16384 edges, Horn input at 4096 facts / 256 rules, and source strings according to the underlying capability contracts.
