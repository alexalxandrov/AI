from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from origin.core.models import OperationStatus, VerificationStatus
from origin.math.graph import (
    Edge, Graph, GraphSearchLimitError, GraphSearchLimits,
    GraphSearchSyntaxError, search_path,
)
from origin.math.graph_audit import (
    GraphSearchAuditError, search_path_audited, verify_path_result,
)
from origin.math.graph_benchmark import (
    GraphBenchmarkFormatError, load_manifest, run_suite,
)

MANIFEST = Path(__file__).parents[1] / "benchmarks" / "graph-path-v0" / "manifest.json"


class GraphModelTests(unittest.TestCase):
    def test_nodes_and_edges_are_canonical(self):
        graph = Graph(("b", "a"), (Edge("z", "a", "b"), Edge("a", "b", "a")))
        self.assertEqual(graph.nodes, ("a", "b"))
        self.assertEqual([edge.edge_id for edge in graph.edges], ["a", "z"])

    def test_rejects_duplicate_nodes_and_edge_ids(self):
        with self.assertRaises(GraphSearchSyntaxError):
            Graph(("a", "a"), ())
        with self.assertRaises(GraphSearchSyntaxError):
            Graph(("a", "b"), (Edge("same", "a", "b"), Edge("same", "b", "a")))

    def test_rejects_unknown_endpoint_and_mixed_weights(self):
        with self.assertRaises(GraphSearchSyntaxError):
            Graph(("a",), (Edge("e", "a", "b"),))
        with self.assertRaises(GraphSearchSyntaxError):
            Graph(("a", "b", "c"), (Edge("e1", "a", "b"), Edge("e2", "b", "c", 2)))

    def test_rejects_negative_and_boolean_weights(self):
        with self.assertRaises(GraphSearchSyntaxError):
            Edge("e", "a", "b", -1)
        with self.assertRaises(GraphSearchSyntaxError):
            Edge("e", "a", "b", True)


class GraphSearchTests(unittest.TestCase):
    def test_bfs_shortest_path_and_lexical_tie(self):
        graph = Graph(
            ("s", "a", "b", "t"),
            (Edge("sa", "s", "a"), Edge("at", "a", "t"),
             Edge("sb", "s", "b"), Edge("bt", "b", "t")),
        )
        result = search_path(graph, "s", "t")
        self.assertEqual(result.path, ("s", "a", "t"))
        self.assertEqual(result.total_cost, 2)
        self.assertEqual(result.metrics.algorithm, "bfs")

    def test_dijkstra_finds_lower_cost_route(self):
        graph = Graph(
            ("s", "a", "b", "t"),
            (Edge("sa", "s", "a", 9), Edge("st", "s", "t", 20),
             Edge("sb", "s", "b", 2), Edge("ba", "b", "a", 2),
             Edge("at", "a", "t", 2)),
        )
        result = search_path(graph, "s", "t")
        self.assertEqual(result.path, ("s", "b", "a", "t"))
        self.assertEqual(result.total_cost, 6)
        self.assertEqual(result.metrics.algorithm, "dijkstra")

    def test_route_trace_records_queued_pruned_and_stale_decisions(self):
        graph = Graph(
            ("s", "a", "b", "t"),
            (
                Edge("sa", "s", "a", 5),
                Edge("sb", "s", "b", 1),
                Edge("ba", "b", "a", 1),
                Edge("bs", "b", "s", 0),
                Edge("at", "a", "t", 10),
            ),
        )
        result = search_path(graph, "s", "t")
        decisions = {item.decision for item in result.route_trace}
        self.assertEqual(result.path, ("s", "b", "a", "t"))
        self.assertTrue({"queued", "pruned", "stale"}.issubset(decisions))
        self.assertEqual(
            result.route_trace_total_count,
            len(result.route_trace) + result.route_trace_omitted_count,
        )
        self.assertTrue(verify_path_result(result)["passed"])

    def test_route_trace_is_bounded_and_reports_omitted_decisions(self):
        leaves = tuple(f"leaf_{index:03d}" for index in range(150))
        graph = Graph(
            ("s", "t", *leaves),
            tuple(Edge(f"edge_{index:03d}", "s", leaf, 1) for index, leaf in enumerate(leaves)),
        )
        result = search_path(graph, "s", "t")
        self.assertFalse(result.found)
        self.assertEqual(len(result.route_trace), 128)
        self.assertEqual(result.route_trace_total_count, 150)
        self.assertEqual(result.route_trace_omitted_count, 22)
        report = verify_path_result(result)
        self.assertTrue(report["passed"])
        self.assertTrue(report["trace_valid"])

    def test_route_trace_verifier_rejects_forged_candidate_cost(self):
        result = search_path(
            Graph(("s", "a", "t"), (Edge("sa", "s", "a", 1), Edge("at", "a", "t", 1))),
            "s", "t",
        )
        first = replace(result.route_trace[0], candidate_cost=99)
        forged = replace(result, route_trace=(first,) + result.route_trace[1:])
        report = verify_path_result(forged)
        self.assertFalse(report["passed"])
        self.assertFalse(report["trace_valid"])

    def test_parallel_edges_choose_cheapest_then_edge_id(self):
        graph = Graph(("a", "b"), (Edge("z", "a", "b", 1), Edge("a", "a", "b", 1)))
        result = search_path(graph, "a", "b")
        self.assertEqual(result.edge_ids, ("a",))

    def test_zero_weight_edges_and_cycles(self):
        graph = Graph(
            ("a", "b", "c"),
            (Edge("ab", "a", "b", 0), Edge("ba", "b", "a", 0),
             Edge("bc", "b", "c", 2), Edge("ac", "a", "c", 5)),
        )
        result = search_path(graph, "a", "c")
        self.assertEqual(result.path, ("a", "b", "c"))
        self.assertEqual(result.total_cost, 2)

    def test_undirected_graph_traverses_reverse_edge(self):
        result = search_path(Graph(("a", "b"), (Edge("e", "a", "b"),), False), "b", "a")
        self.assertEqual(result.path, ("b", "a"))
        self.assertEqual(result.edge_ids, ("e",))

    def test_unreachable_has_no_partial_path(self):
        result = search_path(Graph(("a", "b", "c"), (Edge("e", "a", "b"),)), "a", "c")
        self.assertFalse(result.found)
        self.assertEqual(result.path, ())
        self.assertIsNone(result.total_cost)

    def test_source_equals_target(self):
        result = search_path(Graph(("a",), ()), "a", "a")
        self.assertTrue(result.found)
        self.assertEqual(result.path, ("a",))
        self.assertEqual(result.total_cost, 0)

    def test_rejects_missing_source_or_target(self):
        with self.assertRaises(GraphSearchSyntaxError):
            search_path(Graph(("a",), ()), "missing", "a")

    def test_resource_limits(self):
        graph = Graph(("a", "b"), (Edge("e", "a", "b"),))
        with self.assertRaises(GraphSearchLimitError):
            search_path(graph, "a", "b", limits=GraphSearchLimits(max_nodes=1))
        with self.assertRaises(ValueError):
            GraphSearchLimits(max_expansions=0)
        with self.assertRaises(GraphSearchLimitError):
            search_path(
                Graph(("a", "b", "c"), (Edge("e1", "a", "b"), Edge("e2", "b", "c"))),
                "a", "c", limits=GraphSearchLimits(max_edges=1),
            )
        with self.assertRaises(GraphSearchLimitError):
            search_path(
                Graph(("a", "b", "c"), (Edge("e1", "a", "b"), Edge("e2", "b", "c"))),
                "a", "c", limits=GraphSearchLimits(max_expansions=1),
            )


