"""Versioned benchmark runner for ORIGIN's single-variable equation solver.

fractions.Fraction is imported here as a test oracle only. The solver module
itself uses only ORIGIN's exact Rational implementation.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from .equations import (
    EquationLimits,
    EquationSolution,
    EquationSolutionStatus,
    solve_linear_equation,
)


BENCHMARK_FORMAT_VERSION = "1.0.0"
SUPPORTED_CASE_KINDS = {"solve", "invalid_equation", "resource_equation"}


class EquationBenchmarkFormatError(ValueError):
    """Raised when the equation benchmark manifest is invalid."""


@dataclass(frozen=True, slots=True)
class EquationBenchmarkCaseResult:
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
class EquationBenchmarkReport:
    benchmark_id: str
    format_version: str
    suite_version: str
    results: tuple[EquationBenchmarkCaseResult, ...]

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> int:
        return sum(item.passed for item in self.results)

    @property
    def deterministic(self) -> int:
        return sum(item.deterministic for item in self.results)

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
            "cases": [item.to_dict() for item in self.results],
        }


def _fraction_from_record(value: Any, field: str) -> Fraction:
    if not isinstance(value, dict):
        raise EquationBenchmarkFormatError(f"{field} must be an object.")
    numerator = value.get("numerator")
    denominator = value.get("denominator", 1)
    for name, item in (("numerator", numerator), ("denominator", denominator)):
        if isinstance(item, bool) or not isinstance(item, int):
            raise EquationBenchmarkFormatError(f"{field}.{name} must be an integer.")
    if denominator == 0:
        raise EquationBenchmarkFormatError(f"{field}.denominator cannot be zero.")
    return Fraction(numerator, denominator)


def _fraction(value) -> Fraction:
    return Fraction(value.numerator, value.denominator)


def _fraction_text(value: Fraction) -> str:
    return str(value.numerator) if value.denominator == 1 else f"{value.numerator}/{value.denominator}"


def _limits(manifest: dict[str, Any], case: dict[str, Any]) -> EquationLimits:
    values = dict(manifest.get("resource_limits", {}))
    values.update(case.get("limits_override", {}))
    try:
        return EquationLimits(**values)
    except (TypeError, ValueError) as exc:
        raise EquationBenchmarkFormatError(f"invalid resource limits: {exc}") from exc


def _oracle(solution: EquationSolution) -> tuple[EquationSolutionStatus, Fraction | None, bool]:
    left_a = _fraction(solution.parsed.left.coefficient)
    left_b = _fraction(solution.parsed.left.constant)
    right_a = _fraction(solution.parsed.right.coefficient)
    right_b = _fraction(solution.parsed.right.constant)
    coefficient = left_a - right_a
    rhs = right_b - left_b
    if coefficient:
        expected = rhs / coefficient
        if solution.value is None:
            return EquationSolutionStatus.UNIQUE, expected, False
        candidate = _fraction(solution.value)
        passed = (
            solution.status is EquationSolutionStatus.UNIQUE
            and candidate == expected
            and left_a * candidate + left_b == right_a * candidate + right_b
        )
        return EquationSolutionStatus.UNIQUE, expected, passed
    if rhs == 0:
        return (
            EquationSolutionStatus.INFINITE,
            None,
            solution.status is EquationSolutionStatus.INFINITE and solution.value is None,
        )
    return (
        EquationSolutionStatus.NONE,
        None,
        solution.status is EquationSolutionStatus.NONE and solution.value is None,
    )


def load_manifest(path: str | Path) -> dict[str, Any]:
    try:
        manifest = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EquationBenchmarkFormatError(f"cannot read equation manifest: {exc}") from exc
    if not isinstance(manifest, dict):
        raise EquationBenchmarkFormatError("manifest root must be an object.")
    if manifest.get("format_version") != BENCHMARK_FORMAT_VERSION:
        raise EquationBenchmarkFormatError(
            f"unsupported format_version {manifest.get('format_version')!r}; "
            f"expected {BENCHMARK_FORMAT_VERSION}."
        )
    for field in ("benchmark_id", "suite_version"):
        if not isinstance(manifest.get(field), str) or not manifest[field].strip():
            raise EquationBenchmarkFormatError(f"{field} must be a non-empty string.")
    cases = manifest.get("cases")
    if not isinstance(cases, list) or not cases:
        raise EquationBenchmarkFormatError("cases must be a non-empty array.")
    seen: set[str] = set()
    for case in cases:
        if not isinstance(case, dict):
            raise EquationBenchmarkFormatError("every case must be an object.")
        case_id = case.get("case_id")
        if not isinstance(case_id, str) or not case_id.strip() or case_id in seen:
            raise EquationBenchmarkFormatError("case_id values must be unique non-empty strings.")
        seen.add(case_id)
        kind = case.get("kind")
        if kind not in SUPPORTED_CASE_KINDS:
            raise EquationBenchmarkFormatError(f"unsupported case kind {kind!r}.")
        data = case.get("input")
        if not isinstance(data, dict) or not isinstance(data.get("equation"), str):
            raise EquationBenchmarkFormatError(f"{case_id}.input.equation must be a string.")
        if kind == "solve":
            expected = case.get("expected")
            if not isinstance(expected, dict) or expected.get("status") not in {
                item.value for item in EquationSolutionStatus
            }:
                raise EquationBenchmarkFormatError(f"{case_id}.expected.status is invalid.")
            if expected["status"] == EquationSolutionStatus.UNIQUE.value:
                _fraction_from_record(expected.get("value"), f"{case_id}.expected.value")
        elif not isinstance(case.get("expected_error"), str):
            raise EquationBenchmarkFormatError(f"{case_id}.expected_error is required.")
    return manifest


def _run_case(
    manifest: dict[str, Any], case: dict[str, Any]
) -> EquationBenchmarkCaseResult:
    case_id = case["case_id"]
    kind = case["kind"]
    equation = case["input"]["equation"]
    limits = _limits(manifest, case)

    if kind == "solve":
        expected = case["expected"]
        expected_status = EquationSolutionStatus(expected["status"])
        expected_value = (
            _fraction_from_record(expected["value"], f"{case_id}.expected.value")
            if expected_status is EquationSolutionStatus.UNIQUE
            else None
        )
        first = solve_linear_equation(equation, limits=limits)
        second = solve_linear_equation(equation, limits=limits)
        oracle_status, oracle_value, oracle_passed = _oracle(first)
        deterministic = first == second
        value = _fraction(first.value) if first.value is not None else None
        passed = (
            first.status is expected_status
            and value == expected_value
            and oracle_status is expected_status
            and oracle_value == expected_value
            and oracle_passed
        )
        return EquationBenchmarkCaseResult(
            case_id=case_id,
            kind=kind,
            passed=passed,
            deterministic=deterministic,
            expected=(
                f"{expected_status.value}:{_fraction_text(expected_value)}"
                if expected_value is not None
                else expected_status.value
            ),
            actual=(
                f"{first.status.value}:{first.value.canonical}"
                if first.value is not None
                else first.status.value
            ),
            oracle=(
                f"{oracle_status.value}:{_fraction_text(oracle_value)}"
                if oracle_value is not None
                else oracle_status.value
            ),
            metrics=first.metrics.to_dict(),
            error=None,
        )

    expected_error = case["expected_error"]
    errors: list[tuple[str, str]] = []
    for _ in range(2):
        try:
            solve_linear_equation(equation, limits=limits)
        except Exception as exc:  # precise class and repeatability checked below
            errors.append((type(exc).__name__, str(exc)))
        else:
            errors.append(("no error", "no error"))
    deterministic = errors[0] == errors[1]
    passed = errors[0][0] == expected_error and errors[1][0] == expected_error
    return EquationBenchmarkCaseResult(
        case_id=case_id,
        kind=kind,
        passed=passed,
        deterministic=deterministic,
        expected=expected_error,
        actual=errors[0][0],
        oracle="frozen_manifest_expected_error",
        metrics=None,
        error=errors[0][1],
    )


def run_suite(path: str | Path) -> EquationBenchmarkReport:
    manifest = load_manifest(path)
    results = tuple(_run_case(manifest, case) for case in manifest["cases"])
    return EquationBenchmarkReport(
        benchmark_id=manifest["benchmark_id"],
        format_version=manifest["format_version"],
        suite_version=manifest["suite_version"],
        results=results,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the ORIGIN linear equation benchmark.")
    parser.add_argument(
        "--manifest",
        default="benchmarks/equations-v0/manifest.json",
        help="path to a versioned equation benchmark JSON manifest",
    )
    args = parser.parse_args(argv)
    try:
        report = run_suite(args.manifest)
    except EquationBenchmarkFormatError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report.success else 1


if __name__ == "__main__":
    raise SystemExit(main())
