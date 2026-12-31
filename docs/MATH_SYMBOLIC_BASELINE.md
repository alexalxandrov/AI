# Mathematical/Symbolic Baseline v0

Status: first implementation slice implemented in PR #8; CI run 53047650522 passed on Python 3.11–3.14 (153 tests).
This document describes the bounded scope that exists in this slice, not a
claim that the complete mathematical/symbolic roadmap is finished.

## Implemented in this slice

- Canonical exact rational arithmetic in origin/math/rational.py.
- A hand-written recursive-descent parser in origin/math/parser.py.
- Frozen benchmark format 1.0.0 and suite 0.1.0 in benchmarks/math-v0.
- Frozen expected outputs/errors and repeatability checks.
- Independent arithmetic verification using Python's standard-library
  fractions.Fraction in the audit/benchmark layer. The engine itself does not
  use Fraction or floating-point arithmetic.
- Audit bundle creation for OperationRecord, VerificationRecord,
  ProvenanceRecord, and EventRecord.
- Resource limits for source length, token count, parenthesis/unary nesting,
  AST size/depth, operation count, and intermediate integer bit length.

The audit function returns linked records. It does not write them to SQLite or
dispatch them through DurableEventBus yet; this integration belongs to the
next application-service step and must preserve TaskRuntime transaction rules.

## Arithmetic contract

A Rational has an integer numerator and non-zero integer denominator. It is
normalised by the greatest common divisor, zero is represented as 0/1, and the
denominator is always positive. Decimal literals are converted directly into
integer fractions; binary floats are never used.

Supported operators are addition, subtraction, multiplication, division,
unary plus, and unary minus. Multiplication and division are explicit; there
is no implicit multiplication. Division by zero is a typed evaluation error.

## Expression grammar

    expression := term (("+" | "-") term)*
    term       := unary (("*" | "/") unary)*
    unary      := ("+" | "-")* primary
    primary    := NUMBER | "(" expression ")"

NUMBER is an ASCII integer or finite decimal literal. Exponents, variables,
function calls, attributes, indexing, strings, comparisons, power operators,
and Python syntax are unsupported. The parser never calls eval or exec.

## Initial resource limits

| Limit | Default |
|---|---:|
| Source length | 4,096 characters |
| Tokens | 2,048 |
| Parenthesis/unary nesting | 128 |
| AST nodes | 2,048 |
| AST depth | 256 |
| Arithmetic operations | 1,024 |
| Intermediate numerator/denominator size | 4,096 bits |

These are deterministic rejection limits, not a hard real-time or memory
sandbox. Wall-clock timing and memory are not measured by this first suite.

## Benchmark format and oracle

Each manifest contains benchmark_id, format_version, suite_version,
resource_limits, and a non-empty list of cases. A case has a unique case_id,
kind, input, and either a frozen expected rational or expected error class.
Supported kinds are rational_operation, expression, invalid_expression, and
resource_expression.

The benchmark checks:
- correctness against frozen manifest expectations;
- rational-operation correctness against fractions.Fraction;
- repeatability of output and deterministic counters;
- expected rejection of malformed/unsupported expressions;
- expected enforcement of declared resource limits.

Expression audit verification evaluates the parsed AST again using
fractions.Fraction. This is an independent arithmetic implementation over the
same parsed tree; it does not independently validate the parser itself.
Frozen expression expectations in the manifest provide a separate fixture
oracle for the initial cases.

## Run

From the repository root:

    python -m origin.math.benchmark --manifest benchmarks/math-v0/manifest.json
    python -m unittest discover -s tests -v

The benchmark exits with code 0 only when every case passes and is repeatable.
A suite update that changes cases or expected values must increment
suite_version and explain the change. Never edit expected values simply to
silence a regression.

## Not implemented yet

- Simple equation solving is implemented as a separate module in PR #9; see docs/SIMPLE_EQUATIONS_V0.md.
- Propositional logic.
- Explicit-rule deduction.
- Graph path search.
- SQLite persistence/TaskRuntime integration for math audit bundles.
- main.py command integration and TUI event streaming.
- Wall-clock/memory benchmark harness.

Those are subsequent, separately testable slices. No ready-made LLM, model
weights, Gradient Descent, corpus training, or external model API is used.
