# Simple Equations v0

Status: implemented in PR #9; CI run 53048705246 passed on Python 3.11–3.14 (202 tests).

This module solves a deliberately bounded class of equations over exact
rational numbers. It is separate from the arithmetic expression parser.

## Supported equation class

Every accepted side is reduced to a linear form:

    coefficient * variable + constant

The complete equation contains exactly one variable symbol (one ASCII letter)
and exactly one equals sign.

Grammar:

    equation := side "=" side
    side     := [sign] term (("+" | "-") term)*
    sign     := "+" | "-"
    term     := NUMBER ["*" VARIABLE] | VARIABLE ["/" NUMBER]

NUMBER is an ASCII integer or finite decimal literal. A numeric fraction is
written as NUMBER "/" NUMBER. A variable divided by a numeric constant is
also supported, for example x/2. Multiplication of a coefficient by a
variable must be explicit: 2*x, not 2x.

The grammar intentionally excludes parentheses, powers, products of
variables, variable denominators, implicit multiplication, and multiple
variables. It does not call eval, exec, the expression parser, or a Python
expression interpreter.

## Exact reduction

The parser converts the left and right sides to:

    left  = aL*x + bL
    right = aR*x + bR

The solver records the reduction:

    (aL - aR)*x = bR - bL

All coefficients and constants use origin.math.Rational. Decimal literals are
converted into exact integer fractions; no binary floating-point arithmetic
is used.

Classification:

- If aL - aR is non-zero, there is one solution:
  x = (bR - bL) / (aL - aR).
- If the coefficient is zero and the right side is zero, every value is a
  solution (infinite).
- If the coefficient is zero and the right side is non-zero, there is no
  solution (none).

The result carries explicit transformation steps and deterministic metrics.

## Independent verification and provenance

solve_equation_audited() returns an audit bundle containing OperationRecord,
VerificationRecord, ProvenanceRecord, and EventRecord. The verifier uses a
separate fractions.Fraction implementation to recompute the reduced equation
and, for a unique solution, substitute the result into both original sides.

The independent field is a declared property of the verifier path; it does
not constitute a formal proof of the entire software implementation. The
audit bundle is returned to the caller and is not yet persisted to SQLite or
published through DurableEventBus.

## Resource limits

Default deterministic limits:

| Limit | Default |
|---|---:|
| Source length | 2,048 characters |
| Tokens | 512 |
| Terms across both sides | 128 |
| Integer bit length | 4,096 bits |

These are bounded-input and arithmetic-size safeguards, not a hard real-time
or memory sandbox. Timing and peak memory are not measured in this benchmark.

## Benchmark

Manifest: benchmarks/equations-v0/manifest.json.

Format version: 1.0.0. Suite version: 0.1.0.

The fixed suite includes unique, negative, fractional and decimal solutions;
unknowns on both sides; identity and contradiction cases; invalid/nonlinear
syntax; zero denominators; multiple variables; and resource-limit rejection.
Each case runs twice to verify deterministic result and counters.

Run:

    python -m origin.math.equation_benchmark --manifest benchmarks/equations-v0/manifest.json
    python -m unittest discover -s tests -v

fractions.Fraction is used only in the independent verification/benchmark
path. The solver itself uses the project's Rational arithmetic.

## Not implemented

- Multi-variable systems.
- Quadratic or higher-degree equations.
- General symbolic simplification.
- Parentheses or arbitrary algebraic expressions inside equations.
- Persistent storage and DurableEventBus delivery of equation audit bundles.
- main.py command integration or TUI streaming.
