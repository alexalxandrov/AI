"""Independent shortest-path verification and linked audit records."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

from origin.core.models import (
    EventRecord, OperationRecord, OperationStatus, ProvenanceRecord,
    ProvenanceType, VerificationRecord, VerificationStatus,
)

from .graph import Graph, GraphRouteDecision, GraphSearchLimits, PathResult, search_path


class GraphSearchAuditError(RuntimeError):
    """Raised when a path certificate fails independent verification."""


@dataclass(frozen=True, slots=True)
class AuditedPath:
    result: PathResult
    operation: OperationRecord
    verification: VerificationRecord
    provenance: ProvenanceRecord
    event: EventRecord


def _reference_shortest(graph: Graph, source: str, target: str) -> tuple[int, tuple[str, ...], tuple[str, ...]] | None:
    """Bellman-Ford-style bounded relaxation, independent of the production heap search."""
    best: dict[str, tuple[int, tuple[str, ...], tuple[str, ...]]] = {
        source: (0, (source,), ())
    }
    arcs: list[tuple[str, str, str, int]] = []
    for edge in graph.edges:
        cost = 1 if edge.weight is None else edge.weight
        arcs.append((edge.source, edge.target, edge.edge_id, cost))
        if not graph.directed:
            arcs.append((edge.target, edge.source, edge.edge_id, cost))
    arcs.sort()
    for _ in range(max(0, len(graph.nodes) - 1)):
        changed = False
        snapshot = dict(best)
        for left, right, edge_id, cost in arcs:
            prefix = snapshot.get(left)
            if prefix is None or right in prefix[1]:
                continue
            candidate = (prefix[0] + cost, prefix[1] + (right,), prefix[2] + (edge_id,))
            current = best.get(right)
            if current is None or candidate < current:
                best[right] = candidate
                changed = True
        if not changed:
            break
    return best.get(target)


def _route_path_cost(
    graph: Graph, source: str, path: tuple[str, ...], edge_ids: tuple[str, ...]
) -> int | None:
    if not path or path[0] != source or len(path) != len(edge_ids) + 1:
        return None
    if any(node not in graph.nodes for node in path):
        return None
    edges = {edge.edge_id: edge for edge in graph.edges}
    total = 0
    for index, edge_id in enumerate(edge_ids):
        edge = edges.get(edge_id)
        if edge is None:
            return None
        left, right = path[index], path[index + 1]
        valid = edge.source == left and edge.target == right
        if not graph.directed:
            valid = valid or (edge.source == right and edge.target == left)
        if not valid:
            return None
        total += 1 if edge.weight is None else edge.weight
    return total


def _verify_route_trace(result: PathResult) -> bool:
    """Check every recorded frontier decision as a bounded local certificate."""
    trace = result.route_trace
    if (
        len(trace) > 128
        or result.route_trace_total_count != len(trace) + result.route_trace_omitted_count
        or result.route_trace_total_count < 0
        or result.route_trace_omitted_count < 0
    ):
        return False
    trace_bytes = 0
    for index, item in enumerate(trace, start=1):
        if not isinstance(item, GraphRouteDecision) or item.sequence != index:
            return False
        if item.decision not in {"queued", "pruned", "stale"}:
            return False
        if item.candidate_cost < 0 or not item.to_node:
            return False
        encoded_size = len(json.dumps(
            item.to_dict(), ensure_ascii=True, sort_keys=True, separators=(",", ":"),
        ).encode("utf-8"))
        trace_bytes += encoded_size
        if encoded_size > 4096 or trace_bytes > 65_536:
            return False
        candidate_cost = _route_path_cost(
            result.graph, result.source, item.candidate_path, item.candidate_edge_ids,
        )
        if candidate_cost is None or candidate_cost != item.candidate_cost:
            return False
        if item.candidate_path[-1] != item.to_node:
            return False

        if item.decision == "stale":
            if item.from_node is not None or item.edge_id is not None:
                return False
        else:
            if (
                item.from_node is None or item.edge_id is None
                or len(item.candidate_path) < 2
                or item.candidate_path[-2] != item.from_node
                or item.candidate_edge_ids[-1] != item.edge_id
            ):
                return False

        incumbent = None
        if item.incumbent_cost is None:
            if item.incumbent_path or item.incumbent_edge_ids:
                return False
        else:
            incumbent_cost = _route_path_cost(
                result.graph, result.source, item.incumbent_path, item.incumbent_edge_ids,
            )
            if (
                incumbent_cost is None
                or incumbent_cost != item.incumbent_cost
                or item.incumbent_path[-1] != item.to_node
            ):
                return False
            incumbent = (
                item.incumbent_cost, item.incumbent_path, item.incumbent_edge_ids,
            )

        candidate = (
            item.candidate_cost, item.candidate_path, item.candidate_edge_ids,
        )
        if item.decision == "queued":
            if incumbent is None:
                if item.reason != "no_finalized_route":
                    return False
            elif not candidate < incumbent or item.reason != "candidate_better_than_finalized":
                return False
        elif item.decision == "pruned":
            if incumbent is None or candidate < incumbent or item.reason != "finalized_route_not_worse":
                return False
        else:
            if incumbent is None or incumbent > candidate or item.reason != "frontier_entry_superseded":
                return False
    return True


def verify_path_result(result: PathResult) -> dict[str, object]:
    """Check edge-by-edge validity, cost and optimality with independent relaxation."""
    if not isinstance(result, PathResult):
        raise TypeError("result must be a PathResult.")
    graph = result.graph
    if result.source not in graph.nodes or result.target not in graph.nodes:
        raise GraphSearchAuditError("source or target is absent from graph.")
    edges = {edge.edge_id: edge for edge in graph.edges}
    actual_cost = 0
    if result.found:
        if len(result.path) != len(result.edge_ids) + 1:
            raise GraphSearchAuditError("path and edge sequence lengths do not match.")
        if result.path[0] != result.source or result.path[-1] != result.target:
            raise GraphSearchAuditError("path endpoints do not match the query.")
        if len(set(result.path)) != len(result.path):
            raise GraphSearchAuditError("a shortest path certificate must be simple.")
        for index, edge_id in enumerate(result.edge_ids):
            edge = edges.get(edge_id)
            left, right = result.path[index], result.path[index + 1]
            if edge is None:
                raise GraphSearchAuditError(f"unknown path edge {edge_id!r}.")
            valid = edge.source == left and edge.target == right
            if not graph.directed:
                valid = valid or (edge.source == right and edge.target == left)
            if not valid:
                raise GraphSearchAuditError("edge does not connect consecutive path nodes.")
            actual_cost += 1 if edge.weight is None else edge.weight
        if actual_cost != result.total_cost:
            raise GraphSearchAuditError("reported path cost is incorrect.")
    elif result.path or result.edge_ids or result.total_cost is not None:
        raise GraphSearchAuditError("unreachable result contains a partial path.")

    oracle = _reference_shortest(graph, result.source, result.target)
    if oracle is None:
        optimality_passed = not result.found
        oracle_cost = None
        oracle_path: tuple[str, ...] = ()
    else:
        optimality_passed = (
            result.found
            and result.total_cost == oracle[0]
            and result.path == oracle[1]
            and result.edge_ids == oracle[2]
        )
        oracle_cost, oracle_path = oracle[0], oracle[1]
    trace_valid = _verify_route_trace(result)
    metrics_ok = (
        result.metrics.node_count == len(graph.nodes)
        and result.metrics.edge_count == len(graph.edges)
        and result.metrics.visited_count <= len(graph.nodes)
        and result.metrics.expanded_count <= len(graph.nodes)
        and result.metrics.algorithm == ("dijkstra" if graph.weighted else "bfs")
        and result.route_trace_total_count == len(result.route_trace) + result.route_trace_omitted_count
    )
    return {
        "passed": bool(optimality_passed and metrics_ok and trace_valid),
        "path_valid": bool(result.found and actual_cost == result.total_cost) if result.found else oracle is None,
        "optimality_passed": bool(optimality_passed),
        "oracle_cost": oracle_cost,
        "oracle_path": list(oracle_path),
        "metrics_consistent": metrics_ok,
        "trace_valid": trace_valid,
        "trace_recorded_count": len(result.route_trace),
        "trace_omitted_count": result.route_trace_omitted_count,
    }


def search_path_audited(
    graph: Graph, source: str, target: str, *, task_id: str,
    correlation_id: str | None = None, limits: GraphSearchLimits | None = None,
) -> AuditedPath:
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError("task_id must be a non-empty string.")
    correlation = correlation_id or str(uuid4())
    started = datetime.now(timezone.utc)
    result = search_path(graph, source, target, limits=limits)
    oracle = verify_path_result(result)
    if not oracle["passed"]:
        raise GraphSearchAuditError(f"independent path verification failed: {oracle!r}.")
    finished = datetime.now(timezone.utc)
    input_payload = {
        "graph": graph.to_dict(), "source": source, "target": target,
        "limits": {
            name: getattr(limits or GraphSearchLimits(), name)
            for name in GraphSearchLimits.__dataclass_fields__
        },
    }
    input_hash = hashlib.sha256(json.dumps(
        input_payload, sort_keys=True, separators=(",", ":")
    ).encode()).hexdigest()
    output_payload = result.to_dict()
    result_hash = hashlib.sha256(json.dumps(
        output_payload, sort_keys=True, separators=(",", ":")
    ).encode()).hexdigest()
    operation_id, verification_id, provenance_id, event_id = (
        str(uuid4()), str(uuid4()), str(uuid4()), str(uuid4())
    )
    verification = VerificationRecord(
        subject_type="graph_path", subject_id=operation_id,
        verifier="origin_independent_bellman_ford_path_verifier",
        method="edge_certificate_and_independent_bounded_relaxation",
        verification_id=verification_id, status=VerificationStatus.PASSED,
        task_id=task_id, independent=True,
        evidence=(f"input_sha256:{input_hash}", f"result_sha256:{result_hash}"),
        details={"oracle": oracle}, checked_at=finished,
    )
    provenance = ProvenanceRecord(
        subject_type="graph_path", subject_id=operation_id,
        origin_type=ProvenanceType.DERIVED_VALUE,
        source="typed graph and source/target query",
        provenance_id=provenance_id, method="origin.math.search_path",
        method_version="0.1.0", artifact_sha256=result_hash,
        details={"input_sha256": input_hash, "source": source, "target": target,
                 "found": result.found, "total_cost": result.total_cost,
                 "verification_id": verification_id}, created_at=finished,
    )
    event = EventRecord(
        component="graph_path_search", event_type="math.graph_path_searched",
        event_id=event_id, occurred_at=finished, task_id=task_id,
        correlation_id=correlation,
        message="Graph path found." if result.found else "No path exists in the supplied graph.",
        payload={"operation_id": operation_id, "verification_id": verification_id,
                 "found": result.found, "total_cost": result.total_cost,
                 "metrics": result.metrics.to_dict()},
        provenance_ids=(provenance_id,),
    )
    operation = OperationRecord(
        task_id=task_id, engine_id="origin.graph_path_search",
        engine_version="0.1.0", algorithm=result.metrics.algorithm,
        operation_id=operation_id, status=OperationStatus.SUCCEEDED,
        created_at=started, started_at=started, finished_at=finished,
        input_hashes=(input_hash,), result_hash=result_hash,
        arguments={"source": source, "target": target},
        preconditions=("graph_is_valid", "non_negative_weights", "resource_limits_respected"),
        counters=result.metrics.to_dict(), deterministic=True,
        output=output_payload, verification_ids=(verification_id,),
        provenance_ids=(provenance_id,), event_ids=(event_id,),
    )
    return AuditedPath(result, operation, verification, provenance, event)


__all__ = ["AuditedPath", "GraphSearchAuditError", "search_path_audited", "verify_path_result"]
