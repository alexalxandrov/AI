"""Versioned benchmark runner for ORIGIN propositional-logic v0."""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .logic import (
    FormulaClassification,
    LogicError,
    LogicLimitError,
    LogicLimits,
    LogicSyntaxError,
    solve_propositional_logic,
)
from .logic_audit import verify_logic_result


BENCHMARK_FORMAT_VERSION = "1.0.0"
SUPPORTED_CASE_KINDS = {"solve", "invalid_formula", "resource_formula"}
ERROR_TYPES = {
    "LogicError": LogicError,
    "LogicSyntaxError": LogicSyntaxError,
    "LogicLimitError": LogicLimitError,
}


class LogicBenchmarkFormatError(ValueError):
    """Raised when a propositional-logic benchmark manifest is invalid."""


@dataclass(frozen=True, slots=True)
class LogicBenchmarkCaseResult:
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
class LogicBenchmarkReport:
    benchmark_id: str
    format_version: str
    suite_version: str
    results: tuple[LogicBenchmarkCaseResult, ...]

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> int:
        return sum(1 for item in self.results if item.passed)

    @property
    def deterministic(self) -> int:
        return sum(1 for item in self.results if item.deterministic)

    @property
    def success(self) -> bool:
        return (
            self.total > 0
            and self.passed == self.total
            and self.deterministic == self.total
        )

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


def _limits(manifest: dict[str, Any], case: dict[str, Any]) -> LogicLimits:
    values = dict(manifest.get("resource_limits", {}))
    values.update(case.get("limits_override", {}))
    try:
        return LogicLimits(**values)
    except (TypeError, ValueError) as exc:
        raise LogicBenchmarkFormatError(f"invalid resource limits: {exc}") from exc


def load_manifest(path: str | Path) -> dict[str, Any]:
    try:
        manifest = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LogicBenchmarkFormatError(
            f"cannot read propositional-logic manifest: {exc}"
        ) from exc

    if not isinstance(manifest, dict):
        raise LogicBenchmarkFormatError("manifest root must be an object.")
    if manifest.get("format_version") != BENCHMARK_FORMAT_VERSION:
        raise LogicBenchmarkFormatError(
            f"unsupported format_version {manifest.get('format_version')!r}; "
            f"expected {BENCHMARK_FORMAT_VERSION}."
        )
    for field in ("benchmark_id", "suite_version"):
        if not isinstance(manifest.get(field), str) or not manifest[field].strip():
            raise LogicBenchmarkFormatError(f"{field} must be a non-empty string.")

    cases = manifest.get("cases")
    if not isinstance(cases, list) or not cases:
        raise LogicBenchmarkFormatError("cases must be a non-empty array.")
    seen: set[str] = set()
    for case in cases:
        if not isinstance(case, dict):
            raise LogicBenchmarkFormatError("every case must be an object.")
        case_id = case.get("case_id")
        if not isinstance(case_id, str) or not case_id.strip() or case_id in seen:
            raise LogicBenchmarkFormatError(
                "case_id values must be unique non-empty strings."
            )
        seen.add(case_id)
        kind = case.get("kind")
        if kind not in SUPPORTED_CASE_KINDS:
            raise LogicBenchmarkFormatError(f"unsupported case kind {kind!r}.")
        data = case.get("input")
        if not isinstance(data, dict) or not isinstance(data.get("formula"), str):
            raise LogicBenchmarkFormatError(
                f"{case_id}.input.formula must be a string."
            )
        if kind == "solve":
            expected = case.get("expected")
            if (
                not isinstance(expected, dict)
                or expected.get("classification")
                not in {item.value for item in FormulaClassification}
                or isinstance(expected.get("satisfying_assignments"), bool)
                or not isinstance(expected.get("satisfying_assignments"), int)
                or expected["satisfying_assignments"] < 0
                or not isinstance(expected.get("tautology"), bool)
            ):
                raise LogicBenchmarkFormatError(
                    f"{case_id}.expected must contain classification, "
                    "satisfying_assignments, and tautology."
                )
        elif case.get("expected_error") not in ERROR_TYPES:
            raise LogicBenchmarkFormatError(
                f"{case_id}.expected_error must name a supported Logic error."
            )
        _limits(manifest, case)
    return manifest


def _run_case(
    manifest: dict[str, Any], case: dict[str, Any]
) -> LogicBenchmarkCaseResult:
    case_id = case["case_id"]
    kind = case["kind"]
    formula = case["input"]["formula"]
    limits = _limits(manifest, case)

    if kind == "solve":
        expected = case["expected"]
        first = solve_propositional_logic(formula, limits=limits)
        second = solve_propositional_logic(formula, limits=limits)
        oracle = verify_logic_result(first)
        expected_text = (
            f"{expected['classification']}:"
            f"{expected['satisfying_assignments']}:"
            f"tautology={expected['tautology']}"
        )
        actual_text = (
            f"{first.classification.value}:{first.satisfying_count}:"
            f"tautology={first.is_tautology}"
        )
        oracle_text = (
            f"{oracle['oracle_classification']}:"
            f"{oracle['oracle_satisfying_assignments']}:"
            f"tautology={oracle['oracle_tautology']}"
        )
        passed = (
            first.classification.value == expected["classification"]
            and first.satisfying_count == expected["satisfying_assignments"]
            and first.is_tautology is expected["tautology"]
            and bool(oracle["passed"])
            and oracle["oracle_classification"] == expected["classification"]
            and oracle["oracle_satisfying_assignments"]
            == expected["satisfying_assignments"]
        )
        return LogicBenchmarkCaseResult(
            case_id=case_id,
            kind=kind,
            passed=passed,
            deterministic=first == second,
            expected=expected_text,
            actual=actual_text,
            oracle=oracle_text,
            metrics=first.metrics.to_dict(),
            error=None,
        )

    expected_error = case["expected_error"]
    caught: list[str | None] = []
    messages: list[str | None] = []
    for _ in range(2):
        try:
            solve_propositional_logic(formula, limits=limits)
        except LogicError as exc:
            caught.append(type(exc).__name__)
            messages.append(str(exc))
        else:
            caught.append(None)
            messages.append(None)
    actual_error = caught[0]
    deterministic = caught[0] == caught[1] and messages[0] == messages[1]
    return LogicBenchmarkCaseResult(
        case_id=case_id,
        kind=kind,
        passed=actual_error == expected_error and deterministic,
        deterministic=deterministic,
        expected=expected_error,
        actual=actual_error or "no_error",
        oracle="not_applicable",
        metrics=None,
        error=messages[0],
    )


def run_suite(manifest: dict[str, Any]) -> LogicBenchmarkReport:
    """Run all fixed cases twice and compare outputs and independent oracle."""
    results = tuple(_run_case(manifest, case) for case in manifest["cases"])
    return LogicBenchmarkReport(
        benchmark_id=manifest["benchmark_id"],
        format_version=manifest["format_version"],
        suite_version=manifest["suite_version"],
        results=results,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the ORIGIN propositional-logic benchmark."
    )
    parser.add_argument("--manifest", required=True, help="Path to a versioned JSON manifest.")
    arguments = parser.parse_args(argv)
    try:
        report = run_suite(load_manifest(arguments.manifest))
    except LogicBenchmarkFormatError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    return 0 if report.success else 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "LogicBenchmarkCaseResult",
    "LogicBenchmarkFormatError",
    "LogicBenchmarkReport",
    "load_manifest",
    "run_suite",
]
