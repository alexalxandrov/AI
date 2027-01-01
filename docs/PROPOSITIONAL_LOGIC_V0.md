# Propositional Logic v0

Status: implemented in PR #10; push run 53050169289 and PR run 53050187258 passed on Python 3.11–3.14 (240 tests).

## Purpose

This milestone adds a deterministic, bounded propositional-logic evaluator. It is a symbolic baseline component, not a natural-language reasoner and not a learned model.

## Formula grammar

Atoms are case-sensitive ASCII identifiers matching `[A-Za-z][A-Za-z0-9_]*`. A formula must contain at least one atom. There are no Boolean constants or implicit operators.

| Operator | Meaning | Precedence |
|---|---|---:|
| `!` | NOT | 1 (highest) |
| `&` | AND | 2 |
| `^` | exclusive OR (XOR) | 3 |
| `|` | OR | 4 |
| `->` | implication | 5 |
| `<->` | biconditional | 6 (lowest) |

Unary NOT is prefix. AND, XOR, OR and biconditional associate left-to-right. Implication associates right-to-left. Parentheses override precedence.

Examples:
- `A & !B`
- `(A -> B) <-> (!B -> !A)`
- `A -> B -> C` means `A -> (B -> C)`.

The parser accepts only these symbols, identifiers, parentheses, and whitespace. It does not evaluate Python, call functions, or interpret natural-language input.

## Evaluation and classification

The parser builds an immutable AST. The solver sorts variable names lexicographically and enumerates every assignment in a stable order, with `False` before `True`. The complete truth table is returned.

- **SAT** means at least one assignment makes the formula true.
- **UNSAT** means no assignment makes the formula true.
- A separate `tautology` property is true only when every assignment is true.
- A separate `contradiction` property is true only when every assignment is false.

SAT alone does not imply tautology. The result includes all rows, satisfying assignments, source SHA-256, and deterministic resource metrics.

## Default resource limits

| Limit | Default |
|---|---:|
| Source characters | 4,096 |
| Tokens, including EOF | 2,048 |
| Parenthesis / unary NOT nesting | 128 |
| AST nodes | 2,048 |
| AST depth | 256 |
| Distinct variables | 12 |
| Truth-table rows | 4,096 |
| AST node evaluations | 262,144 |

Limits are configurable per call but must be positive integers. The truth-table row bound is checked before enumeration. Exceeding any resource bound raises `LogicLimitError`; malformed syntax raises `LogicSyntaxError`.

## Audit and benchmark

`origin/math/logic_audit.py` independently recomputes each truth-table row using a separate reference evaluator over the parsed AST. It verifies the full row sequence, SAT/UNSAT classification, tautology and contradiction flags, then returns linked `OperationRecord`, `VerificationRecord`, `ProvenanceRecord`, and `EventRecord` objects.

The independent checker shares the parser's AST; this version does not provide a second parser or a formal proof of parser correctness. Audit records are returned in memory and are not yet persisted to SQLite or published through DurableEventBus.

The fixed benchmark is `benchmarks/propositional-logic-v0/manifest.json`, format `1.0.0`, suite `0.1.0`. It contains positive, negative, resource-limit, precedence, associativity, SAT, UNSAT and tautology cases. Each case is executed twice to check deterministic output/error behavior.

Run it with:

```sh
python -m origin.math.logic_benchmark --manifest benchmarks/propositional-logic-v0/manifest.json
```

The benchmark measures correctness and determinism only. It does not claim timing, memory, general reasoning, proof discovery, natural-language understanding, or model training.

## Scope boundary

Included:
- bounded tokenizer and recursive-descent parser;
- immutable AST and deterministic variable ordering;
- exhaustive truth-table evaluation;
- SAT/UNSAT and tautology/contradiction classification;
- independent semantic checker and in-memory audit bundle;
- versioned fixed benchmark and unit tests.

Not included:
- first-order or predicate logic;
- quantifiers, equality, arithmetic predicates, modal logic;
- SAT solving via DPLL/CDCL or symbolic simplification;
- proof search, natural-language translation, rule learning, LLMs, or training;
- SQLite/DurableEventBus persistence or TUI integration.

The next milestone is Explicit Rule Deduction v0, which must represent facts and inference rules as explicit data, produce a traceable derivation, enforce bounded execution, and use an independent verifier and fixed benchmark.
