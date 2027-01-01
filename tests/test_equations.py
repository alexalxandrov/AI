import json
import tempfile
import unittest
from pathlib import Path

from origin.core.models import OperationStatus, VerificationStatus
from origin.math import (
    AuditedEquationSolution,
    EquationAuditError,
    EquationDivisionByZeroError,
    EquationLimitError,
    EquationLimits,
    EquationSolutionStatus,
    EquationSyntaxError,
    EquationVariableMismatchError,
    Rational,
    solve_equation_audited,
    solve_linear_equation,
    parse_linear_equation,
)
from origin.math.equation_benchmark import (
    EquationBenchmarkFormatError,
    load_manifest,
    run_suite,
)


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
MANIFEST = REPOSITORY_ROOT / "benchmarks" / "equations-v0" / "manifest.json"


class LinearEquationParsingTests(unittest.TestCase):
    def test_parses_canonical_linear_forms(self):
        parsed = parse_linear_equation("2*x + 3 = 7")
        self.assertEqual(parsed.variable, "x")
        self.assertEqual(parsed.left, type(parsed.left)(Rational(2), Rational(3)))
        self.assertEqual(parsed.right, type(parsed.right)(Rational(0), Rational(7)))
        self.assertEqual(parsed.term_count, 3)

    def test_parses_fractional_coefficient(self):
        parsed = parse_linear_equation("1/2*x + 1/3 = 5/6")
        self.assertEqual(parsed.left.coefficient, Rational(1, 2))
        self.assertEqual(parsed.left.constant, Rational(1, 3))
        self.assertEqual(parsed.right.constant, Rational(5, 6))

    def test_parses_variable_division_by_constant(self):
        parsed = parse_linear_equation("x/2 + 1 = 4")
        self.assertEqual(parsed.left.coefficient, Rational(1, 2))

    def test_parses_exact_decimal_coefficients(self):
        parsed = parse_linear_equation("0.25*x + .125 = 1")
        self.assertEqual(parsed.left.coefficient, Rational(1, 4))
        self.assertEqual(parsed.left.constant, Rational(1, 8))

    def test_parses_negative_and_unary_plus_terms(self):
        parsed = parse_linear_equation("-2*x + 4 = +1")
        self.assertEqual(parsed.left.coefficient, Rational(-2))
        self.assertEqual(parsed.left.constant, Rational(4))
        self.assertEqual(parsed.right.constant, Rational(1))

    def test_parses_multiple_terms_on_both_sides(self):
        parsed = parse_linear_equation("x + 2 - 1 = 3*x - 4")
        self.assertEqual(parsed.left.coefficient, Rational(1))
        self.assertEqual(parsed.left.constant, Rational(1))
        self.assertEqual(parsed.right.coefficient, Rational(3))
        self.assertEqual(parsed.right.constant, Rational(-4))

    def test_supports_one_ascii_letter_as_variable(self):
        self.assertEqual(parse_linear_equation("3*t = 9").variable, "t")

    def test_records_input_hash(self):
        parsed = parse_linear_equation("x + 1 = 2")
        self.assertEqual(len(parsed.source_sha256), 64)

    def test_rejects_empty_equation(self):
        with self.assertRaises(EquationSyntaxError):
            parse_linear_equation("")

    def test_rejects_missing_equals(self):
        with self.assertRaises(EquationSyntaxError):
            parse_linear_equation("2*x + 3")

    def test_rejects_multiple_equals(self):
        with self.assertRaises(EquationSyntaxError):
            parse_linear_equation("x = 2 = 3")

    def test_rejects_empty_sides(self):
        for equation in ("= x", "x =", "x + = 2"):
            with self.subTest(equation=equation):
                with self.assertRaises(EquationSyntaxError):
                    parse_linear_equation(equation)

    def test_rejects_multiple_variables(self):
        with self.assertRaises(EquationVariableMismatchError):
            parse_linear_equation("x + y = 3")

    def test_rejects_multi_character_variable_name(self):
        with self.assertRaises(EquationSyntaxError):
            parse_linear_equation("xx = 2")

    def test_rejects_equation_without_variable(self):
        with self.assertRaises(EquationSyntaxError):
            parse_linear_equation("2 = 2")

    def test_rejects_implicit_multiplication(self):
        with self.assertRaises(EquationSyntaxError):
            parse_linear_equation("2x = 6")

    def test_rejects_products_of_variables(self):
        for equation in ("x*x = 4", "2*x*y = 4", "x*2 = 4"):
            with self.subTest(equation=equation):
                with self.assertRaises(EquationSyntaxError):
                    parse_linear_equation(equation)

    def test_rejects_division_by_variable(self):
        with self.assertRaises(EquationSyntaxError):
            parse_linear_equation("1/x = 2")

    def test_rejects_parentheses(self):
        with self.assertRaises(EquationSyntaxError):
            parse_linear_equation("(x + 1) = 2")

    def test_rejects_powers_and_unsupported_symbols(self):
        with self.assertRaises(EquationSyntaxError):
            parse_linear_equation("x^2 = 4")

    def test_zero_denominator_is_typed_error(self):
        for equation in ("x/0 = 1", "1/0*x = 2"):
            with self.subTest(equation=equation):
                with self.assertRaises(EquationDivisionByZeroError):
                    parse_linear_equation(equation)


