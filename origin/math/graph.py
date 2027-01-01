"""Bounded deterministic shortest-path search for typed graphs."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Sequence

_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$")


class GraphSearchError(ValueError):
    """Base class for graph search errors."""


class GraphSearchSyntaxError(GraphSearchError):
    """Raised when graph data violates the v0 contract."""


class GraphSearchLimitError(GraphSearchError):
    """Raised when a deterministic search budget is exhausted."""


@dataclass(frozen=True, slots=True)
class Edge:
    edge_id: str
    source: str
    target: str
    weight: int | None = None

    def __post_init__(self) -> None:
        for name in ("edge_id", "source", "target"):
            value = getattr(self, name)
            if not isinstance(value, str) or not _ID.fullmatch(value):
                raise GraphSearchSyntaxError(f"{name} must be a 1..128 character ASCII identifier.")
        if self.weight is not None and (
            isinstance(self.weight, bool) or not isinstance(self.weight, int) or self.weight < 0
        ):
            raise GraphSearchSyntaxError("edge weight must be a non-negative integer or None.")


@dataclass(frozen=True, slots=True)
class Graph:
    nodes: tuple[str, ...]
    edges: tuple[Edge, ...]
    directed: bool = True

    def __post_init__(self) -> None:
        if isinstance(self.nodes, (str, bytes)) or not isinstance(self.nodes, Sequence):
            raise GraphSearchSyntaxError("nodes must be a sequence of identifiers.")
        if isinstance(self.edges, (str, bytes)) or not isinstance(self.edges, Sequence):
            raise GraphSearchSyntaxError("edges must be a sequence of Edge records.")
        nodes = tuple(self.nodes)
        edges = tuple(self.edges)
        if any(not isinstance(node, str) or not _ID.fullmatch(node) for node in nodes):
            raise GraphSearchSyntaxError("every node must be a valid ASCII identifier.")
        if len(set(nodes)) != len(nodes):
            raise GraphSearchSyntaxError("duplicate node identifiers are not allowed.")
        if any(not isinstance(edge, Edge) for edge in edges):
            raise GraphSearchSyntaxError("every edge must be an Edge record.")
        if len({edge.edge_id for edge in edges}) != len(edges):
            raise GraphSearchSyntaxError("edge identifiers must be unique.")
        known = set(nodes)
        for edge in edges:
            if edge.source not in known or edge.target not in known:
                raise GraphSearchSyntaxError(f"edge {edge.edge_id!r} references an unknown node.")
        if not isinstance(self.directed, bool):
            raise GraphSearchSyntaxError("directed must be boolean.")
        weights = {edge.weight is None for edge in edges}
        if len(weights) > 1:
            raise GraphSearchSyntaxError("a graph cannot mix weighted and unweighted edges.")
        object.__setattr__(self, "nodes", tuple(sorted(nodes)))
        object.__setattr__(self, "edges", tuple(sorted(edges, key=lambda item: item.edge_id)))

    @property
    def weighted(self) -> bool:
        return bool(self.edges) and self.edges[0].weight is not None

    def to_dict(self) -> dict[str, object]:
        return {
            "nodes": list(self.nodes),
            "edges": [
                {"edge_id": e.edge_id, "source": e.source, "target": e.target, "weight": e.weight}
                for e in self.edges
            ],
            "directed": self.directed,
        }


@dataclass(frozen=True, slots=True)
class GraphSearchLimits:
    max_nodes: int = 4096
    max_edges: int = 16384
    max_expansions: int = 65536

    def __post_init__(self) -> None:
        for name in ("max_nodes", "max_edges", "max_expansions"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer.")


@dataclass(frozen=True, slots=True)
class GraphSearchMetrics:
    node_count: int
    edge_count: int
    visited_count: int
    expanded_count: int
    relaxation_count: int
    algorithm: str

    def to_dict(self) -> dict[str, int | str]:
        return {
            "node_count": self.node_count,
            "edge_count": self.edge_count,
            "visited_count": self.visited_count,
            "expanded_count": self.expanded_count,
            "relaxation_count": self.relaxation_count,
            "algorithm": self.algorithm,
        }


@dataclass(frozen=True, slots=True)
class GraphRouteDecision:
    """One real frontier insertion, dominated candidate, or stale heap pop."""

    sequence: int
    decision: str
    from_node: str | None
    to_node: str
    edge_id: str | None
    candidate_cost: int
    candidate_path: tuple[str, ...]
    candidate_edge_ids: tuple[str, ...]
    incumbent_cost: int | None
    incumbent_path: tuple[str, ...]
    incumbent_edge_ids: tuple[str, ...]
    reason: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "candidate_path", tuple(self.candidate_path))
        object.__setattr__(self, "candidate_edge_ids", tuple(self.candidate_edge_ids))
        object.__setattr__(self, "incumbent_path", tuple(self.incumbent_path))
        object.__setattr__(self, "incumbent_edge_ids", tuple(self.incumbent_edge_ids))

    def to_dict(self) -> dict[str, object]:
        return {
            "sequence": self.sequence,
            "decision": self.decision,
            "from_node": self.from_node,
            "to_node": self.to_node,
            "edge_id": self.edge_id,
            "candidate_cost": self.candidate_cost,
            "candidate_path": list(self.candidate_path),
            "candidate_edge_ids": list(self.candidate_edge_ids),
            "incumbent_cost": self.incumbent_cost,
            "incumbent_path": list(self.incumbent_path),
            "incumbent_edge_ids": list(self.incumbent_edge_ids),
            "reason": self.reason,
        }


_MAX_ROUTE_TRACE_RECORDS = 128
_MAX_ROUTE_TRACE_RECORD_BYTES = 4096
_MAX_ROUTE_TRACE_TOTAL_BYTES = 65_536


@dataclass(frozen=True, slots=True)
class PathResult:
    graph: Graph
    source: str
    target: str
    found: bool
    path: tuple[str, ...]
    edge_ids: tuple[str, ...]
    total_cost: int | None
    metrics: GraphSearchMetrics
    route_trace: tuple[GraphRouteDecision, ...] = ()
    route_trace_omitted_count: int = 0
    route_trace_total_count: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", tuple(self.path))
        object.__setattr__(self, "edge_ids", tuple(self.edge_ids))
        object.__setattr__(self, "route_trace", tuple(self.route_trace))
        if any(not isinstance(item, GraphRouteDecision) for item in self.route_trace):
            raise GraphSearchSyntaxError("route_trace must contain GraphRouteDecision records.")
        for name in ("route_trace_omitted_count", "route_trace_total_count"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise GraphSearchSyntaxError(f"{name} must be a non-negative integer.")
        if self.route_trace_total_count != len(self.route_trace) + self.route_trace_omitted_count:
            raise GraphSearchSyntaxError("route trace total must equal recorded plus omitted decisions.")
        if any(item.sequence != index for index, item in enumerate(self.route_trace, start=1)):
            raise GraphSearchSyntaxError("recorded route trace must be a contiguous prefix.")
        if self.found:
            if not self.path or self.path[0] != self.source or self.path[-1] != self.target:
                raise GraphSearchSyntaxError("found path must connect source to target.")
            if len(self.edge_ids) != len(self.path) - 1 or self.total_cost is None:
                raise GraphSearchSyntaxError("found path requires one edge per hop and a total cost.")
        elif self.path or self.edge_ids or self.total_cost is not None:
            raise GraphSearchSyntaxError("unreachable result must not contain a partial path.")

    def to_dict(self) -> dict[str, object]:
        return {
            "source": self.source, "target": self.target, "found": self.found,
            "path": list(self.path), "edge_ids": list(self.edge_ids),
            "total_cost": self.total_cost, "metrics": self.metrics.to_dict(),
            "route_trace": [item.to_dict() for item in self.route_trace],
            "route_trace_omitted_count": self.route_trace_omitted_count,
            "route_trace_total_count": self.route_trace_total_count,
        }


def _adjacency(graph: Graph) -> dict[str, tuple[tuple[str, str, int], ...]]:
    rows: dict[str, list[tuple[str, str, int]]] = {node: [] for node in graph.nodes}
    for edge in graph.edges:
        cost = 1 if edge.weight is None else edge.weight
        rows[edge.source].append((edge.target, edge.edge_id, cost))
        if not graph.directed:
            rows[edge.target].append((edge.source, edge.edge_id, cost))
    return {node: tuple(sorted(items, key=lambda item: (item[0], item[1], item[2]))) for node, items in rows.items()}


def search_path(
    graph: Graph, source: str, target: str, *, limits: GraphSearchLimits | None = None
) -> PathResult:
    """Run BFS for unweighted graphs or Dijkstra for non-negative weighted graphs.

    Equal-cost routes are resolved lexicographically by the complete node path,
    then by edge-id sequence. Parallel edges are retained; the chosen edge is
    deterministic. An empty-edge graph is treated as unweighted.
    """
    if not isinstance(graph, Graph):
        raise TypeError("graph must be a Graph.")
    active = limits or GraphSearchLimits()
    if len(graph.nodes) > active.max_nodes:
        raise GraphSearchLimitError(f"node count exceeds limit {active.max_nodes}.")
    if len(graph.edges) > active.max_edges:
        raise GraphSearchLimitError(f"edge count exceeds limit {active.max_edges}.")
    if source not in graph.nodes or target not in graph.nodes:
        raise GraphSearchSyntaxError("source and target must exist in graph nodes.")
    adjacency = _adjacency(graph)
    if source == target:
        return PathResult(
            graph, source, target, True, (source,), (), 0,
            GraphSearchMetrics(len(graph.nodes), len(graph.edges), 1, 0, 0,
                               "dijkstra" if graph.weighted else "bfs"),
        )

    # Heap ordering includes the complete path, making tie resolution stable.
    import heapq
    algorithm = "dijkstra" if graph.weighted else "bfs"
    frontier: list[tuple[int, tuple[str, ...], tuple[str, ...], str]] = [(0, (source,), (), source)]
    best: dict[str, tuple[int, tuple[str, ...], tuple[str, ...]]] = {}
    visited: set[str] = set()
    expanded = 0
    relaxations = 0
    route_trace: list[GraphRouteDecision] = []
    route_trace_omitted_count = 0
    route_trace_total_count = 0
    route_trace_bytes = 0
    route_trace_closed = False

    def record_route_decision(
        decision: str,
        *,
        from_node: str | None,
        to_node: str,
        edge_id: str | None,
        candidate: tuple[int, tuple[str, ...], tuple[str, ...]],
        incumbent: tuple[int, tuple[str, ...], tuple[str, ...]] | None,
        reason: str,
    ) -> None:
        nonlocal route_trace_omitted_count, route_trace_total_count, route_trace_bytes, route_trace_closed
        route_trace_total_count += 1
        item = GraphRouteDecision(
            sequence=route_trace_total_count,
            decision=decision,
            from_node=from_node,
            to_node=to_node,
            edge_id=edge_id,
            candidate_cost=candidate[0],
            candidate_path=candidate[1],
            candidate_edge_ids=candidate[2],
            incumbent_cost=incumbent[0] if incumbent is not None else None,
            incumbent_path=incumbent[1] if incumbent is not None else (),
            incumbent_edge_ids=incumbent[2] if incumbent is not None else (),
            reason=reason,
        )
        encoded = json.dumps(item.to_dict(), ensure_ascii=True, sort_keys=True, separators=(",", ":"))
        encoded_bytes = len(encoded.encode("utf-8"))
        if (
            route_trace_closed
            or len(route_trace) >= _MAX_ROUTE_TRACE_RECORDS
            or encoded_bytes > _MAX_ROUTE_TRACE_RECORD_BYTES
            or route_trace_bytes + encoded_bytes > _MAX_ROUTE_TRACE_TOTAL_BYTES
        ):
            route_trace_omitted_count += 1
            route_trace_closed = True
        else:
            route_trace.append(item)
            route_trace_bytes += encoded_bytes

    while frontier:
        cost, path, edge_ids, node = heapq.heappop(frontier)
        key = (cost, path, edge_ids)
        previous = best.get(node)
        if previous is not None and previous <= key:
            record_route_decision(
                "stale",
                from_node=None,
                to_node=node,
                edge_id=None,
                candidate=key,
                incumbent=previous,
                reason="frontier_entry_superseded",
            )
            continue
        best[node] = key
        visited.add(node)
        if node == target:
            return PathResult(
                graph, source, target, True, path, edge_ids, cost,
                GraphSearchMetrics(len(graph.nodes), len(graph.edges), len(visited),
                                   expanded, relaxations, algorithm),
                tuple(route_trace), route_trace_omitted_count, route_trace_total_count,
            )
        expanded += 1
        if expanded > active.max_expansions:
            raise GraphSearchLimitError(f"node expansions exceed limit {active.max_expansions}.")
        for neighbor, edge_id, edge_cost in adjacency[node]:
            candidate = (cost + edge_cost, path + (neighbor,), edge_ids + (edge_id,))
            current = best.get(neighbor)
            if current is None or candidate < current:
                record_route_decision(
                    "queued",
                    from_node=node,
                    to_node=neighbor,
                    edge_id=edge_id,
                    candidate=candidate,
                    incumbent=current,
                    reason="no_finalized_route" if current is None else "candidate_better_than_finalized",
                )
                heapq.heappush(frontier, (*candidate, neighbor))
                relaxations += 1
            else:
                record_route_decision(
                    "pruned",
                    from_node=node,
                    to_node=neighbor,
                    edge_id=edge_id,
                    candidate=candidate,
                    incumbent=current,
                    reason="finalized_route_not_worse",
                )
    return PathResult(
        graph, source, target, False, (), (), None,
        GraphSearchMetrics(len(graph.nodes), len(graph.edges), len(visited),
                           expanded, relaxations, algorithm),
        tuple(route_trace), route_trace_omitted_count, route_trace_total_count,
    )


__all__ = [
    "Edge", "Graph", "GraphSearchError", "GraphSearchLimitError",
    "GraphSearchMetrics", "GraphSearchSyntaxError", "GraphSearchLimits",
    "GraphRouteDecision", "PathResult", "search_path",
]
