"""Versioned end-to-end benchmark for the ORIGIN reasoning integration."""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .reasoning import ReasoningEngine, ReasoningExecutionError
from .storage import SQLiteStore

BENCHMARK_FORMAT_VERSION = "1.0.0"


class ReasoningBenchmarkFormatError(ValueError):
    """Invalid reasoning benchmark manifest."""


@dataclass(frozen=True, slots=True)
class ReasoningBenchmarkCaseResult:
    case_id: str
    passed: bool
    deterministic: bool
    actual_status: str
    operation_count: int
    verification_count: int
    all_verified: bool
    task_id: str
    error: str | None = None


@dataclass(frozen=True, slots=True)
class ReasoningBenchmarkReport:
    benchmark_id: str
    format_version: str
    suite_version: str
    results: tuple[ReasoningBenchmarkCaseResult, ...]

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
                "passed": self.passed, "total": self.total,
                "correctness_rate": self.passed / self.total if self.total else 0.0,
                "deterministic": self.deterministic, "success": self.success,
                "timing_measured": False, "memory_measured": False,
            },
            "cases": [
                {
                    "case_id": item.case_id, "passed": item.passed,
                    "deterministic": item.deterministic, "actual_status": item.actual_status,
                    "operation_count": item.operation_count,
                    "verification_count": item.verification_count,
                    "all_verified": item.all_verified, "task_id": item.task_id,
                    "error": item.error,
                }
                for item in self.results
            ],
        }


def load_manifest(path: str | Path) -> dict[str, Any]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReasoningBenchmarkFormatError(f"cannot read reasoning benchmark: {exc}") from exc
    if not isinstance(data, dict) or data.get("format_version") != BENCHMARK_FORMAT_VERSION:
        raise ReasoningBenchmarkFormatError("unsupported reasoning benchmark format.")
    for field in ("benchmark_id", "suite_version"):
        if not isinstance(data.get(field), str) or not data[field].strip():
            raise ReasoningBenchmarkFormatError(f"{field} must be a non-empty string.")
    cases = data.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ReasoningBenchmarkFormatError("cases must be a non-empty array.")
    seen: set[str] = set()
    for item in cases:
        if not isinstance(item, dict) or not isinstance(item.get("case_id"), str):
            raise ReasoningBenchmarkFormatError("each case requires case_id.")
        if item["case_id"] in seen:
            raise ReasoningBenchmarkFormatError("case_id values must be unique.")
        seen.add(item["case_id"])
        if not isinstance(item.get("request"), dict):
            raise ReasoningBenchmarkFormatError("each case requires a typed request object.")
        if item.get("expected_status") != "succeeded":
            raise ReasoningBenchmarkFormatError("v0 benchmark cases must expect succeeded.")
        for field in ("expected_operation_count", "expected_verification_count"):
            if isinstance(item.get(field), bool) or not isinstance(item.get(field), int) or item[field] < 1:
                raise ReasoningBenchmarkFormatError(f"{field} must be a positive integer.")
    return data


def _one_run(request: dict[str, Any]) -> tuple[str, str, int, int, bool, str | None]:
    with SQLiteStore(":memory:") as store:
        try:
            result = ReasoningEngine(store).execute(request)
        except ReasoningExecutionError as exc:
            return "failed", "", 0, 0, False, str(exc)
        verified = all(item.status.value == "passed" and item.independent for item in result.verifications)
        semantic = json.dumps(
            {
                "outputs": result.outputs,
                "operations": [
                    {"node_id": item.node_id, "engine_id": item.engine_id,
                     "algorithm": item.algorithm, "result_hash": item.result_hash}
                    for item in result.operations
                ],
            },
            ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        )
        return (
            result.status.value, result.task_id, len(result.operations),
            len(result.verifications), verified, semantic,
        )


def run_suite(manifest: dict[str, Any]) -> ReasoningBenchmarkReport:
    results: list[ReasoningBenchmarkCaseResult] = []
    for item in manifest["cases"]:
        first = _one_run(item["request"])
        second = _one_run(item["request"])
        status, task_id, operation_count, verification_count, verified, semantic = first
        deterministic = (
            first[0] == second[0] and first[1] == second[1]
            and first[2:5] == second[2:5] and first[5] == second[5]
        )
        passed = (
            status == item["expected_status"]
            and operation_count == item["expected_operation_count"]
            and verification_count == item["expected_verification_count"]
            and verified and deterministic
        )
        results.append(ReasoningBenchmarkCaseResult(
            item["case_id"], passed, deterministic, status, operation_count,
            verification_count, verified, task_id, semantic if isinstance(semantic, str) else None,
        ))
    return ReasoningBenchmarkReport(
        manifest["benchmark_id"], manifest["format_version"],
        manifest["suite_version"], tuple(results),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run ORIGIN reasoning integration benchmark.")
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args(argv)
    try:
        report = run_suite(load_manifest(args.manifest))
    except ReasoningBenchmarkFormatError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    return 0 if report.success else 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "ReasoningBenchmarkCaseResult", "ReasoningBenchmarkFormatError",
    "ReasoningBenchmarkReport", "load_manifest", "run_suite",
]
