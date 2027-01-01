"""Deterministic, sequential reasoning orchestration over verified ORIGIN capabilities."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from fractions import Fraction
from types import SimpleNamespace
from datetime import datetime, timezone
from typing import Any, Callable, Mapping
from uuid import NAMESPACE_URL, uuid5

from .cancellation import CancellationToken
from .events import DurableEventBus
from .models import (
    EventRecord, OperationRecord, OperationStatus, ProvenanceRecord, ProvenanceType,
    TaskEnvelope, TaskGraph, TaskNode, TaskStatus, VerificationRecord, VerificationStatus,
)
from .storage import SQLiteStore
from .task_runtime import TaskRuntime

from ..math.audit import evaluate_audited, verify_rational_audited
from ..math.deduction import Atom, Rule, fact_identifier
from ..math.deduction_audit import deduce_audited
from ..math.equation_audit import solve_equation_audited
from ..math.graph import Edge, Graph
from ..math.graph_audit import search_path_audited
from ..math.logic_audit import solve_logic_audited


REASONING_VERSION = "0.2.0"
MAX_REQUEST_BYTES = 1_000_000
MAX_NODES = 64


class ReasoningError(RuntimeError):
    """Base class for typed reasoning orchestration errors."""


class ReasoningRequestError(ReasoningError, ValueError):
    """Malformed or unsupported typed reasoning request."""


class ReasoningExecutionError(ReasoningError):
    """Execution failed; the durable task trace remains available."""


@dataclass(frozen=True, slots=True)
class Capability:
    capability_id: str
    version: str
    description_ru: str
    required_arguments: tuple[str, ...]
    optional_arguments: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ReasoningExecution:
    task_id: str
    graph_id: str
    status: TaskStatus
    outputs: Mapping[str, Any]
    operations: tuple[OperationRecord, ...]
    verifications: tuple[VerificationRecord, ...]
    events: tuple[EventRecord, ...]
    duplicate: bool = False


@dataclass(frozen=True, slots=True)
class StreamEvent:
    sequence: int
    event: EventRecord


@dataclass(frozen=True, slots=True)
class AuditedVerifierResult:
    output: Mapping[str, Any]
    operation: OperationRecord
    verification: VerificationRecord
    provenance: ProvenanceRecord
    event: EventRecord


StreamCallback = Callable[[StreamEvent], None]


def _verifier_bundle(base: Any, output: Mapping[str, Any], *, method_id: str,
                     target_hash: str) -> AuditedVerifierResult:
    output_data = dict(output)
    output_hash = _digest(output_data)
    # This record certifies that the verifier operation ran correctly; the target verdict
    # is carried separately and Coordinator persists it against the executor artifact.
    verification_status = VerificationStatus.PASSED
    operation = replace(
        base.operation, algorithm="independent_agent_verifier",
        result_hash=output_hash, output=output_data,
    )
    verification = replace(
        base.verification,
        subject_type="agent_recipe_verifier_execution",
        verifier="origin_independent_agent_recipe_verifier",
        method="independent_recipe_verifier_execution",
        status=verification_status, independent=True,
        evidence=(f"target_output_sha256:{target_hash}", f"verifier_output_sha256:{output_hash}"),
        details={"verdict": output_data["verdict"], "method_id": method_id},
    )
    provenance = replace(
        base.provenance, subject_type="agent_recipe_verifier_execution",
        method="origin.reasoning.independent_agent_verifier",
        artifact_sha256=output_hash,
        details={"target_output_sha256": target_hash, "method_id": method_id,
                 "verdict": output_data["verdict"]},
    )
    event = replace(
        base.event, event_type="reasoning.recipe_verifier_operation_completed",
        message=f"Recipe verifier operation completed with verdict: {output_data['verdict']}.",
        payload={"verdict": output_data["verdict"], "method_id": method_id,
                 "target_output_sha256": target_hash, "verifier_output_sha256": output_hash,
                 "verification_status": verification_status.value},
    )
    return AuditedVerifierResult(output_data, operation, verification, provenance, event)


_CAPABILITIES = (
    Capability("math.evaluate", "0.1.0", "Точная арифметика", ("expression",)),
    Capability(
        "math.verify_rational", "0.1.0", "Независимая проверка точного рационального результата",
        ("expression", "numerator", "denominator", "output_sha256"),
    ),
    Capability("math.solve_equation", "0.1.0", "Линейное уравнение с одной переменной", ("equation",), ("declared_variables", "domain")),
    Capability("logic.propositional", "0.1.0", "Пропозициональная логика", ("formula",), ("question", "variables")),
    Capability("logic.horn_deduction", "0.1.0", "Дедукция по положительным Horn-правилам", ("facts", "rules"), ("goals",)),
    Capability("graph.shortest_path", "0.1.0", "Кратчайший путь в типизированном графе", ("graph", "source", "target"), ("constraints",)),
    Capability("math.verify_equation", "0.1.0", "Независимая проверка решения линейного уравнения", ("equation", "claimed_output", "output_sha256"), ("declared_variables", "domain")),
    Capability("logic.verify_propositional", "0.1.0", "Независимая проверка таблицы истинности", ("formula", "claimed_output", "output_sha256"), ("question", "variables")),
    Capability("logic.verify_horn", "0.1.0", "Независимая проверка Horn-дедукции", ("facts", "rules", "claimed_output", "output_sha256"), ("goals",)),
    Capability("graph.verify_shortest_path", "0.1.0", "Независимая проверка кратчайшего пути", ("graph", "source", "target", "claimed_output", "output_sha256"), ("constraints",)),
)


class CapabilityRegistry:
    """Closed, inspectable registry. Runtime registration is intentionally disabled in v0."""

    def __init__(self) -> None:
        self._items = {item.capability_id: item for item in _CAPABILITIES}

    def get(self, capability_id: str) -> Capability:
        try:
            return self._items[capability_id]
        except KeyError as exc:
            raise ReasoningRequestError(f"Неизвестная возможность ORIGIN: {capability_id!r}.") from exc

    def list(self) -> tuple[Capability, ...]:
        return tuple(self._items[key] for key in sorted(self._items))


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _stable_id(kind: str, digest: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"origin:reasoning:{kind}:{digest}"))


def _require_object(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ReasoningRequestError(f"{field} должен быть JSON-объектом.")
    return value


def _check_fields(value: Mapping[str, Any], required: tuple[str, ...], optional: tuple[str, ...], field: str) -> None:
    missing = set(required) - set(value)
    unknown = set(value) - set(required) - set(optional)
    if missing:
        raise ReasoningRequestError(f"{field}: отсутствуют поля {', '.join(sorted(missing))}.")
    if unknown:
        raise ReasoningRequestError(f"{field}: неизвестные поля {', '.join(sorted(unknown))}.")


def _reference_sources(value: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(value, dict):
        if set(value) == {"$ref", "path"}:
            source = value["$ref"]
            path = value["path"]
            if not isinstance(source, str) or not source:
                raise ReasoningRequestError("$ref должен содержать node_id.")
            if not isinstance(path, list) or any(not isinstance(item, (str, int)) or isinstance(item, bool) for item in path):
                raise ReasoningRequestError("$ref.path должен быть массивом ключей/индексов.")
            found.add(source)
        else:
            for item in value.values():
                found.update(_reference_sources(item))
    elif isinstance(value, list):
        for item in value:
            found.update(_reference_sources(item))
    return found


def _resolve_references(value: Any, outputs: Mapping[str, Any]) -> Any:
    if isinstance(value, dict):
        if set(value) == {"$ref", "path"}:
            source = value["$ref"]
            if source not in outputs:
                raise ReasoningExecutionError(f"Результат зависимости {source!r} отсутствует.")
            resolved = outputs[source]
            for part in value["path"]:
                try:
                    resolved = resolved[part]
                except (KeyError, IndexError, TypeError) as exc:
                    raise ReasoningExecutionError(
                        f"Ссылка на {source!r} содержит неверный путь {value['path']!r}."
                    ) from exc
            return resolved
        return {key: _resolve_references(item, outputs) for key, item in value.items()}
    if isinstance(value, list):
        return [_resolve_references(item, outputs) for item in value]
    return value


def _recipe_bundle(base: Any, result: Mapping[str, Any], details: Mapping[str, Any]) -> Any:
    """Attach recipe-specific evidence to an existing independently audited result."""
    output = dict(result)
    output_hash = _digest(output)
    operation = replace(base.operation, result_hash=output_hash, output=output)
    verification = replace(
        base.verification,
        evidence=tuple(base.verification.evidence) + (f"recipe_result_sha256:{output_hash}",),
        details={**dict(base.verification.details), "recipe": dict(details)},
    )
    provenance = replace(
        base.provenance, artifact_sha256=output_hash,
        details={**dict(base.provenance.details), "recipe": dict(details)},
    )
    event = replace(
        base.event, message="Типизированный рецепт сформировал проверяемый артефакт.",
        payload={**dict(base.event.payload), "recipe": dict(details), "result_sha256": output_hash},
    )
    return SimpleNamespace(output=output, operation=operation, verification=verification,
                           provenance=provenance, event=event)


def _equation_recipe_result(bundle: Any, arguments: Mapping[str, Any]) -> dict[str, Any]:
    solution = bundle.solution
    variable = solution.parsed.variable
    declared = arguments.get("declared_variables", [variable])
    if declared != [variable]:
        raise ReasoningRequestError("declared_variables does not match parsed equation variable.")
    domain = arguments.get("domain", {"kind": "rational", "excluded_values": []})
    kind = domain.get("kind", "rational")
    excluded = {Fraction(value) for value in domain.get("excluded_values", [])}
    if solution.value is None:
        check = {"applicable": False, "accepted": None, "status": solution.status.value,
                 "reason": "equation_has_no_unique_root"}
    else:
        value = Fraction(solution.value.numerator, solution.value.denominator)
        in_domain = (kind == "rational" or
                     (kind == "integer" and value.denominator == 1) or
                     (kind == "natural" and value.denominator == 1 and value.numerator >= 0))
        is_excluded = value in excluded
        check = {
            "applicable": True, "accepted": in_domain and not is_excluded,
            "status": "excluded_value" if is_excluded else "accepted" if in_domain else "outside_domain",
            "reason": "excluded_by_input" if is_excluded else "inside_declared_domain" if in_domain else "outside_declared_domain",
            "candidate": str(value),
        }
    return {
        **solution.to_dict(), "declared_variables": list(declared),
        "domain": {"kind": kind, "excluded_values": sorted(str(value) for value in excluded)},
        "domain_check": check, "scope": "single-variable-linear-equations",
    }


def _logic_recipe_result(bundle: Any, arguments: Mapping[str, Any]) -> dict[str, Any]:
    result = bundle.result
    question = arguments.get("question", "satisfiable")
    variables = list(result.parsed.variables)
    if arguments.get("variables", variables) != variables:
        raise ReasoningRequestError("declared logic variables do not match parsed formula.")
    true_rows = [row.to_dict() for row in result.rows if row.value]
    false_rows = [row.to_dict() for row in result.rows if not row.value]
    if question == "satisfiable":
        satisfied, witness, counterexamples = bool(true_rows), (true_rows[0] if true_rows else None), []
    else:
        satisfied, witness, counterexamples = not false_rows, None, false_rows
    return {
        **result.to_dict(),
        "query": {"question": question, "variables": variables, "satisfied": satisfied,
                  "witness": witness, "counterexamples": counterexamples,
                  "counterexample_count": len(counterexamples)},
    }


def _horn_recipe_result(bundle: Any, arguments: Mapping[str, Any]) -> dict[str, Any]:
    result = bundle.result
    goals = [_atom(item, "goal") for item in arguments.get("goals", [])]
    records_by_atom = {record.atom: record for record in result.facts}
    records_by_id = {record.fact_id: record for record in result.facts}
    steps_by_id = {step.step_id: step for step in result.derivations}

    def proof_chain(fact_id: str) -> list[dict[str, Any]]:
        emitted: set[str] = set()
        chain: list[dict[str, Any]] = []
        def visit(current_id: str) -> None:
            record = records_by_id[current_id]
            if record.derivation_step_id is None:
                return
            step = steps_by_id[record.derivation_step_id]
            for premise_id in step.premise_fact_ids:
                visit(premise_id)
            if step.step_id not in emitted:
                emitted.add(step.step_id)
                chain.append(step.to_dict())
        visit(fact_id)
        return chain

    queries = []
    for goal in goals:
        record = records_by_atom.get(goal)
        queries.append({"goal": goal.to_dict(), "entailed": record is not None,
                        "fact_id": record.fact_id if record else None,
                        "proof_chain": proof_chain(record.fact_id) if record else []})
    return {**result.to_dict(), "goal_queries": queries}


def _graph_from_arguments(arguments: Mapping[str, Any]) -> tuple[Graph, tuple[str, ...], int | None]:
    raw = _require_object(arguments["graph"], "graph")
    _check_fields(raw, ("nodes", "edges", "directed"), (), "graph")
    if not isinstance(raw["nodes"], list) or not isinstance(raw["edges"], list):
        raise ReasoningRequestError("graph.nodes и graph.edges должны быть массивами.")
    edges: list[Edge] = []
    for index, edge_data in enumerate(raw["edges"]):
        edge = _require_object(edge_data, f"graph.edges[{index}]")
        _check_fields(edge, ("edge_id", "source", "target"), ("weight",), f"graph.edges[{index}]")
        edges.append(Edge(edge["edge_id"], edge["source"], edge["target"], edge.get("weight")))
    graph = Graph(tuple(raw["nodes"]), tuple(edges), raw["directed"])
    constraints = arguments.get("constraints", {"blocked_nodes": [], "max_cost": None})
    blocked = tuple(sorted(constraints.get("blocked_nodes", [])))
    return graph, blocked, constraints.get("max_cost")


def _graph_recipe_result(bundle: Any, arguments: Mapping[str, Any]) -> dict[str, Any]:
    result = bundle.result
    graph, blocked, max_cost = _graph_from_arguments(arguments)
    blocked_set = set(blocked)
    filtered = Graph(
        tuple(node for node in graph.nodes if node not in blocked_set),
        tuple(edge for edge in graph.edges if edge.source not in blocked_set and edge.target not in blocked_set),
        graph.directed,
    )
    if result.graph != filtered or result.source != arguments["source"] or result.target != arguments["target"]:
        raise ReasoningRequestError("graph audit result does not match normalized constrained input.")
    search = result.to_dict()
    status = "unreachable"
    if result.found and max_cost is not None and result.total_cost > max_cost:
        search = {**search, "found": False, "path": [], "edge_ids": [], "total_cost": None}
        status = "cost_limit_exceeded"
    elif result.found:
        status = "found_within_constraints"
    return {
        **search,
        "constraints": {"blocked_nodes": list(blocked), "max_cost": max_cost},
        "constraint_check": {
            "status": status, "satisfied": status == "found_within_constraints",
            "minimum_cost_before_max_cost": result.total_cost if result.found else None,
        },
        "graph_sha256": _digest(graph.to_dict()),
    }


def _validate_recipe_options(capability_id: str, data: Mapping[str, Any]) -> None:
    if capability_id in {"math.solve_equation", "math.verify_equation"}:
        declared = data.get("declared_variables")
        if declared is not None and (
            not isinstance(declared, list) or len(declared) != 1
            or not all(isinstance(item, str) and item for item in declared)
        ):
            raise ReasoningRequestError("declared_variables must contain one variable.")
        domain = data.get("domain")
        if domain is not None:
            if not isinstance(domain, dict) or set(domain) - {"kind", "excluded_values"}:
                raise ReasoningRequestError("domain has unsupported fields.")
            kind = domain.get("kind", "rational")
            if not isinstance(kind, str) or kind not in {"rational", "integer", "natural"}:
                raise ReasoningRequestError("domain.kind must be rational, integer, or natural.")
            excluded = domain.get("excluded_values", [])
            if not isinstance(excluded, list) or len(excluded) > 256:
                raise ReasoningRequestError("domain.excluded_values must be a bounded array.")
            for value in excluded:
                if not isinstance(value, str):
                    raise ReasoningRequestError("excluded domain values must be rational strings.")
                try:
                    Fraction(value)
                except (ValueError, ZeroDivisionError) as exc:
                    raise ReasoningRequestError("excluded domain value is not rational.") from exc
    if capability_id in {"logic.propositional", "logic.verify_propositional"}:
        question = data.get("question", "satisfiable")
        if not isinstance(question, str) or question not in {"satisfiable", "tautology", "entailment"}:
            raise ReasoningRequestError("question must be satisfiable, tautology, or entailment.")
        variables = data.get("variables")
        if variables is not None and (
            not isinstance(variables, list)
            or any(not isinstance(item, str) or not item for item in variables)
            or len(set(variables)) != len(variables)
        ):
            raise ReasoningRequestError("variables must be a unique array of identifiers.")
    if capability_id in {"logic.horn_deduction", "logic.verify_horn"}:
        goals = data.get("goals", [])
        if not isinstance(goals, list) or len(goals) > 256:
            raise ReasoningRequestError("goals must be a bounded array.")
        for item in goals:
            if not _atom(item, "goal").is_ground:
                raise ReasoningRequestError("Horn goals must be ground atoms.")
    if capability_id in {"graph.shortest_path", "graph.verify_shortest_path"}:
        constraints = data.get("constraints", {"blocked_nodes": [], "max_cost": None})
        if not isinstance(constraints, dict) or set(constraints) - {"blocked_nodes", "max_cost"}:
            raise ReasoningRequestError("graph constraints are malformed.")
        blocked = constraints.get("blocked_nodes", [])
        if not isinstance(blocked, list) or any(not isinstance(item, str) or not item for item in blocked):
            raise ReasoningRequestError("blocked_nodes must be node identifiers.")
        if len(set(blocked)) != len(blocked):
            raise ReasoningRequestError("blocked_nodes must be unique.")
        max_cost = constraints.get("max_cost")
        if max_cost is not None and (
            isinstance(max_cost, bool) or not isinstance(max_cost, int) or max_cost < 0
        ):
            raise ReasoningRequestError("constraints.max_cost must be a non-negative integer.")


def _validate_arguments(capability: Capability, arguments: Any) -> dict[str, Any]:
    data = _require_object(arguments, f"arguments для {capability.capability_id}")
    _check_fields(data, capability.required_arguments, capability.optional_arguments, capability.capability_id)
    if capability.capability_id in {"math.evaluate", "math.solve_equation", "logic.propositional"}:
        key = {"math.evaluate": "expression", "math.solve_equation": "equation",
               "logic.propositional": "formula"}[capability.capability_id]
        if not isinstance(data[key], str) or not data[key].strip():
            raise ReasoningRequestError(f"{key} должен быть непустой строкой.")
    if capability.capability_id == "math.verify_rational":
        if not isinstance(data["expression"], str) or not data["expression"].strip():
            raise ReasoningRequestError("expression должен быть непустой строкой.")
        if isinstance(data["numerator"], bool) or not isinstance(data["numerator"], int):
            raise ReasoningRequestError("numerator должен быть целым числом.")
        if (
            isinstance(data["denominator"], bool) or not isinstance(data["denominator"], int)
            or data["denominator"] <= 0
        ):
            raise ReasoningRequestError("denominator должен быть положительным целым числом.")
        digest = data["output_sha256"]
        if (
            not isinstance(digest, str) or len(digest) != 64
            or any(char not in "0123456789abcdef" for char in digest)
        ):
            raise ReasoningRequestError("output_sha256 должен быть SHA-256 в lowercase hex.")
    if capability.capability_id == "logic.horn_deduction":
        if not isinstance(data["facts"], list) or not isinstance(data["rules"], list):
            raise ReasoningRequestError("facts и rules должны быть массивами.")
    if capability.capability_id in {
        "math.verify_equation", "logic.verify_propositional",
        "logic.verify_horn", "graph.verify_shortest_path",
    }:
        if not isinstance(data["claimed_output"], dict):
            raise ReasoningRequestError("claimed_output должен быть JSON-объектом.")
        digest = data["output_sha256"]
        if not isinstance(digest, str) or len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
            raise ReasoningRequestError("output_sha256 должен быть SHA-256 в lowercase hex.")
    if capability.capability_id in {"math.verify_equation", "logic.verify_propositional"}:
        key = "equation" if capability.capability_id == "math.verify_equation" else "formula"
        if not isinstance(data[key], str) or not data[key].strip():
            raise ReasoningRequestError(f"{key} должен быть непустой строкой.")
    if capability.capability_id == "logic.verify_horn":
        if not isinstance(data["facts"], list) or not isinstance(data["rules"], list):
            raise ReasoningRequestError("facts и rules должны быть массивами.")
    if capability.capability_id in {"graph.shortest_path", "graph.verify_shortest_path"}:
        if not isinstance(data["source"], str) or not isinstance(data["target"], str):
            raise ReasoningRequestError("source и target должны быть строками.")
        _require_object(data["graph"], "graph")
    _validate_recipe_options(capability.capability_id, data)
    return data


def validate_request(request: Any, registry: CapabilityRegistry | None = None) -> dict[str, Any]:
    """Validate the complete declarative DAG before any task is persisted."""
    registry = registry or CapabilityRegistry()
    data = _require_object(request, "request")
    try:
        request_size = len(_canonical(data).encode("utf-8"))
    except (TypeError, ValueError) as exc:
        raise ReasoningRequestError(f"Запрос не является корректным JSON: {exc}") from exc
    if request_size > MAX_REQUEST_BYTES:
        raise ReasoningRequestError(f"Размер запроса превышает лимит {MAX_REQUEST_BYTES} байт.")
    _check_fields(data, ("operations",), ("request_id", "title"), "request")
    operations = data["operations"]
    if not isinstance(operations, list) or not operations or len(operations) > MAX_NODES:
        raise ReasoningRequestError(f"operations должен содержать от 1 до {MAX_NODES} элементов.")
    if "request_id" in data and (not isinstance(data["request_id"], str) or not data["request_id"].strip()):
        raise ReasoningRequestError("request_id должен быть непустой строкой.")
    if "title" in data and (not isinstance(data["title"], str) or not data["title"].strip()):
        raise ReasoningRequestError("title должен быть непустой строкой.")
    seen: set[str] = set()
    parsed: list[dict[str, Any]] = []
    for index, raw in enumerate(operations):
        item = _require_object(raw, f"operations[{index}]")
        _check_fields(item, ("node_id", "capability", "arguments"), ("depends_on",), f"operations[{index}]")
        node_id = item["node_id"]
        capability_id = item["capability"]
        dependencies = item.get("depends_on", [])
        if not isinstance(node_id, str) or not node_id.strip() or len(node_id) > 128 or any(ch.isspace() for ch in node_id):
            raise ReasoningRequestError(f"operations[{index}].node_id некорректен.")
        if node_id in seen:
            raise ReasoningRequestError(f"Повторяется node_id {node_id!r}.")
        if not isinstance(capability_id, str):
            raise ReasoningRequestError("capability должен быть строкой.")
        capability = registry.get(capability_id)
        if not isinstance(dependencies, list) or any(not isinstance(dep, str) for dep in dependencies):
            raise ReasoningRequestError(f"depends_on у {node_id} должен быть массивом node_id.")
        if len(set(dependencies)) != len(dependencies) or node_id in dependencies:
            raise ReasoningRequestError(f"Некорректные зависимости узла {node_id}.")
        arguments = _require_object(item["arguments"], f"arguments у {node_id}")
        references = _reference_sources(arguments)
        if not references.issubset(set(dependencies)):
            raise ReasoningRequestError(f"Все $ref узла {node_id} должны быть перечислены в depends_on.")
        parsed.append({"node_id": node_id, "capability": capability,
                       "arguments": arguments, "depends_on": tuple(dependencies)})
        seen.add(node_id)
    by_id = {item["node_id"]: item for item in parsed}
    indegree = {item["node_id"]: len(item["depends_on"]) for item in parsed}
    dependents = {item["node_id"]: [] for item in parsed}
    for item in parsed:
        missing = set(item["depends_on"]) - seen
        if missing:
            raise ReasoningRequestError(f"Узел {item['node_id']} зависит от отсутствующих узлов: {sorted(missing)}.")
        for dependency in item["depends_on"]:
            dependents[dependency].append(item["node_id"])
    ready = [item["node_id"] for item in parsed if indegree[item["node_id"]] == 0]
    visited = 0
    while ready:
        current = ready.pop(0)
        visited += 1
        for dependent in dependents[current]:
            indegree[dependent] -= 1
            if indegree[dependent] == 0:
                ready.append(dependent)
    if visited != len(parsed):
        raise ReasoningRequestError("Зависимости операций содержат цикл.")
    # Validate all statically available argument shapes before creating a durable task.
    for item in parsed:
        if not _reference_sources(item["arguments"]):
            arguments = _validate_arguments(item["capability"], item["arguments"])
            if item["capability"].capability_id in {"logic.horn_deduction", "logic.verify_horn"}:
                for fact in arguments["facts"]:
                    _atom(fact, "fact")
                for index, raw_rule in enumerate(arguments["rules"]):
                    rule_data = _require_object(raw_rule, f"rules[{index}]")
                    _check_fields(rule_data, ("rule_id", "premises", "conclusion"), (), f"rules[{index}]")
                    if not isinstance(rule_data["premises"], list):
                        raise ReasoningRequestError(f"rules[{index}].premises должен быть массивом.")
                    Rule(rule_data["rule_id"], tuple(_atom(x, "premise") for x in rule_data["premises"]),
                         _atom(rule_data["conclusion"], "conclusion"))
            elif item["capability"].capability_id in {"graph.shortest_path", "graph.verify_shortest_path"}:
                graph_data = _require_object(arguments["graph"], "graph")
                _check_fields(graph_data, ("nodes", "edges", "directed"), (), "graph")
                if not isinstance(graph_data["nodes"], list) or not isinstance(graph_data["edges"], list):
                    raise ReasoningRequestError("graph.nodes и graph.edges должны быть массивами.")
                static_edges = []
                for index, edge_data in enumerate(graph_data["edges"]):
                    edge = _require_object(edge_data, f"graph.edges[{index}]")
                    _check_fields(edge, ("edge_id", "source", "target"), ("weight",), f"graph.edges[{index}]")
                    static_edges.append(Edge(edge["edge_id"], edge["source"], edge["target"], edge.get("weight")))
                Graph(tuple(graph_data["nodes"]), tuple(static_edges), graph_data["directed"])
    return {"request_id": data.get("request_id"), "title": data.get("title", "Задача ORIGIN"),
            "operations": tuple(parsed)}


def _atom(data: Any, field: str) -> Atom:
    item = _require_object(data, field)
    _check_fields(item, ("predicate", "arguments"), (), field)
    if not isinstance(item["predicate"], str) or not isinstance(item["arguments"], list):
        raise ReasoningRequestError(f"{field}: неверные predicate/arguments.")
    return Atom(item["predicate"], tuple(item["arguments"]))


def _run_capability(capability_id: str, arguments: dict[str, Any], task_id: str, correlation_id: str) -> Any:
    if capability_id == "math.evaluate":
        return evaluate_audited(arguments["expression"], task_id=task_id, correlation_id=correlation_id)
    if capability_id == "math.verify_rational":
        return verify_rational_audited(
            arguments["expression"], arguments["numerator"], arguments["denominator"],
            arguments["output_sha256"], task_id=task_id, correlation_id=correlation_id,
        )
    if capability_id == "math.solve_equation":
        base = solve_equation_audited(arguments["equation"], task_id=task_id, correlation_id=correlation_id)
        return _recipe_bundle(base, _equation_recipe_result(base, arguments), {"task_type": "equation"})
    if capability_id == "logic.propositional":
        base = solve_logic_audited(arguments["formula"], task_id=task_id, correlation_id=correlation_id)
        return _recipe_bundle(base, _logic_recipe_result(base, arguments), {"task_type": "propositional_logic"})
    if capability_id == "logic.horn_deduction":
        facts = tuple(_atom(item, "fact") for item in arguments["facts"])
        rules: list[Rule] = []
        for index, raw in enumerate(arguments["rules"]):
            item = _require_object(raw, f"rules[{index}]")
            _check_fields(item, ("rule_id", "premises", "conclusion"), (), f"rules[{index}]")
            if not isinstance(item["premises"], list):
                raise ReasoningRequestError(f"rules[{index}].premises должен быть массивом.")
            rules.append(Rule(item["rule_id"], tuple(_atom(x, "premise") for x in item["premises"]),
                              _atom(item["conclusion"], "conclusion")))
        base = deduce_audited(facts, tuple(rules), task_id=task_id, correlation_id=correlation_id)
        return _recipe_bundle(base, _horn_recipe_result(base, arguments), {"task_type": "horn_deduction"})
    if capability_id == "graph.shortest_path":
        graph, blocked, _max_cost = _graph_from_arguments(arguments)
        blocked_set = set(blocked)
        filtered = Graph(
            tuple(node for node in graph.nodes if node not in blocked_set),
            tuple(edge for edge in graph.edges if edge.source not in blocked_set and edge.target not in blocked_set),
            graph.directed,
        )
        base = search_path_audited(
            filtered, arguments["source"], arguments["target"],
            task_id=task_id, correlation_id=correlation_id,
        )
        return _recipe_bundle(base, _graph_recipe_result(base, arguments), {"task_type": "graph_path"})
    if capability_id in {
        "math.verify_equation", "logic.verify_propositional",
        "logic.verify_horn", "graph.verify_shortest_path",
    }:
        claimed = arguments["claimed_output"]
        if capability_id == "math.verify_equation":
            _verification_base = solve_equation_audited(
                arguments["equation"], task_id=task_id, correlation_id=correlation_id,
            )
            recomputed = _equation_recipe_result(_verification_base, arguments)
            method_id = "stdlib_fraction_equation_oracle.v1+domain_filter.v1"
        elif capability_id == "logic.verify_propositional":
            _verification_base = solve_logic_audited(
                arguments["formula"], task_id=task_id, correlation_id=correlation_id,
            )
            recomputed = _logic_recipe_result(_verification_base, arguments)
            method_id = "independent_truth_table_oracle.v1+query_semantics.v1"
        elif capability_id == "logic.verify_horn":
            facts = tuple(_atom(item, "fact") for item in arguments["facts"])
            rules: list[Rule] = []
            for index, raw in enumerate(arguments["rules"]):
                item = _require_object(raw, f"rules[{index}]")
                _check_fields(item, ("rule_id", "premises", "conclusion"), (), f"rules[{index}]")
                if not isinstance(item["premises"], list):
                    raise ReasoningRequestError(f"rules[{index}].premises должен быть массивом.")
                rules.append(Rule(item["rule_id"], tuple(_atom(x, "premise") for x in item["premises"]),
                                  _atom(item["conclusion"], "conclusion")))
            _verification_base = deduce_audited(
                facts, tuple(rules), task_id=task_id, correlation_id=correlation_id,
            )
            recomputed = _horn_recipe_result(_verification_base, arguments)
            method_id = "independent_horn_fixed_point_oracle.v1+goal_proofs.v1"
        else:
            raw = _require_object(arguments["graph"], "graph")
            _check_fields(raw, ("nodes", "edges", "directed"), (), "graph")
            if not isinstance(raw["nodes"], list) or not isinstance(raw["edges"], list):
                raise ReasoningRequestError("graph.nodes и graph.edges должны быть массивами.")
            graph, blocked, _max_cost = _graph_from_arguments(arguments)
            blocked_set = set(blocked)
            filtered = Graph(
                tuple(node for node in graph.nodes if node not in blocked_set),
                tuple(edge for edge in graph.edges if edge.source not in blocked_set and edge.target not in blocked_set),
                graph.directed,
            )
            _verification_base = search_path_audited(
                filtered, arguments["source"], arguments["target"],
                task_id=task_id, correlation_id=correlation_id,
            )
            recomputed = _graph_recipe_result(_verification_base, arguments)
            method_id = "independent_bellman_ford_path_oracle.v1+constraints.v1"
        claimed_hash = _digest(claimed)
        if claimed_hash != arguments["output_sha256"]:
            verdict = "failed"
            evidence = "claimed_output_hash_mismatch"
        else:
            verdict = "passed" if claimed.get("result") == recomputed else "failed"
            evidence = (
                "independent_recomputation_matches_claimed_artifact"
                if verdict == "passed" else "independent_recomputation_differs_from_claimed_artifact"
            )
        verifier_output = {
            "verdict": verdict,
            "checked_output_sha256": arguments["output_sha256"],
            "evidence": evidence,
            "method_id": method_id,
        }
        return _verifier_bundle(
            _verification_base,
            verifier_output,
            method_id=method_id,
            target_hash=arguments["output_sha256"],
        )
    raise ReasoningRequestError(f"Нет исполнителя для {capability_id!r}.")


def _bundle_records(bundle: Any) -> tuple[Any, OperationRecord, VerificationRecord, ProvenanceRecord, EventRecord]:
    if hasattr(bundle, "evaluation"):
        output = bundle.evaluation.value.to_dict()
    elif hasattr(bundle, "output"):
        output = dict(bundle.output)
    elif hasattr(bundle, "solution"):
        output = bundle.solution.to_dict()
    else:
        output = bundle.result.to_dict()
    return output, bundle.operation, bundle.verification, bundle.provenance, bundle.event


def _stream(callback: StreamCallback | None, sequence: int, event: EventRecord) -> None:
    if callback is not None:
        try:
            callback(StreamEvent(sequence, event))
        except Exception:
            # Presentation callbacks are not part of the execution/STOP control plane.
            return


def _publish(runtime: TaskRuntime, event: EventRecord, callback: StreamCallback | None) -> int:
    receipt = runtime.events.publish(event)
    _stream(callback, receipt.sequence, event)
    return receipt.sequence


def _cancelled_records(
    task_id: str,
    node_id: str,
    capability: Capability,
    arguments: dict[str, Any],
    correlation_id: str,
    reason: str,
    *,
    started: bool,
) -> tuple[OperationRecord, VerificationRecord, ProvenanceRecord, EventRecord]:
    now = datetime.now(timezone.utc)
    input_hash = _digest(arguments)
    operation_id = _stable_id("cancelled-operation", task_id + ":" + node_id)
    verification_id = _stable_id("cancelled-verification", task_id + ":" + node_id)
    provenance_id = _stable_id("cancelled-provenance", task_id + ":" + node_id)
    event_id = _stable_id("cancelled-event", task_id + ":" + node_id)
    operation = OperationRecord(
        task_id=task_id, node_id=node_id, engine_id=capability.capability_id,
        engine_version=capability.version, algorithm="bounded_capability_execution",
        operation_id=operation_id, status=OperationStatus.CANCELLED,
        created_at=now, started_at=now if started else None, finished_at=now,
        input_hashes=(input_hash,), arguments=arguments, output=None,
        counters={"started": started, "cancelled": True}, deterministic=True,
        verification_ids=(verification_id,), provenance_ids=(provenance_id,),
        event_ids=(event_id,),
    )
    verification = VerificationRecord(
        subject_type="reasoning_operation", subject_id=operation_id,
        verifier="capability_independent_verifier", method="not_run_due_to_cancellation",
        verification_id=verification_id, status=VerificationStatus.NOT_RUN,
        task_id=task_id, independent=True,
        details={"reason": reason, "cancelled": True}, checked_at=now,
    )
    provenance = ProvenanceRecord(
        subject_type="reasoning_operation", subject_id=operation_id,
        origin_type=ProvenanceType.DERIVED_VALUE,
        source="typed request; execution cancelled by host STOP",
        provenance_id=provenance_id, method="host_cancellation",
        method_version=REASONING_VERSION, artifact_sha256=input_hash,
        details={"node_id": node_id, "reason": reason, "started": started},
        created_at=now,
    )
    event = EventRecord(
        component="reasoning_executor", event_type="reasoning.operation_cancelled",
        event_id=event_id, occurred_at=now, task_id=task_id,
        correlation_id=correlation_id,
        message=f"Операция {node_id} отменена на безопасной границе: {reason}",
        payload={
            "node_id": node_id, "capability": capability.capability_id,
            "capability_version": capability.version,
            "operation_status": OperationStatus.CANCELLED.value,
            "verification_status": VerificationStatus.NOT_RUN.value,
            "started": started, "reason": reason,
        },
        provenance_ids=(provenance_id,),
    )
    return operation, verification, provenance, event


def _failure_records(task_id: str, node_id: str, capability: Capability, arguments: dict[str, Any],
                     error: Exception, correlation_id: str) -> tuple[OperationRecord, VerificationRecord, ProvenanceRecord, EventRecord]:
    now = datetime.now(timezone.utc)
    input_hash = _digest(arguments)
    operation_id = _stable_id("failed-operation", task_id + ":" + node_id)
    verification_id = _stable_id("failed-verification", task_id + ":" + node_id)
    provenance_id = _stable_id("failed-provenance", task_id + ":" + node_id)
    event_id = _stable_id("failed-event", task_id + ":" + node_id)
    operation = OperationRecord(
        task_id=task_id, node_id=node_id, engine_id=capability.capability_id,
        engine_version=capability.version, algorithm="bounded_capability_execution",
        operation_id=operation_id, status=OperationStatus.FAILED,
        created_at=now, started_at=now, finished_at=now, input_hashes=(input_hash,),
        arguments=arguments, output={"error_type": type(error).__name__, "error": str(error)},
        deterministic=True,
    )
    verification = VerificationRecord(
        subject_type="reasoning_operation", subject_id=operation_id,
        verifier="capability_independent_verifier", method="not_run_due_to_execution_failure",
        verification_id=verification_id, status=VerificationStatus.NOT_RUN, task_id=task_id,
        independent=True, details={"reason": str(error)}, checked_at=now,
    )
    provenance = ProvenanceRecord(
        subject_type="reasoning_operation", subject_id=operation_id,
        origin_type=ProvenanceType.DERIVED_VALUE, source="typed request; execution failed",
        provenance_id=provenance_id, method=capability.capability_id,
        method_version=capability.version, artifact_sha256=input_hash,
        details={"node_id": node_id, "error_type": type(error).__name__}, created_at=now,
    )
    event = EventRecord(
        component="reasoning_executor", event_type="reasoning.operation_failed",
        event_id=event_id, occurred_at=now, task_id=task_id, correlation_id=correlation_id,
        message=f"Операция {node_id} завершилась ошибкой: {error}",
        payload={"node_id": node_id, "capability": capability.capability_id,
                 "capability_version": capability.version,
                 "operation_status": OperationStatus.FAILED.value,
                 "verification_status": VerificationStatus.NOT_RUN.value,
                 "verifier": verification.verifier,
                 "error_type": type(error).__name__, "error": str(error)},
        provenance_ids=(provenance_id,),
    )
    operation = replace(operation, verification_ids=(verification_id,),
                        provenance_ids=(provenance_id,), event_ids=(event_id,))
    return operation, verification, provenance, event


def _blocked_records(task_id: str, node_id: str, capability: Capability, arguments: dict[str, Any],
                    correlation_id: str, reason: str) -> tuple[OperationRecord, VerificationRecord, ProvenanceRecord, EventRecord]:
    now = datetime.now(timezone.utc)
    input_hash = _digest(arguments)
    operation_id = _stable_id("blocked-operation", task_id + ":" + node_id)
    verification_id = _stable_id("blocked-verification", task_id + ":" + node_id)
    provenance_id = _stable_id("blocked-provenance", task_id + ":" + node_id)
    event_id = _stable_id("blocked-event", task_id + ":" + node_id)
    operation = OperationRecord(
        task_id=task_id, node_id=node_id, engine_id=capability.capability_id,
        engine_version=capability.version, algorithm="dependency_gate",
        operation_id=operation_id, status=OperationStatus.BLOCKED,
        created_at=now, finished_at=now, input_hashes=(input_hash,),
        arguments=arguments, output={"reason": reason}, deterministic=True,
    )
    verification = VerificationRecord(
        subject_type="reasoning_operation", subject_id=operation_id,
        verifier="capability_independent_verifier", method="not_run_due_to_blocked_dependency",
        verification_id=verification_id, status=VerificationStatus.NOT_RUN,
        task_id=task_id, independent=True, details={"reason": reason}, checked_at=now,
    )
    provenance = ProvenanceRecord(
        subject_type="reasoning_operation", subject_id=operation_id,
        origin_type=ProvenanceType.DERIVED_VALUE, source="typed plan; dependency gate blocked execution",
        provenance_id=provenance_id, method=capability.capability_id,
        method_version=capability.version, artifact_sha256=input_hash,
        details={"node_id": node_id, "blocked_reason": reason}, created_at=now,
    )
    event = EventRecord(
        component="reasoning_executor", event_type="reasoning.operation_blocked",
        event_id=event_id, occurred_at=now, task_id=task_id, correlation_id=correlation_id,
        message=f"Операция {node_id} заблокирована: {reason}",
        payload={"node_id": node_id, "capability": capability.capability_id, "capability_version": capability.version,
                 "operation_status": OperationStatus.BLOCKED.value,
                 "verification_status": VerificationStatus.NOT_RUN.value, "verifier": verification.verifier,
                 "reason": reason},
        provenance_ids=(provenance_id,),
    )
    operation = replace(operation, verification_ids=(verification_id,),
                        provenance_ids=(provenance_id,), event_ids=(event_id,))
    return operation, verification, provenance, event


class ReasoningEngine:
    """Sequential verified executor. No natural-language inference or model fallback."""

    def __init__(self, store: SQLiteStore, registry: CapabilityRegistry | None = None) -> None:
        if not isinstance(store, SQLiteStore):
            raise TypeError("store must be SQLiteStore.")
        self.store = store
        self.runtime = TaskRuntime(store)
        self.registry = registry or CapabilityRegistry()

    def execute(
        self,
        request: Any,
        *,
        on_event: StreamCallback | None = None,
        cancellation: CancellationToken | None = None,
    ) -> ReasoningExecution:
        plan = validate_request(request, self.registry)
        semantic_request = {
            "request_id": plan["request_id"], "title": plan["title"],
            "operations": [
                {"node_id": item["node_id"], "capability": item["capability"].capability_id,
                 "arguments": item["arguments"], "depends_on": list(item["depends_on"])}
                for item in plan["operations"]
            ],
        }
        request_hash = _digest(semantic_request)
        task_id = "task_" + request_hash[:32]
        correlation_id = "corr_" + request_hash[:32]
        graph_id = "graph_" + request_hash[:32]
        source_text = _canonical(semantic_request)
        existing = self.store.get_task(task_id)
        if existing is not None:
            if existing.status in {TaskStatus.SUCCEEDED, TaskStatus.CANCELLED}:
                operations = self.store.list_operations(task_id=task_id)
                verifications = self.store.list_verifications(task_id=task_id)
                stored_events = self.store.list_task_event_snapshots(task_id)
                events = tuple(item.event for item in stored_events)
                outputs = {op.node_id: op.output for op in operations if op.node_id and op.status is OperationStatus.SUCCEEDED}
                for stored in stored_events:
                    _stream(on_event, stored.sequence, stored.event)
                return ReasoningExecution(task_id, graph_id, existing.status, outputs, operations,
                                          verifications, events, duplicate=True)
            raise ReasoningExecutionError(
                f"Задача {task_id} уже существует со статусом {existing.status.value}; "
                "повтор выполняется отдельной дочерней задачей по политике TaskRuntime."
            )

        task = TaskEnvelope(
            source_text=source_text, request_source="user", task_type="reasoning.v0",
            goal=plan["title"], task_id=task_id, correlation_id=correlation_id,
            inputs={"request_hash": request_hash, "operation_count": len(plan["operations"])},
        )
        self.runtime.submit_task(task)
        for stored in self.store.list_task_event_snapshots(task_id):
            _stream(on_event, stored.sequence, stored.event)

        nodes = tuple(
            TaskNode(
                node_type=item["capability"].capability_id, title=item["capability"].description_ru,
                node_id=item["node_id"], objective=f"Выполнить {item['capability'].capability_id}",
                dependencies=item["depends_on"],
                metadata={"capability_id": item["capability"].capability_id,
                          "capability_version": item["capability"].version,
                          "arguments": item["arguments"]},
            )
            for item in plan["operations"]
        )
        graph = TaskGraph(task_id=task_id, graph_id=graph_id, nodes=nodes)
        self.runtime.save_task_graph(graph)
        item_by_id = {item["node_id"]: item for item in plan["operations"]}
        for stored in self.store.list_task_event_snapshots(task_id):
            if stored.event.event_type == "task.graph_created":
                _stream(on_event, stored.sequence, stored.event)

        self.runtime.transition_task(task_id, TaskStatus.RUNNING, reason="Начато последовательное исполнение проверяемого плана.")
        stored_events = self.store.list_task_event_snapshots(task_id)
        if stored_events:
            _stream(on_event, stored_events[-1].sequence, stored_events[-1].event)

        outputs: dict[str, Any] = {}
        operations: list[OperationRecord] = []
        verifications: list[VerificationRecord] = []
        provenance_by_node: dict[str, str] = {}
        failed = False
        cancelled = False
        sequence = max((item.sequence for item in stored_events), default=0)
        order = graph.topological_order()

        def persist_cancelled(node_id: str, arguments: dict[str, Any], *, started: bool) -> None:
            nonlocal sequence
            pending = item_by_id[node_id]
            operation, verification, provenance, event = _cancelled_records(
                task_id, node_id, pending["capability"], arguments, correlation_id,
                cancellation.reason if cancellation is not None else "STOP requested.",
                started=started,
            )
            with self.store.transaction():
                self.store.save_verification(verification)
                self.store.save_provenance(provenance)
                self.store.save_operation(operation)
                sequence = _publish(self.runtime, event, on_event)
            operations.append(operation)
            verifications.append(verification)

        for position, node_id in enumerate(order):
            item = item_by_id[node_id]
            capability: Capability = item["capability"]
            if cancellation is not None and cancellation.is_cancelled():
                cancelled = True
                for pending_id in order[position:]:
                    persist_cancelled(
                        pending_id, item_by_id[pending_id]["arguments"], started=False,
                    )
                break
            if failed:
                reason = "предыдущая операция не прошла выполнение"
                operation, verification, provenance, event = _blocked_records(
                    task_id, node_id, capability, item["arguments"], correlation_id, reason
                )
                with self.store.transaction():
                    self.store.save_verification(verification)
                    self.store.save_provenance(provenance)
                    self.store.save_operation(operation)
                    sequence = _publish(self.runtime, event, on_event)
                operations.append(operation)
                verifications.append(verification)
                continue

            arguments = item["arguments"]
            try:
                arguments = _validate_arguments(
                    capability, _resolve_references(item["arguments"], outputs)
                )
                started = EventRecord(
                    component="reasoning_executor", event_type="reasoning.operation_started",
                    task_id=task_id, correlation_id=correlation_id,
                    message=f"Запуск {capability.description_ru} [{node_id}].",
                    payload={"node_id": node_id, "capability": capability.capability_id,
                             "version": capability.version, "input_sha256": _digest(arguments)},
                )
                sequence = _publish(self.runtime, started, on_event)
                if cancellation is not None and cancellation.is_cancelled():
                    cancelled = True
                    persist_cancelled(node_id, arguments, started=True)
                    for pending_id in order[position + 1:]:
                        persist_cancelled(
                            pending_id, item_by_id[pending_id]["arguments"], started=False,
                        )
                    break
                bundle = _run_capability(capability.capability_id, arguments, task_id, correlation_id)
                output, operation, verification, provenance, event = _bundle_records(bundle)
                if verification.status is not VerificationStatus.PASSED:
                    raise ReasoningExecutionError("Независимая проверка не прошла.")
                parent_ids = tuple(provenance_by_node[dep] for dep in item["depends_on"] if dep in provenance_by_node)
                provenance = replace(
                    provenance, parent_ids=parent_ids,
                    details={**dict(provenance.details), "node_id": node_id,
                             "capability_id": capability.capability_id,
                             "capability_version": capability.version},
                )
                operation = replace(
                    operation, node_id=node_id, verification_ids=(verification.verification_id,),
                    provenance_ids=(provenance.provenance_id,), event_ids=(event.event_id,),
                    arguments=arguments, output=output,
                )
                event = replace(
                    event, task_id=task_id, correlation_id=correlation_id,
                    message=f"Операция {node_id} выполнена; независимая проверка пройдена.",
                    payload={**dict(event.payload), "node_id": node_id,
                             "capability_id": capability.capability_id, "capability_version": capability.version,
                             "operation_status": operation.status.value,
                             "verification_status": verification.status.value,
                             "verifier": verification.verifier,
                             "input_sha256": operation.input_hashes[0] if operation.input_hashes else _digest(arguments),
                             "result_sha256": operation.result_hash},
                    provenance_ids=(provenance.provenance_id,),
                )
                with self.store.transaction():
                    self.store.save_verification(verification)
                    self.store.save_provenance(provenance)
                    self.store.save_operation(operation)
                    sequence = _publish(self.runtime, event, on_event)
                outputs[node_id] = output
                operations.append(operation)
                verifications.append(verification)
                provenance_by_node[node_id] = provenance.provenance_id
            except Exception as exc:
                if cancellation is not None and cancellation.is_cancelled():
                    cancelled = True
                    persist_cancelled(node_id, arguments, started=True)
                    for pending_id in order[position + 1:]:
                        persist_cancelled(
                            pending_id, item_by_id[pending_id]["arguments"], started=False,
                        )
                    break
                failed = True
                operation, verification, provenance, event = _failure_records(
                    task_id, node_id, capability, arguments, exc, correlation_id
                )
                with self.store.transaction():
                    self.store.save_verification(verification)
                    self.store.save_provenance(provenance)
                    self.store.save_operation(operation)
                    sequence = _publish(self.runtime, event, on_event)
                operations.append(operation)
                verifications.append(verification)

        with self.store.transaction():
            if cancellation is not None and cancellation.is_cancelled():
                cancelled = True
            final_status = (
                TaskStatus.CANCELLED if cancelled
                else TaskStatus.FAILED if failed else TaskStatus.SUCCEEDED
            )
            self.runtime.transition_task(
                task_id, final_status,
                reason=(
                    cancellation.reason if cancelled and cancellation is not None
                    else "STOP requested." if cancelled
                    else "Ошибка операции; зависимые узлы остановлены." if failed
                    else "Все операции выполнены и независимо проверены."
                ),
            )
        final_events = self.store.list_task_event_snapshots(task_id)
        if final_events:
            _stream(on_event, final_events[-1].sequence, final_events[-1].event)
        all_operations = self.store.list_operations(task_id=task_id)
        all_verifications = self.store.list_verifications(task_id=task_id)
        events = tuple(item.event for item in final_events)
        if failed and not cancelled:
            raise ReasoningExecutionError(
                f"Задача {task_id} завершилась ошибкой. Полная трасса сохранена в SQLite."
            )
        return ReasoningExecution(task_id, graph_id, final_status, outputs,
                                  all_operations, all_verifications, events)


__all__ = [
    "Capability", "CapabilityRegistry", "MAX_NODES", "MAX_REQUEST_BYTES",
    "REASONING_VERSION", "ReasoningEngine", "ReasoningError", "ReasoningExecution",
    "ReasoningExecutionError", "ReasoningRequestError", "StreamEvent", "validate_request",
]
