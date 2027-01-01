import json
import tempfile
import unittest
from pathlib import Path

from origin.core.models import OperationStatus, VerificationStatus
from origin.math import (
    DivisionByZeroError,
    EvaluationLimits,
    ExpressionLimitError,
    ExpressionSyntaxError,
    Rational,
    RationalError,
    evaluate_audited,
    evaluate_expression,
    parse_expression,
)
from origin.math.benchmark import (
    BenchmarkFormatError,
    load_manifest,
    run_suite,
)


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
MANIFEST = REPOSITORY_ROOT / "benchmarks" / "math-v0" / "manifest.json"


class RationalTests(unittest.TestCase):
    def test_normalises_sign_and_reduces_fraction(self):
        self.assertEqual(Rational(6, -8), Rational(-3, 4))
        self.assertEqual(Rational(0, -99), Rational(0, 1))

    def test_denominator_is_always_positive(self):
        value = Rational(2, -5)
        self.assertEqual(value.numerator, -2)
        self.assertEqual(value.denominator, 5)

    def test_exact_decimal_conversion_does_not_use_float(self):
        self.assertEqual(Rational.from_decimal_literal("0.1"), Rational(1, 10))
        self.assertEqual(
            Rational.from_decimal_literal("0.1") + Rational.from_decimal_literal("0.2"),
            Rational(3, 10),
        )

    def test_leading_decimal_conversion(self):
        self.assertEqual(Rational.from_decimal_literal(".125"), Rational(1, 8))

    def test_integer_literal_conversion(self):
        self.assertEqual(Rational.from_decimal_literal("00042"), Rational(42, 1))

    def test_add_subtract_multiply_divide(self):
        self.assertEqual(Rational(1, 3) + Rational(1, 6), Rational(1, 2))
        self.assertEqual(Rational(3, 5) - Rational(1, 10), Rational(1, 2))
        self.assertEqual(Rational(-7, 8) * Rational(4, 3), Rational(-7, 6))
        self.assertEqual(Rational(9, 10) / Rational(3, 5), Rational(3, 2))

    def test_integer_coercion(self):
        self.assertEqual(Rational(1, 2) + 1, Rational(3, 2))
        self.assertEqual(2 - Rational(1, 3), Rational(5, 3))
        self.assertEqual(3 * Rational(1, 4), Rational(3, 4))
        self.assertEqual(1 / Rational(2, 3), Rational(3, 2))

    def test_unary_operators(self):
        value = Rational(2, 3)
        self.assertEqual(-value, Rational(-2, 3))
        self.assertEqual(+value, value)

    def test_canonical_representation(self):
        self.assertEqual(Rational(4, 2).canonical, "2")
        self.assertEqual(Rational(-2, 3).canonical, "-2/3")
        self.assertEqual(str(Rational(7)), "7")

    def test_zero_denominator_is_rejected(self):
        with self.assertRaises(RationalError):
            Rational(1, 0)

    def test_division_by_zero_is_rejected(self):
        with self.assertRaises(RationalError):
            Rational(1, 2) / Rational(0)

    def test_boolean_is_not_accepted_as_an_integer(self):
        with self.assertRaises(RationalError):
            Rational(True, 1)
        with self.assertRaises(RationalError):
            Rational(1, False)

    def test_invalid_decimal_literals_are_rejected(self):
        for literal in ("", ".", "1.", "1..2", "1e-3", "１２.３"):
            with self.subTest(literal=literal):
                with self.assertRaises(RationalError):
                    Rational.from_decimal_literal(literal)