class LinearEquationSolverTests(unittest.TestCase):
    def test_solves_basic_equation(self):
        result = solve_linear_equation("2*x + 3 = 7")
        self.assertEqual(result.status, EquationSolutionStatus.UNIQUE)
        self.assertEqual(result.value, Rational(2))

    def test_moves_variables_from_both_sides(self):
        result = solve_linear_equation("3*x + 2 = x + 8")
        self.assertEqual(result.value, Rational(3))
        self.assertEqual(result.reduced_coefficient, Rational(2))
        self.assertEqual(result.reduced_rhs, Rational(6))

    def test_solves_negative_coefficient(self):
        self.assertEqual(solve_linear_equation("-2*x + 4 = 0").value, Rational(2))

    def test_solves_negative_result(self):
        self.assertEqual(solve_linear_equation("3*x + 1 = 0").value, Rational(-1, 3))

    def test_solves_fraction_coefficients_exactly(self):
        self.assertEqual(
            solve_linear_equation("1/2*x + 1/3 = 5/6").value,
            Rational(1),
        )

    def test_solves_decimal_coefficients_exactly(self):
        self.assertEqual(
            solve_linear_equation("0.25*x = 1/2").value,
            Rational(2),
        )

    def test_solves_variable_divided_by_constant(self):
        self.assertEqual(solve_linear_equation("x/2 + 1 = 4").value, Rational(6))

    def test_solves_equations_with_constants_on_left(self):
        self.assertEqual(solve_linear_equation("4 = x + 1").value, Rational(3))

    def test_solves_arbitrary_single_letter_variable(self):
        result = solve_linear_equation("3*t = 9")
        self.assertEqual(result.parsed.variable, "t")
        self.assertEqual(result.value, Rational(3))

    def test_identifies_infinite_solutions(self):
        result = solve_linear_equation("2*x + 1 = 2*x + 1")
        self.assertEqual(result.status, EquationSolutionStatus.INFINITE)
        self.assertIsNone(result.value)

    def test_identifies_no_solution(self):
        result = solve_linear_equation("2*x + 1 = 2*x + 3")
        self.assertEqual(result.status, EquationSolutionStatus.NONE)
        self.assertIsNone(result.value)

    def test_zero_coefficient_identity(self):
        result = solve_linear_equation("0*x + 1 = 1")
        self.assertEqual(result.status, EquationSolutionStatus.INFINITE)

    def test_zero_coefficient_contradiction(self):
        result = solve_linear_equation("0*x + 1 = 2")
        self.assertEqual(result.status, EquationSolutionStatus.NONE)

    def test_returns_explicit_transformation_steps(self):
        result = solve_linear_equation("2*x + 3 = 7")
        self.assertEqual(
            [step.step_id for step in result.steps],
            ["normalise-left", "normalise-right", "move-terms", "divide-coefficient"],
        )
        self.assertEqual(result.steps[-1].value, Rational(2))

    def test_non_unique_results_have_classification_steps(self):
        infinite = solve_linear_equation("x + 1 = x + 1")
        none = solve_linear_equation("x + 1 = x + 2")
        self.assertEqual(infinite.steps[-1].step_id, "identity")
        self.assertEqual(none.steps[-1].step_id, "contradiction")

    def test_metrics_are_deterministic(self):
        first = solve_linear_equation("1/2*x + 1/3 = 5/6")
        second = solve_linear_equation("1/2*x + 1/3 = 5/6")
        self.assertEqual(first.metrics, second.metrics)
        self.assertEqual(first.to_dict(), second.to_dict())

    def test_resource_limit_source_length(self):
        limits = EquationLimits(max_source_chars=4)
        with self.assertRaises(EquationLimitError):
            solve_linear_equation("12345*x = 1", limits=limits)

    def test_resource_limit_tokens(self):
        limits = EquationLimits(max_tokens=5)
        with self.assertRaises(EquationLimitError):
            solve_linear_equation("2*x + 1 = 3", limits=limits)

    def test_resource_limit_terms(self):
        limits = EquationLimits(max_terms=2)
        with self.assertRaises(EquationLimitError):
            solve_linear_equation("x + 1 + 2 = 3", limits=limits)

    def test_resource_limit_integer_bits(self):
        limits = EquationLimits(max_integer_bits=8)
        with self.assertRaises(EquationLimitError):
            solve_linear_equation("300*x = 1", limits=limits)


