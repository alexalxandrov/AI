# Explicit Rule Deduction v0

Status: implemented in PR #11; push run 53051445689 and PR runs 53051450896 / 53051452027 passed on Python 3.11–3.14 (281 tests).

## Purpose

This milestone adds a deterministic forward-chaining engine over typed facts and positive Horn rules. It is the first ORIGIN component that derives new symbolic facts through multi-step inference. It does not interpret natural language or execute user-supplied code.

## Typed knowledge representation

A fact is a ground atom:

```python
Atom("parent", ("alice", "bob"))
```

A rule is a non-empty list of premises and one conclusion:

```python
Rule(
    "r_parent_is_ancestor",
    (Atom("parent", ("?x", "?y")),),
    Atom("ancestor", ("?x", "?y")),
)
```

Identifiers are case-sensitive ASCII names of up to 64 characters. Variables begin with `?`; all other terms are constants. There are no function terms, nested terms, executable expressions, or free-form rule strings.

Supported rules are positive, range-restricted Horn clauses:
- Every premise is a positive atom.
- Every rule has at least one premise.
- Every variable in the conclusion must occur in a premise.
- Input facts must be ground.
- One predicate has one arity throughout the program.
- Duplicate initial facts and duplicate rule IDs are rejected.
- One ground fact may satisfy multiple premises when unification allows it; v0 has no inequality or distinct-fact constraint.

The v0 does not support negation, disjunction in rule heads, existential variables, constraints, or default assumptions.

## Forward-chaining semantics

The engine repeatedly applies all rules to a snapshot of the facts known at the beginning of a round. Rule IDs and facts are sorted into canonical order. Candidate conclusions are deduplicated, then inserted in canonical order at the end of the round.

This round-based policy makes derivation ordering reproducible and ensures that a derived fact in round N can only be used as a premise in round N+1. Repeated conclusions are stored once. Positive cycles terminate by set semantics: an already-known atom is never added again.

The complete input program is also bounded by atom arity and total term count. These checks happen before rule matching; deterministic metrics report the program atom count, total term count and maximum observed arity.

The result contains:
- canonical input fact records;
- every new derived fact;
- one derivation step per derived fact;
- the rule ID and variable bindings used;
- ordered IDs of the premise facts;
- the derived fact ID;
- round number and deterministic counters.

A query that is absent after the engine reaches closure is **not derived from this fact/rule set**. It is not a proof of real-world falsity. A resource-limit exception is not a negative answer: the closure was not established.

## Default resource limits

| Limit | Default |
|---|---:|
| Final facts, including input facts | 4,096 |
| Rules | 256 |
| Premises per rule | 16 |
| Atom arity | 16 terms |
| Total terms in the complete input program | 65,536 |
| Forward-chaining rounds | 128 |
| Atom match attempts | 65,536 |
| Successful rule applications | 32,768 |
| Derivation steps | 4,096 |

All configured values must be positive integers. Crossing a budget raises `DeductionLimitError`; the engine never returns a partial closure as a complete result.

## Independent verification and audit

`origin/math/deduction_audit.py` does not call the production matcher or forward-chaining function. It:
1. replays each listed rule application by independently matching the cited premise facts;
2. checks the exact variable bindings and grounded conclusion;
3. checks that every cited premise existed before the derivation step;
4. checks that every final fact has exactly one input or derivation origin;
5. independently checks fixed-point closure by testing every rule against the final fact set.

A successful audit returns linked `OperationRecord`, `VerificationRecord`, `ProvenanceRecord`, and `EventRecord` values. They are currently returned in memory; SQLite and DurableEventBus persistence are not yet connected.

## Versioned benchmark

The frozen suite is `benchmarks/deduction-v0/manifest.json`, format `1.0.0`, suite `0.1.0`. It contains 33 cases:
- positive derivation and multi-round closure;
- negative queries where no rule match exists;
- repeated variables, constants, joins, duplicate conclusions and cycles;
- invalid Horn programs;
- resource-limit cases.

Every benchmark case is run twice. Successful query cases are also passed through the independent derivation and closure verifier.

Run:

```sh
python -m origin.math.deduction_benchmark --manifest benchmarks/deduction-v0/manifest.json
```

The benchmark tests correctness, closure and determinism. It does not measure timing or memory.

## Scope boundary

Included:
- typed Atom and Rule records;
- positive range-restricted Horn clauses;
- bounded, deterministic, round-based forward chaining;
- set semantics and cycle termination;
- complete derivation trace and stable fact identifiers;
- independent step verifier and fixed-point closure checker;
- versioned benchmark and unit tests.

Not included:
- natural-language understanding or automatic fact extraction;
- first-order logic with functions or quantifiers;
- negation-as-failure, disjunction, constraints, defeasible rules or uncertainty;
- SAT/SMT, theorem proving, planning, search heuristics, or probabilistic inference;
- learning, LLMs, external model APIs, or training;
- TaskRuntime, TUI, SQLite/DurableEventBus integration.

The next milestone is Graph Path Search v0. After that, the symbolic solvers, deduction and graph search can be integrated behind TaskRuntime as an initial bounded reasoning loop.
