# ORIGIN Mathematical/Symbolic Baseline v0

The manifest is a frozen, versioned set of deterministic cases. Do not change
an expected value to make a failing implementation pass. Any case change
requires a suite-version increment and a short rationale in the change log.

Run from the repository root:

    python -m origin.math.benchmark --manifest benchmarks/math-v0/manifest.json

The suite currently covers exact rational operations, arithmetic expression
precedence, parentheses, unary signs, decimal exactness, malformed input,
unsupported constructs, division by zero, and deterministic resource limits.

The independent arithmetic oracle is Python's standard-library
fractions.Fraction, used by the benchmark/audit layer only. ORIGIN's engine
uses its own Rational implementation. Expression cases also have frozen
expected outputs in the manifest; invalid and limit cases have frozen expected
error classes.

The initial suite measures correctness, repeatability, token/AST/operation
counts, and maximum intermediate integer bit length. It does not claim wall
clock performance or memory measurements. Equations, propositional logic,
explicit-rule deduction, and graph path search are later benchmark stages.