class EquationAuditTests(unittest.TestCase):
    def test_audited_unique_solution_has_independent_substitution_verification(self):
        bundle = solve_equation_audited(
            "2*x + 3 = 7",
            task_id="equation-task-1",
            correlation_id="equation-correlation-1",
        )
        self.assertIsInstance(bundle, AuditedEquationSolution)
        self.assertEqual(bundle.solution.value, Rational(2))
        self.assertEqual(bundle.operation.status, OperationStatus.SUCCEEDED)
        self.assertEqual(bundle.verification.status, VerificationStatus.PASSED)
        self.assertTrue(bundle.verification.independent)
        self.assertTrue(bundle.verification.details["oracle"]["substitution_passed"])
        self.assertEqual(bundle.operation.verification_ids, (bundle.verification.verification_id,))
        self.assertEqual(bundle.operation.provenance_ids, (bundle.provenance.provenance_id,))
        self.assertEqual(bundle.operation.event_ids, (bundle.event.event_id,))
        self.assertEqual(bundle.event.provenance_ids, (bundle.provenance.provenance_id,))
        self.assertEqual(bundle.event.task_id, "equation-task-1")
        self.assertEqual(bundle.event.correlation_id, "equation-correlation-1")

    def test_audited_no_solution_case_is_verified(self):
        bundle = solve_equation_audited("x + 1 = x + 2", task_id="equation-none")
        self.assertEqual(bundle.solution.status, EquationSolutionStatus.NONE)
        self.assertEqual(bundle.verification.status, VerificationStatus.PASSED)
        self.assertFalse(bundle.verification.details["oracle"]["substitution_applicable"])
        self.assertIsNone(bundle.verification.details["oracle"]["substitution_passed"])

    def test_audited_infinite_solution_case_is_verified(self):
        bundle = solve_equation_audited("x + 1 = x + 1", task_id="equation-infinite")
        self.assertEqual(bundle.solution.status, EquationSolutionStatus.INFINITE)
        self.assertEqual(bundle.verification.status, VerificationStatus.PASSED)
        self.assertFalse(bundle.verification.details["oracle"]["substitution_applicable"])
        self.assertIsNone(bundle.verification.details["oracle"]["substitution_passed"])

    def test_audit_requires_task_id(self):
        with self.assertRaises(ValueError):
            solve_equation_audited("x = 1", task_id=" ")


class EquationBenchmarkTests(unittest.TestCase):
    def test_frozen_manifest_passes_all_cases(self):
        report = run_suite(MANIFEST)
        self.assertGreaterEqual(report.total, 30)
        self.assertEqual(report.passed, report.total, report.to_dict())
        self.assertEqual(report.deterministic, report.total)
        self.assertTrue(report.success)

    def test_manifest_declares_expected_version(self):
        manifest = load_manifest(MANIFEST)
        self.assertEqual(manifest["format_version"], "1.0.0")

    def test_unknown_format_version_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(
                json.dumps({
                    "format_version": "8.0.0",
                    "benchmark_id": "test",
                    "suite_version": "0.0.1",
                    "cases": [],
                }),
                encoding="utf-8",
            )
            with self.assertRaises(EquationBenchmarkFormatError):
                load_manifest(path)

    def test_duplicate_case_ids_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            manifest = {
                "format_version": "1.0.0",
                "benchmark_id": "test",
                "suite_version": "0.0.1",
                "cases": [
                    {"case_id": "same", "kind": "solve",
                     "input": {"equation": "x=1"},
                     "expected": {"status": "unique", "value": {"numerator": 1}}},
                    {"case_id": "same", "kind": "solve",
                     "input": {"equation": "x=2"},
                     "expected": {"status": "unique", "value": {"numerator": 2}}},
                ],
            }
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(EquationBenchmarkFormatError):
                load_manifest(path)


if __name__ == "__main__":
    unittest.main()
