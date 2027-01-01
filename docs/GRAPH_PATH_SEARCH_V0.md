# Graph Path Search v0

Status: implemented in PR #12; push run 53118460200 and PR run 53118461742 passed on Python 3.11–3.14 (301 tests).

## Contract

The graph is a typed immutable value:
- Node identifiers and edge identifiers are case-sensitive ASCII identifiers.
- Every edge references two declared nodes and has a unique edge ID.
- Graphs are either unweighted (all edge weights are null) or weighted (all weights are non-negative integers). Mixed weighted/unweighted edges are rejected.
- Graphs can be directed or undirected.
- Parallel edges are allowed when edge IDs differ. The chosen edge is deterministic.
- Self-loops and zero-weight edges are valid.

## Algorithms and deterministic ties

- Unweighted graphs use breadth-first search (BFS), minimizing hop count.
- Weighted graphs use Dijkstra, minimizing total non-negative integer cost.
- An empty-edge graph is treated as unweighted.
- Equal-cost routes are ordered lexicographically by the complete node sequence, then by edge-ID sequence.
- An undirected edge can be traversed in either direction, but its original edge ID is preserved.
- Source equal to target returns the zero-edge path with cost zero.
- Unreachable returns found=false, empty path and edge list, and total_cost=null. No partial route is presented.
- Duplicate parallel edges are not collapsed; the least-cost edge wins, then edge ID resolves exact ties.

## Resource limits

| Limit | Default |
|---|---:|
| Nodes | 4,096 |
| Edges | 16,384 |
| Expanded nodes | 65,536 |

A limit breach raises GraphSearchLimitError. The engine never returns a partial result as if it were a completed shortest path.

## Result and verification

PathResult contains the original graph, source, target, found flag, ordered node path, edge IDs, total cost and deterministic metrics.

The independent verifier:
1. Checks every edge ID and consecutive node pair, respecting graph direction.
2. Recomputes the exact path cost.
3. Independently computes an optimum using bounded Bellman-Ford-style relaxation, not the production BFS/Dijkstra implementation.
4. Compares reachability, optimum cost and deterministic tie-resolved path.
5. Checks metric consistency.

Audited search returns linked OperationRecord, VerificationRecord, ProvenanceRecord and EventRecord. These remain in memory; SQLite and DurableEventBus integration is not part of this PR.

## Benchmark

Manifest: benchmarks/graph-path-v0/manifest.json.

Format 1.0.0 / suite 0.1.0 contains 20 fixed cases:
- BFS and Dijkstra;
- directed and undirected graphs;
- equal-cost ties and parallel edges;
- zero-weight edges, cycles and disconnected nodes;
- source equals target;
- invalid endpoints, duplicate nodes, mixed weights and negative weights;
- node, edge and expansion limits.

Every successful path case is independently verified and each case is executed twice for deterministic comparison.

## Non-goals

No graph parsing from natural language, no probabilistic edges, no negative weights, no all-pairs paths, no dynamic graph mutation, no A*/heuristics, no task planning, no external libraries, no LLM, no model weights and no Computer Control.

Graph search is a primitive. It does not yet select methods or orchestrate multiple solvers; that is the separate Reasoning Integration v0 task.
