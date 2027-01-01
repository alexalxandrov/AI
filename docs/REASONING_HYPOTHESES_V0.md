# Durable Hypotheses and Reasoning Branches v0

## Purpose

This component gives ORIGIN explicit, durable data structures for hypotheses and alternative reasoning branches. It is an operational record of work, not a transcript of hidden model thoughts.

## API

Use the existing task runtime and durable event store:

```python
manager = HypothesisManager(task_runtime, on_event=renderer.render)
hypothesis = manager.propose(
    task_id,
    "Путь из A в C существует",
    rationale="Проверить по списку рёбер.",
)
hypothesis = manager.transition_hypothesis(
    task_id, hypothesis.hypothesis_id, "testing",
    reason="Запущена проверка графа.",
)
branch = manager.fork_branch(
    task_id, hypothesis.hypothesis_id,
    title="Путь через B",
    condition="Рёбра A→B и B→C существуют.",
)
branch = manager.transition_branch(
    task_id, branch.branch_id, "running",
    reason="Проверяются оба ребра.",
)
```

Current API:
- `propose` / `list_hypotheses` / `transition_hypothesis`;
- `fork_branch` / `list_branches` / `transition_branch`;
- `record_branch_evidence` appends bounded JSON evidence with its own evidence ID and provenance lineage. Repeating identical evidence is idempotent.

## Durability and audit

The source of truth is the append-only event log in the existing SQLite-backed `DurableEventBus`. Current state is reconstructed by replaying creation and transition events in durable sequence order. Every event carries a provenance record. State transitions link to the preceding provenance records, preserving lineage.

No second database, event bus, task runtime or storage schema was introduced. `TaskRuntime.get_trace` includes event-linked provenance and its ancestors.

## Lifecycle

Hypothesis:
- `proposed → testing | rejected | inconclusive`
- `testing → supported | rejected | inconclusive`
- `inconclusive → testing | rejected | superseded`
- `supported | rejected → superseded`

Branch:
- `open → running | blocked | pruned | cancelled`
- `running → supported | rejected | inconclusive | blocked | pruned | cancelled`
- `blocked → open | pruned | cancelled`
- `inconclusive → running | pruned | superseded | cancelled`
- `supported | rejected → superseded`

Terminal states cannot be reopened except the explicitly permitted `blocked → open` and `inconclusive → running` transitions.

A branch must reference a hypothesis in the same task. A nested branch must reference a parent branch belonging to the same task and hypothesis. Rejected or superseded hypotheses cannot spawn branches.

## Russian stream

Events:
- `reasoning.hypothesis_created`;
- `reasoning.hypothesis_status_changed`;
- `reasoning.branch_created`;
- `reasoning.branch_status_changed`;
- `reasoning.branch_evidence_recorded`.

Branch evidence is append-only and is never itself a verifier verdict. A branch remains running until the independent workflow verifier returns `passed`; failed/inconclusive verification leaves its status inconclusive.

The renderer displays the durable event sequence, hypothesis/branch ID, statement or condition, status and recorded reason. The callback is presentation-only; callback failure does not invalidate a persisted event.

## Deliberate boundary

This is the first durable primitive/API increment. Existing recipe executors and AgentPlanner do not yet generate or consume hypotheses and branches automatically. They must be connected only where a deterministic mechanism actually creates an alternative, with the originating operation, condition, evidence and provenance recorded. Never create decorative or speculative branches to make the stream look busy.

No hidden chain-of-thought, synthetic progress, external LLM, pretrained weights, shell execution or Computer Control is introduced.
