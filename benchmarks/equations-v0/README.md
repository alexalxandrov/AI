# ORIGIN Equations Benchmark v0

The manifest is a frozen, versioned set of deterministic single-variable
linear-equation cases.

Run from the repository root:

    python -m origin.math.equation_benchmark --manifest benchmarks/equations-v0/manifest.json

Expected classifications and rational results are frozen in the manifest.
The benchmark also verifies outcomes with Python's standard-library
fractions.Fraction implementation and checks substitution for unique results.
Each valid case is run twice; invalid/resource cases are also executed twice
and compared for deterministic error type and message.

The suite covers unique solutions, negative and fractional coefficients,
decimal literals, the variable on both sides, infinitely many solutions,
contradictions, unsupported nonlinear syntax, multiple variables, division by
zero, and deterministic resource limits.

The solver does not use fractions.Fraction, floating point, eval, exec, or a
ready-made symbolic algebra package.