class ExpressionParserTests(unittest.TestCase):
    def test_operator_precedence(self):
        self.assertEqual(evaluate_expression("1 + 2 * 3").value, Rational(7))

    def test_parentheses_override_precedence(self):
        self.assertEqual(evaluate_expression("(1 + 2) * 3").value, Rational(9))

    def test_division_is_exact(self):
        self.assertEqual(evaluate_expression("1/3 + 1/6").value, Rational(1, 2))

    def test_decimal_literals_are_exact(self):
        self.assertEqual(evaluate_expression("0.1 + 0.2").value, Rational(3, 10))

    def test_leading_decimal_is_supported(self):
        self.assertEqual(evaluate_expression(".125 + .875").value, Rational(1))

    def test_unary_signs_are_supported(self):
        self.assertEqual(evaluate_expression("--5 + +2").value, Rational(7))

    def test_whitespace_is_ignored_between_tokens(self):
        self.assertEqual(evaluate_expression("  8 / 4 - 1  ").value, Rational(1))

    def test_left_associativity(self):
        self.assertEqual(evaluate_expression("8 / 4 / 2").value, Rational(1))
        self.assertEqual(evaluate_expression("10 - 3 - 2").value, Rational(5))

    def test_resource_metrics_are_deterministic(self):
        first = evaluate_expression("(2 + 3) * 4")
        second = evaluate_expression("(2 + 3) * 4")
        self.assertEqual(first.metrics, second.metrics)
        self.assertEqual(first.value, second.value)
        self.assertEqual(first.metrics.operations, 2)

    def test_empty_expression_is_rejected(self):
        with self.assertRaises(ExpressionSyntaxError):
            evaluate_expression("")

    def test_trailing_operator_is_rejected(self):
        with self.assertRaises(ExpressionSyntaxError):
            evaluate_expression("1 +")

    def test_implicit_multiplication_is_rejected(self):
        with self.assertRaises(ExpressionSyntaxError):
            evaluate_expression("2(3)")

    def test_unclosed_parenthesis_is_rejected(self):
        with self.assertRaises(ExpressionSyntaxError):
            evaluate_expression("(1 + 2")

    def test_empty_parentheses_are_rejected(self):
        with self.assertRaises(ExpressionSyntaxError):
            evaluate_expression("()")

    def test_functions_and_names_are_rejected(self):
        with self.assertRaises(ExpressionSyntaxError):
            evaluate_expression("sqrt(4)")

    def test_python_code_is_not_executed(self):
        expression = "__import__('os').system('echo unsafe')"
        with self.assertRaises(ExpressionSyntaxError):
            evaluate_expression(expression)

    def test_unsupported_power_operator_is_rejected(self):
        with self.assertRaises(ExpressionSyntaxError):
            evaluate_expression("2 ** 3")

    def test_division_by_zero_has_a_specific_error(self):
        with self.assertRaises(DivisionByZeroError):
            evaluate_expression("1 / 0")

    def test_source_length_limit(self):
        limits = EvaluationLimits(max_source_chars=4)
        with self.assertRaises(ExpressionLimitError):
            evaluate_expression("12345", limits=limits)

    def test_token_limit(self):
        limits = EvaluationLimits(max_tokens=3)
        with self.assertRaises(ExpressionLimitError):
            evaluate_expression("1 + 2", limits=limits)

    def test_nesting_limit(self):
        limits = EvaluationLimits(max_nesting=2)
        with self.assertRaises(ExpressionLimitError):
            evaluate_expression("((((1))))", limits=limits)

    def test_ast_depth_limit(self):
        limits = EvaluationLimits(max_ast_depth=2)
        with self.assertRaises(ExpressionLimitError):
            evaluate_expression("1 + 2 + 3", limits=limits)

    def test_operation_limit(self):
        limits = EvaluationLimits(max_operations=2)
        with self.assertRaises(ExpressionLimitError):
            evaluate_expression("1 + 2 + 3 + 4", limits=limits)

    def test_integer_bit_limit(self):
        limits = EvaluationLimits(max_integer_bits=8)
        with self.assertRaises(ExpressionLimitError):
            evaluate_expression("1024", limits=limits)

    def test_parsed_expression_has_input_digest(self):
        parsed = parse_expression("1 + 2")
        self.assertEqual(len(parsed.source_sha256), 64)
        self.assertEqual(parsed.node_count, 3)


class MathAuditTests(unittest.TestCase):
    def test_audit_bundle_links_operation_verification_provenance_and_event(self):
        bundle = evaluate_audited(
            "0.1 + 0.2",
            task_id="math-task-1",
            correlation_id="math-correlation-1",
        )
        self.assertEqual(bundle.result, Rational(3, 10))
        self.assertEqual(bundle.operation.status, OperationStatus.SUCCEEDED)
        self.assertEqual(bundle.verification.status, VerificationStatus.PASSED)
        self.assertTrue(bundle.verification.independent)
        self.assertEqual(bundle.verification.details["same_ast"], True)
        self.assertEqual(
            bundle.operation.verification_ids,
            (bundle.verification.verification_id,),
        )
        self.assertEqual(
            bundle.operation.provenance_ids,
            (bundle.provenance.provenance_id,),
        )
        self.assertEqual(bundle.operation.event_ids, (bundle.event.event_id,))
        self.assertEqual(bundle.event.provenance_ids, (bundle.provenance.provenance_id,))
        self.assertEqual(bundle.event.task_id, "math-task-1")
        self.assertEqual(bundle.event.correlation_id, "math-correlation-1")
        self.assertEqual(bundle.operation.output["canonical"], "3/10")

    def test_audit_requires_a_task_identifier(self):
        with self.assertRaises(ValueError):
            evaluate_audited("1 + 1", task_id=" ")


class BenchmarkTests(unittest.TestCase):
    def test_frozen_manifest_passes_all_cases(self):
        report = run_suite(MANIFEST)
        self.assertGreaterEqual(report.total, 25)
        self.assertEqual(report.passed, report.total, report.to_dict())
        self.assertEqual(report.deterministic, report.total)
        self.assertTrue(report.success)

    def test_manifest_declares_a_supported_version(self):
        manifest = load_manifest(MANIFEST)
        self.assertEqual(manifest["format_version"], "1.0.0")

    def test_unknown_manifest_version_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(
                json.dumps({
                    "format_version": "99.0.0",
                    "benchmark_id": "test",
                    "suite_version": "0.0.1",
                    "cases": [],
                }),
                encoding="utf-8",
            )
            with self.assertRaises(BenchmarkFormatError):
                load_manifest(path)

    def test_duplicate_case_ids_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            base = {
                "format_version": "1.0.0",
                "benchmark_id": "test",
                "suite_version": "0.0.1",
                "cases": [
                    {"case_id": "same", "kind": "expression",
                     "input": {"expression": "1"}, "expected": {"numerator": 1}},
                    {"case_id": "same", "kind": "expression",
                     "input": {"expression": "2"}, "expected": {"numerator": 2}},
                ],
            }
            path.write_text(json.dumps(base), encoding="utf-8")
            with self.assertRaises(BenchmarkFormatError):
                load_manifest(path)


if __name__ == "__main__":
    unittest.main()
