"""Versioned, deterministic benchmark runner for ORIGIN's exact math v0.

The runner uses fractions.Fraction only as an independent oracle. It is not
imported by the production arithmetic or parser modules.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from .parser import (
    DivisionByZeroError,
    EvaluationLimits,
    ExpressionLimitError,
    ExpressionSyntaxError,
    evaluate_expression,
)
from .rational import Rational


BENCHMARK_FORMAT_VERSION = "1.0.0"
SUPPORTED_CASE_KINDS = {
    "rational_operation",
    "expression",
    "invalid_expression",
    "resource_expression",
}


class BenchmarkFormatError(ValueError):
    """Raised when a benchmark manifest violates its versioned format."""


@dataclass(frozen=True, slots=True)
class BenchmarkCaseResult:
    case_id: str
    kind: str
    passed: bool
    deterministic: bool
    expected: str
    actual: str
    oracle: str
    metrics: dict[str, int] | None
    error: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "kind": self.kind,
            "passed": self.passed,
            "deterministic": self.deterministic,
            "expected": self.expected,
            "actual": self.actual,
            "oracle": self.oracle,
            "metrics": self.metrics,
            "error": self.error,
        }


@dataclass(frozen=True, slots=True)
class BenchmarkReport:
    benchmark_id: str
    format_version: str
    suite_version: str
    results: tuple[BenchmarkCaseResult, ...]

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> int:
        return sum(result.passed for result in self.results)

    @property
    def deterministic(self) -> int:
        return sum(result.deterministic for result in self.results)

    @property
    def success(self) -> bool:
        return self.total > 0 and self.passed == self.total and self.deterministic == self.total

    def to_dict(self) -> dict[str, Any]:
        return {
            "benchmark_id": self.benchmark_id,
            "format_version": self.format_version,
            "suite_version": self.suite_version,
            "summary": {
                "passed": self.passed,
                "total": self.total,
                "correctness_rate": self.passed / self.total if self.total else 0.0,
                "deterministic": self.deterministic,
                "success": self.success,
                "timing_measured": False,
                "memory_measured": False,
            },
            "cases": [result.to_dict() for result in self.results],
        }


def _fraction_from_record(value: Any, field: str) -> Fraction:
    if not isinstance(value, dict):
        raise BenchmarkFormatError(f"{field} must be an object.")
    numerator = value.get("numerator")
    denominator = value.get("denominator", 1)
    for name, item in (("numerator", numerator), ("denominator", denominator)):
        if isinstance(item, bool) or not isinstance(item, int):
            raise BenchmarkFormatError(f"{field}.{name} must be an integer.")
    if denominator == 0:
        raise BenchmarkFormatError(f"{field}.denominator cannot be zero.")
    return Fraction(numerator, denominator)


def _fraction_text(value: Fraction) -> str:
    return str(value.numerator) if value.denominator == 1 else f"{value.numerator}/{value.denominator}"


def _rational_operation(operator: str, left: Rational, right: Rational) -> Rational:
    if operator == "+":
        return left + right
    if operator == "-":
        return left - right
    if operator == "*":
        return left * right
    if operator == "/":
        if right.numerator == 0:
            raise DivisionByZeroError("division by zero.")
        return left / right
    raise BenchmarkFormatError(f"unsupported rational operator {operator!r}.")


def _oracle_operation(operator: str, left: Fraction, right: Fraction) -> Fraction:
    if operator == "+":
        return left + right
    if operator == "-":
        return left - right
    if operator == "*":
        return left * right
    if operator == "/":
        if right == 0:
            raise ZeroDivisionError("oracle division by zero")
        return left / right
    raise BenchmarkFormatError(f"unsupported oracle operator {operator!r}.")


def _limits(manifest: dict[str, Any], case: dict[str, Any]) -> EvaluationLimits:
    values = dict(manifest.get("resource_limits", {}))
    values.update(case.get("limits_override", {}))
    try:
        return EvaluationLimits(**values)
    except (TypeError, ValueError) as exc:
        raise BenchmarkFormatError(f"invalid resource limits: {exc}") from exc


def _case_result(
    case_id: str,
    kind: str,
    passed: bool,
    deterministic: bool,
    expected: str,
    actual: str,
    oracle: str,
    metrics: dict[str, int] | None = None,
    error: str | None = None,
) -> BenchmarkCaseResult:
    return BenchmarkCaseResult(
        case_id, kind, passed, deterministic, expected, actual, oracle, metrics, error
    )


def _run_case(manifest: dict[str, Any], case: dict[str, Any]) -> BenchmarkCaseResult:
    case_id = case["case_id"]
    kind = case["kind"]

    if kind == "rational_operation":
        data = case["input"]
        operator = data["operator"]
        left_value = _fraction_from_record(data["left"], "input.left")
        right_value = _fraction_from_record(data["right"], "input.right")
        left = Rational(left_value.numerator, left_value.denominator)
        right = Rational(right_value.numerator, right_value.denominator)
        expected = _fraction_from_record(case["expected"], "expected")
        oracle = _oracle_operation(operator, left_value, right_value)
        first = _rational_operation(operator, left, right)
        second = _rational_operation(operator, left, right)
        actual = Fraction(first.numerator, first.denominator)
        deterministic = first == second
        passed = actual == expected and actual == oracle
        return _case_result(
            case_id, kind, passed, deterministic, _fraction_text(expected),
            first.canonical, _fraction_text(oracle),
        )

    if kind == "expression":
        expression = case["input"]["expression"]
        expected = _fraction_from_record(case["expected"], "expected")
        limits = _limits(manifest, case)
        first = evaluate_expression(expression, limits=limits)
        second = evaluate_expression(expression, limits=limits)
        actual = Fraction(first.value.numerator, first.value.denominator)
        deterministic = (
            first.value == second.value and first.metrics == second.metrics
        )
        passed = actual == expected
        return _case_result(
            case_id, kind, passed, deterministic, _fraction_text(expected),
            first.value.canonical, "frozen_manifest_expected_value",
            first.metrics.to_dict(),
        )

    if kind in {"invalid_expression", "resource_expression"}:
        expression = case["input"]["expression"]
        limits = _limits(manifest, case)
        expected_error = case["expected_error"]
        messages: list[str] = []
        types: list[str] = []
        for _ in range(2):
            try:
                evaluate_expression(expression, limits=limits)
            except Exception as exc:  # the exact type is checked immediately below
                messages.append(str(exc))
                types.append(type(exc).__name__)
            else:
                messages.append("no error")
                types.append("no error")
        deterministic = types[0] == types[1] and messages[0] == messages[1]
        passed = types[0] == expected_error and types[1] == expected_error
        return _case_result(
            case_id, kind, passed, deterministic, expected_error, types[0],
            "frozen_manifest_expected_error", error=messages[0],
        )

    raise BenchmarkFormatError(f"unsupported case kind {kind!r}.")


def load_manifest(path: str | Path) -> dict[str, Any]:
    manifest_path = Path(path)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BenchmarkFormatError(f"cannot read benchmark manifest: {exc}") from exc
    if not isinstance(manifest, dict):
        raise BenchmarkFormatError("manifest root must be an object.")
    if manifest.get("format_version") != BENCHMARK_FORMAT_VERSION:
        raise BenchmarkFormatError(
            f"unsupported format_version {manifest.get('format_version')!r}; "
            f"expected {BENCHMARK_FORMAT_VERSION}."
        )
    for name in ("benchmark_id", "suite_version"):
        if not isinstance(manifest.get(name), str) or not manifest[name].strip():
            raise BenchmarkFormatError(f"{name} must be a non-empty string.")
    cases = manifest.get("cases")
    if not isinstance(cases, list) or not cases:
        raise BenchmarkFormatError("cases must be a non-empty array.")
    seen: set[str] = set()
    for case in cases:
        if not isinstance(case, dict):
            raise BenchmarkFormatError("every case must be an object.")
        case_id = case.get("case_id")
        kind = case.get("kind")
        if not isinstance(case_id, str) or not case_id.strip() or case_id in seen:
            raise BenchmarkFormatError("case_id values must be unique non-empty strings.")
        seen.add(case_id)
        if kind not in SUPPORTED_CASE_KINDS:
            raise BenchmarkFormatError(f"unsupported case kind {kind!r}.")
        if not isinstance(case.get("input"), dict):
            raise BenchmarkFormatError(f"{case_id}.input must be an object.")
        if kind in {"expression", "invalid_expression", "resource_expression"}:
            if not isinstance(case["input"].get("expression"), str):
                raise BenchmarkFormatError(f"{case_id}.input.expression must be a string.")
        if kind in {"invalid_expression", "resource_expression"}:
            if not isinstance(case.get("expected_error"), str):
                raise BenchmarkFormatError(f"{case_id}.expected_error is required.")
        if kind in {"rational_operation", "expression"} and "expected" not in case:
            raise BenchmarkFormatError(f"{case_id}.expected is required.")
    return manifest


def run_suite(path: str | Path) -> BenchmarkReport:
    manifest = load_manifest(path)
    results = tuple(_run_case(manifest, case) for case in manifest["cases"])
    return BenchmarkReport(
        benchmark_id=manifest["benchmark_id"],
        format_version=manifest["format_version"],
        suite_version=manifest["suite_version"],
        results=results,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the ORIGIN exact math v0 benchmark.")
    parser.add_argument(
        "--manifest",
        default="benchmarks/math-v0/manifest.json",
        help="path to a versioned benchmark JSON manifest",
    )
    args = parser.parse_args(argv)
    try:
        report = run_suite(args.manifest)
    except BenchmarkFormatError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report.success else 1


if __name__ == "__main__":
    raise SystemExit(main())
