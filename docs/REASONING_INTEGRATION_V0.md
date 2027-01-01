# Reasoning Integration v0

Status: implemented in PR #13; PR CI run 53119464541 passed on Python 3.11–3.14 (310 tests).

## Purpose

Connect the existing exact arithmetic, linear-equation, propositional-logic, positive-Horn deduction and graph-path primitives through one typed, deterministic, sequential executor.

This is a bounded symbolic reasoning loop, not a general natural-language intelligence system and not an LLM wrapper.

## Russian interface and real streaming

The primary interaction language is Russian. Root entry point remains \`main.py\`.

Commands:

- \`python main.py capabilities\` — list the closed capability registry.
- \`python main.py reason request.json\` — execute a typed plan.
- \`python main.py trace <task_id>\` — inspect the durable event, operation and verification trace.
- In TUI: \`возможности\`, \`выполнить request.json\`, \`trace\`, \`статус\`.

The executor streams only real persisted events, with monotonically increasing SQLite sequence numbers: task accepted, graph saved, task started, operation started, operation completed/failed/blocked, and task completed. It does not invent private thoughts or claim to expose hidden chain-of-thought. It shows inputs' hashes, selected capability/version, actual outcomes and verification status.

Natural-language task understanding is not claimed in v0. Free-form Russian text is not silently converted into executable instructions. The user supplies a strict typed JSON plan; Russian descriptions and stream messages remain the UI contract.

## Request schema

Top-level fields:
- \`operations\`: required array, 1–64 items.
- \`request_id\`: optional stable user label.
- \`title\`: optional Russian task title.

Each operation:
- \`node_id\`: required unique identifier.
- \`capability\`: required registered capability ID.
- \`arguments\`: required typed JSON object.
- \`depends_on\`: optional array of node IDs.

Unknown fields, capabilities, missing dependencies, duplicate IDs and cycles are rejected before durable task creation. The complete static argument shape is validated before task creation wherever references are not needed.

Supported capabilities:

| Capability | Required arguments |
|---|---|
| \`math.evaluate\` | \`expression\` |
| \`math.solve_equation\` | \`equation\` |
| \`logic.propositional\` | \`formula\` |
| \`logic.horn_deduction\` | \`facts\`, \`rules\` |
| \`graph.shortest_path\` | \`graph\`, \`source\`, \`target\` |

References between nodes use an explicit object such as:

\`\`\`json
{"$ref": "previous_node", "path": ["path", 1]}
\`\`\`

Every referenced node must also appear in \`depends_on\`. The referenced operation must have completed and passed independent verification before its output is made available.

Example:

\`\`\`json
{
  "title": "Проверка цепочки вычислений",
  "operations": [
    {
      "node_id": "first",
      "capability": "graph.shortest_path",
      "arguments": {
        "graph": {
          "nodes": ["a", "b"],
          "edges": [{"edge_id": "ab", "source": "a", "target": "b"}],
          "directed": true
        },
        "source": "a",
        "target": "b"
      }
    },
    {
      "node_id": "second",
      "capability": "graph.shortest_path",
      "depends_on": ["first"],
      "arguments": {
        "graph": {
          "nodes": ["b", "c"],
          "edges": [{"edge_id": "bc", "source": "b", "target": "c"}],
          "directed": true
        },
        "source": {"$ref": "first", "path": ["path", 1]},
        "target": "c"
      }
    }
  ]
}
\`\`\`

## Planning and execution

1. Validate the complete typed request and its DAG.
2. Derive stable task, correlation and graph IDs from the canonical request hash.
3. Persist TaskEnvelope, input provenance and task.received through TaskRuntime.
4. Persist TaskGraph and graph provenance through TaskRuntime.
5. Transition the task to RUNNING.
6. Traverse the DAG in deterministic topological order; one operation at a time.
7. Resolve explicit references only from already completed dependencies.
8. Dispatch by exact capability ID to the closed registry.
9. Each solver performs its own independent verification.
10. Persist VerificationRecord, ProvenanceRecord, OperationRecord and EventRecord in SQLite/DurableEventBus.
11. Only after verification passes, release the output to dependent nodes.
12. Finish SUCCEEDED only if every operation succeeded; otherwise finish FAILED and persist BLOCKED records for remaining nodes.

No parallel execution is enabled. A failed or unverified node blocks all later work in this v0 executor. A failed task is terminal; retries must use TaskRuntime's child-task policy and are not silently replayed in place.

## Persistence and provenance

Uses existing schema v2 and existing TaskRuntime / SQLiteStore / DurableEventBus. No duplicate persistence subsystem or schema migration is introduced.

Each successful operation persists:
- capability ID and version;
- algorithm name;
- canonical input and result hashes;
- typed arguments and output;
- operation status and metrics;
- verification ID and independent verifier evidence;
- provenance record, with parent provenance IDs for dependencies;
- durable event with SQLite sequence.

Storage provides task-scoped operation and verification listing. Full task event and graph history remains available through existing TaskRuntime APIs.

## Benchmark

Manifest: \`benchmarks/reasoning-integration-v0/manifest.json\`.

Format 1.0.0 / suite 0.1.0 includes:
- one end-to-end case spanning all five capabilities;
- one multi-node dependency/reference case.

Each case is executed twice in fresh in-memory SQLite databases. Semantic task ID, operation selection, output hashes and verified results must match. UUIDs and timestamps are excluded from semantic determinism.

## Non-goals

No general natural-language parser, LLM, model API, model weights, learning, Gradient Descent, parallel DAG execution, dynamic capability loading, arbitrary Python execution, agent self-modification, Computer Control or shell access.

## Operational commands

\`\`\`bash
python -m unittest discover -s tests -v
python -m origin.core.reasoning_benchmark --manifest benchmarks/reasoning-integration-v0/manifest.json
python main.py setup
python main.py doctor
python main.py capabilities
python main.py reason benchmarks/reasoning-integration-v0/example-request.json
\`\`\`
