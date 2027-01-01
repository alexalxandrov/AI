"""Versioned benchmark runner for bounded explicit Horn deduction."""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .deduction import (
    Atom,
    DeductionError,
    DeductionLimitError,
    DeductionLimits,
    DeductionSyntaxError,
    Rule,
    deduce,
)
from .deduction_audit import verify_deduction_result


BENCHMARK_FORMAT_VERSION = "1.0.0"
SUPPORTED_CASE_KINDS = {"derive", "not_derive", "invalid_program", "resource_program"}
SUPPORTED_ERRORS = {
    "DeductionError": DeductionError,
    "DeductionSyntaxError": DeductionSyntaxError,
    "DeductionLimitError": DeductionLimitError,
}


class DeductionBenchmarkFormatError(ValueError):
    """Raised when the Horn-deduction benchmark manifest is invalid."""


@dataclass(frozen=True, slots=True)
class DeductionBenchmarkCaseResult:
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
class DeductionBenchmarkReport:
    benchmark_id: str
    format_version: str
    suite_version: str
    results: tuple[DeductionBenchmarkCaseResult, ...]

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


def _limits(manifest: dict[str, Any], case: dict[str, Any]) -> DeductionLimits:
    values = dict(manifest.get("resource_limits", {}))
    values.update(case.get("limits_override", {}))
    try:
        return DeductionLimits(**values)
    except (TypeError, ValueError) as exc:
        raise DeductionBenchmarkFormatError(f"invalid resource limits: {exc}") from exc


def _atom_from_dict(value: Any, label: str) -> Atom:
    if not isinstance(value, dict):
        raise DeductionSyntaxError(f"{label} must be an object.")
    unknown = set(value) - {"predicate", "arguments"}
    if unknown:
        raise DeductionSyntaxError(f"{label} contains unknown fields.")
    predicate = value.get("predicate")
    arguments = value.get("arguments", [])
    if not isinstance(predicate, str) or not isinstance(arguments, list):
        raise DeductionSyntaxError(f"{label} requires string predicate and array arguments.")
    return Atom(predicate, tuple(arguments))


def _program_from_case(case: dict[str, Any]) -> tuple[tuple[Atom, ...], tuple[Rule, ...]]:
    data = case["input"]
    facts_data = data.get("facts", [])
    rules_data = data.get("rules", [])
    if not isinstance(facts_data, list) or not isinstance(rules_data, list):
        raise DeductionSyntaxError("input facts and rules must be arrays.")
    facts = tuple(
        _atom_from_dict(item, f"input.facts[{index}]")
        for index, item in enumerate(facts_data)
    )
    rules: list[Rule] = []
    for index, item in enumerate(rules_data):
        if not isinstance(item, dict) or set(item) != {"rule_id", "premises", "conclusion"}:
            raise DeductionSyntaxError(
                f"input.rules[{index}] must contain rule_id, premises, and conclusion."
            )
        if not isinstance(item["premises"], list):
            raise DeductionSyntaxError(f"input.rules[{index}].premises must be an array.")
        premises = tuple(
            _atom_from_dict(atom, f"input.rules[{index}].premises[{premise_index}]")
            for premise_index, atom in enumerate(item["premises"])
        )
        conclusion = _atom_from_dict(item["conclusion"], f"input.rules[{index}].conclusion")
        rules.append(Rule(item["rule_id"], premises, conclusion))
    return facts, tuple(rules)


