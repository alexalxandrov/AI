"""Versioned benchmark runner for ORIGIN graph path search v0."""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .graph import Edge, Graph, GraphSearchError, GraphSearchLimitError, GraphSearchLimits, GraphSearchSyntaxError, search_path
from .graph_audit import verify_path_result

BENCHMARK_FORMAT_VERSION = "1.0.0"
ERRORS = {
    "GraphSearchError": GraphSearchError,
    "GraphSearchSyntaxError": GraphSearchSyntaxError,
    "GraphSearchLimitError": GraphSearchLimitError,
}


class GraphBenchmarkFormatError(ValueError):
    """Invalid graph benchmark manifest."""


@dataclass(frozen=True, slots=True)
class GraphBenchmarkCaseResult:
    case_id: str
    passed: bool
    deterministic: bool
    expected: str
    actual: str
    oracle: str
    error: str | None = None


@dataclass(frozen=True, slots=True)
class GraphBenchmarkReport:
    benchmark_id: str
    format_version: str
    suite_version: str
    results: tuple[GraphBenchmarkCaseResult, ...]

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
            "benchmark_id": self.benchmark_id, "format_version": self.format_version,
            "suite_version": self.suite_version,
            "summary": {"passed": self.passed, "total": self.total,
                        "correctness_rate": self.passed / self.total if self.total else 0.0,
                        "deterministic": self.deterministic, "success": self.success,
                        "timing_measured": False, "memory_measured": False},
            "cases": [
                {"case_id": x.case_id, "passed": x.passed, "deterministic": x.deterministic,
                 "expected": x.expected, "actual": x.actual, "oracle": x.oracle, "error": x.error}
                for x in self.results
            ],
        }


def _limits(manifest: dict[str, Any], case: dict[str, Any]) -> GraphSearchLimits:
    values = dict(manifest.get("resource_limits", {}))
    values.update(case.get("limits_override", {}))
    try:
        return GraphSearchLimits(**values)
    except (TypeError, ValueError) as exc:
        raise GraphBenchmarkFormatError(f"invalid resource limits: {exc}") from exc


def _graph(data: dict[str, Any]) -> Graph:
    if not isinstance(data, dict) or set(data) != {"nodes", "edges", "directed"}:
        raise GraphSearchSyntaxError("graph requires nodes, edges and directed fields.")
    if not isinstance(data["nodes"], list) or not isinstance(data["edges"], list):
        raise GraphSearchSyntaxError("nodes and edges must be arrays.")
    edges = []
    for index, item in enumerate(data["edges"]):
        if not isinstance(item, dict) or set(item) != {"edge_id", "source", "target", "weight"}:
            raise GraphSearchSyntaxError(f"edge {index} has invalid fields.")
        edges.append(Edge(item["edge_id"], item["source"], item["target"], item["weight"]))
    return Graph(tuple(data["nodes"]), tuple(edges), data["directed"])


def load_manifest(path: str | Path) -> dict[str, Any]:
    try:
        manifest = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GraphBenchmarkFormatError(f"cannot read graph manifest: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("format_version") != BENCHMARK_FORMAT_VERSION:
        raise GraphBenchmarkFormatError("unsupported or invalid benchmark manifest.")
    for field in ("benchmark_id", "suite_version"):
        if not isinstance(manifest.get(field), str) or not manifest[field].strip():
            raise GraphBenchmarkFormatError(f"{field} must be a non-empty string.")
    cases = manifest.get("cases")
    if not isinstance(cases, list) or not cases:
        raise GraphBenchmarkFormatError("cases must be a non-empty array.")
    seen = set()
    for case in cases:
        if not isinstance(case, dict) or not isinstance(case.get("case_id"), str):
            raise GraphBenchmarkFormatError("every case needs a case_id.")
        if case["case_id"] in seen:
            raise GraphBenchmarkFormatError("case_id values must be unique.")
        seen.add(case["case_id"])
        if case.get("kind") not in {"path", "invalid_graph", "resource_graph"}:
            raise GraphBenchmarkFormatError("unsupported graph benchmark case kind.")
        if not isinstance(case.get("input"), dict):
            raise GraphBenchmarkFormatError("case input must be an object.")
        if case["kind"] == "path":
            expected = case.get("expected")
            if not isinstance(expected, dict) or not isinstance(expected.get("found"), bool):
                raise GraphBenchmarkFormatError("path case expected must contain boolean found.")
            if expected["found"] and (
                not isinstance(expected.get("path"), list)
                or isinstance(expected.get("total_cost"), bool)
                or not isinstance(expected.get("total_cost"), int)
            ):
                raise GraphBenchmarkFormatError("found path requires path and integer total_cost.")
            if not expected["found"] and ("path" in expected or "total_cost" in expected):
                raise GraphBenchmarkFormatError("unreachable case must not specify a partial path.")
            if not isinstance(case.get("source"), str) or not isinstance(case.get("target"), str):
                raise GraphBenchmarkFormatError("path case requires source and target.")
        elif case.get("expected_error") not in ERRORS:
            raise GraphBenchmarkFormatError("invalid/resource case requires expected_error.")
        _limits(manifest, case)
    return manifest


def _run_case(manifest: dict[str, Any], case: dict[str, Any]) -> GraphBenchmarkCaseResult:
    kind = case["kind"]
    limits = _limits(manifest, case)
    if kind != "path":
        outcomes: list[str | None] = []
        messages: list[str | None] = []
        for _ in range(2):
            try:
                graph = _graph(case["input"])
                search_path(graph, case.get("source", graph.nodes[0] if graph.nodes else ""), case.get("target", graph.nodes[-1] if graph.nodes else ""), limits=limits)
            except GraphSearchError as exc:
                outcomes.append(type(exc).__name__)
                messages.append(str(exc))
            else:
                outcomes.append(None)
                messages.append(None)
        deterministic = outcomes[0] == outcomes[1] and messages[0] == messages[1]
        expected = case["expected_error"]
        return GraphBenchmarkCaseResult(case["case_id"], outcomes[0] == expected and deterministic,
                                        deterministic, expected, outcomes[0] or "no_error",
                                        "not_applicable", messages[0])
    graph = _graph(case["input"])
    first = search_path(graph, case["source"], case["target"], limits=limits)
    second = search_path(graph, case["source"], case["target"], limits=limits)
    oracle = verify_path_result(first)
    expected = case["expected"]
    expected_text = json.dumps(expected, sort_keys=True)
    actual = {"found": first.found, "path": list(first.path) if first.found else None,
              "total_cost": first.total_cost}
    passed = (
        first.found is expected["found"]
        and (not first.found or (list(first.path) == expected["path"] and first.total_cost == expected["total_cost"]))
        and bool(oracle["passed"])
    )
    return GraphBenchmarkCaseResult(
        case["case_id"], passed, first == second, expected_text,
        json.dumps(actual, sort_keys=True),
        f"optimality={oracle['optimality_passed']}; oracle_cost={oracle['oracle_cost']}",
    )


def run_suite(manifest: dict[str, Any]) -> GraphBenchmarkReport:
    return GraphBenchmarkReport(
        manifest["benchmark_id"], manifest["format_version"], manifest["suite_version"],
        tuple(_run_case(manifest, case) for case in manifest["cases"]),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the ORIGIN graph path benchmark.")
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args(argv)
    try:
        report = run_suite(load_manifest(args.manifest))
    except GraphBenchmarkFormatError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    return 0 if report.success else 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["GraphBenchmarkCaseResult", "GraphBenchmarkFormatError", "GraphBenchmarkReport", "load_manifest", "run_suite"]