class GraphVerificationTests(unittest.TestCase):
    def test_independent_verifier_checks_optimality(self):
        graph = Graph(
            ("s", "a", "b", "t"),
            (Edge("sa", "s", "a", 4), Edge("at", "a", "t", 4),
             Edge("sb", "s", "b", 1), Edge("bt", "b", "t", 1)),
        )
        result = search_path(graph, "s", "t")
        self.assertTrue(verify_path_result(result)["passed"])
        self.assertEqual(result.total_cost, 2)

    def test_verifier_rejects_forged_cost(self):
        result = search_path(Graph(("a", "b"), (Edge("e", "a", "b", 2),)), "a", "b")
        forged = replace(result, total_cost=3)
        with self.assertRaises(GraphSearchAuditError):
            verify_path_result(forged)

    def test_verifier_rejects_nonoptimal_valid_path(self):
        graph = Graph(
            ("s", "a", "b", "t"),
            (Edge("sa", "s", "a", 1), Edge("at", "a", "t", 1),
             Edge("sb", "s", "b", 2), Edge("bt", "b", "t", 2)),
        )
        optimal = search_path(graph, "s", "t")
        forged = replace(optimal, path=("s", "b", "t"), edge_ids=("sb", "bt"), total_cost=4)
        self.assertFalse(verify_path_result(forged)["passed"])

    def test_audited_search_returns_linked_records(self):
        bundle = search_path_audited(
            Graph(("a", "b"), (Edge("e", "a", "b", 3),)),
            "a", "b", task_id="graph-task", correlation_id="graph-correlation",
        )
        self.assertEqual(bundle.operation.status, OperationStatus.SUCCEEDED)
        self.assertEqual(bundle.verification.status, VerificationStatus.PASSED)
        self.assertTrue(bundle.verification.independent)
        self.assertEqual(bundle.operation.verification_ids, (bundle.verification.verification_id,))
        self.assertEqual(bundle.event.task_id, "graph-task")

    def test_audited_search_requires_task_id(self):
        with self.assertRaises(ValueError):
            search_path_audited(Graph(("a",), ()), "a", "a", task_id=" ")


class GraphBenchmarkTests(unittest.TestCase):
    def test_fixed_manifest_passes(self):
        report = run_suite(load_manifest(MANIFEST))
        failures = [item for item in report.results if not item.passed]
        self.assertTrue(report.success, json.dumps([x.__dict__ if hasattr(x, "__dict__") else str(x) for x in failures]))
        self.assertEqual(report.total, 20)
        self.assertEqual(report.passed, 20)
        self.assertEqual(report.deterministic, 20)

    def test_rejects_unsupported_manifest_version(self):
        manifest = load_manifest(MANIFEST)
        manifest["format_version"] = "9.9.9"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(GraphBenchmarkFormatError):
                load_manifest(path)


if __name__ == "__main__":
    unittest.main()