def load_manifest(path: str | Path) -> dict[str, Any]:
    try:
        manifest = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DeductionBenchmarkFormatError(
            f"cannot read deduction manifest: {exc}"
        ) from exc
    if not isinstance(manifest, dict):
        raise DeductionBenchmarkFormatError("manifest root must be an object.")
    if manifest.get("format_version") != BENCHMARK_FORMAT_VERSION:
        raise DeductionBenchmarkFormatError(
            f"unsupported format_version {manifest.get('format_version')!r}; "
            f"expected {BENCHMARK_FORMAT_VERSION}."
        )
    for field in ("benchmark_id", "suite_version"):
        if not isinstance(manifest.get(field), str) or not manifest[field].strip():
            raise DeductionBenchmarkFormatError(f"{field} must be a non-empty string.")
    cases = manifest.get("cases")
    if not isinstance(cases, list) or not cases:
        raise DeductionBenchmarkFormatError("cases must be a non-empty array.")
    seen: set[str] = set()
    for case in cases:
        if not isinstance(case, dict):
            raise DeductionBenchmarkFormatError("every case must be an object.")
        case_id = case.get("case_id")
        if not isinstance(case_id, str) or not case_id.strip() or case_id in seen:
            raise DeductionBenchmarkFormatError("case_id values must be unique non-empty strings.")
        seen.add(case_id)
        kind = case.get("kind")
        if kind not in SUPPORTED_CASE_KINDS:
            raise DeductionBenchmarkFormatError(f"unsupported case kind {kind!r}.")
        data = case.get("input")
        if not isinstance(data, dict) or not isinstance(data.get("facts"), list) or not isinstance(data.get("rules"), list):
            raise DeductionBenchmarkFormatError(
                f"{case_id}.input must contain facts and rules arrays."
            )
        if kind in {"derive", "not_derive"}:
            expected = case.get("expected")
            if not isinstance(expected, dict):
                raise DeductionBenchmarkFormatError(f"{case_id}.expected must be an object.")
            for field in ("present", "fact_count", "derivation_count"):
                if field not in expected:
                    raise DeductionBenchmarkFormatError(f"{case_id}.expected.{field} is required.")
            if not isinstance(expected["present"], bool):
                raise DeductionBenchmarkFormatError(f"{case_id}.expected.present must be boolean.")
            for field in ("fact_count", "derivation_count"):
                value = expected[field]
                if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                    raise DeductionBenchmarkFormatError(
                        f"{case_id}.expected.{field} must be a non-negative integer."
                    )
            if kind == "derive" and expected["present"] is not True:
                raise DeductionBenchmarkFormatError("derive cases must expect present=true.")
            if kind == "not_derive" and expected["present"] is not False:
                raise DeductionBenchmarkFormatError("not_derive cases must expect present=false.")
            _atom_from_dict(case.get("query"), f"{case_id}.query")
        elif case.get("expected_error") not in SUPPORTED_ERRORS:
            raise DeductionBenchmarkFormatError(
                f"{case_id}.expected_error must name a supported Deduction error."
            )
        _limits(manifest, case)
    return manifest


def _run_case(
    manifest: dict[str, Any], case: dict[str, Any]
) -> DeductionBenchmarkCaseResult:
    case_id = case["case_id"]
    kind = case["kind"]
    limits = _limits(manifest, case)
    expected_text = ""
    if kind in {"invalid_program", "resource_program"}:
        expected_error = case["expected_error"]
        outcomes: list[str | None] = []
        messages: list[str | None] = []
        for _ in range(2):
            try:
                facts, rules = _program_from_case(case)
                deduce(facts, rules, limits=limits)
            except DeductionError as exc:
                outcomes.append(type(exc).__name__)
                messages.append(str(exc))
            else:
                outcomes.append(None)
                messages.append(None)
        actual = outcomes[0] or "no_error"
        deterministic = outcomes[0] == outcomes[1] and messages[0] == messages[1]
        return DeductionBenchmarkCaseResult(
            case_id=case_id,
            kind=kind,
            passed=actual == expected_error and deterministic,
            deterministic=deterministic,
            expected=expected_error,
            actual=actual,
            oracle="not_applicable",
            metrics=None,
            error=messages[0],
        )

    facts, rules = _program_from_case(case)
    first = deduce(facts, rules, limits=limits)
    second = deduce(facts, rules, limits=limits)
    query = _atom_from_dict(case["query"], f"{case_id}.query")
    present = first.contains(query)
    expected = case["expected"]
    oracle = verify_deduction_result(first, limits=limits)
    expected_text = (
        f"present={expected['present']}; facts={expected['fact_count']}; "
        f"derivations={expected['derivation_count']}"
    )
    actual_text = (
        f"present={present}; facts={first.metrics.final_fact_count}; "
        f"derivations={first.metrics.derivation_count}"
    )
    passed = (
        present is expected["present"]
        and first.metrics.final_fact_count == expected["fact_count"]
        and first.metrics.derivation_count == expected["derivation_count"]
        and bool(oracle["passed"])
    )
    return DeductionBenchmarkCaseResult(
        case_id=case_id,
        kind=kind,
        passed=passed,
        deterministic=first == second,
        expected=expected_text,
        actual=actual_text,
        oracle=f"verified={oracle['passed']}; closure={oracle['closure_complete']}",
        metrics=first.metrics.to_dict(),
        error=None,
    )


def run_suite(manifest: dict[str, Any]) -> DeductionBenchmarkReport:
    results = tuple(_run_case(manifest, case) for case in manifest["cases"])
    return DeductionBenchmarkReport(
        benchmark_id=manifest["benchmark_id"],
        format_version=manifest["format_version"],
        suite_version=manifest["suite_version"],
        results=results,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the ORIGIN explicit Horn-deduction benchmark."
    )
    parser.add_argument("--manifest", required=True, help="Path to a versioned JSON manifest.")
    arguments = parser.parse_args(argv)
    try:
        report = run_suite(load_manifest(arguments.manifest))
    except DeductionBenchmarkFormatError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    return 0 if report.success else 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "DeductionBenchmarkCaseResult",
    "DeductionBenchmarkFormatError",
    "DeductionBenchmarkReport",
    "load_manifest",
    "run_suite",
]
