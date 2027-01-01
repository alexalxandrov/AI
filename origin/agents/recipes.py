"""Deterministic typed recipe compiler for the four v0 reasoning domains.

The compiler only translates a bounded, typed request into the existing
ReasoningEngine declarative request format. It does not execute work or approve
an agent plan; callers must retain the normal approval and STOP boundaries.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from ..core.reasoning import validate_request
from ..math.deduction import Atom
from ..math.equations import parse_linear_equation
from ..math.logic import parse_formula

MAX_RECIPE_BYTES = 16_384
MAX_TITLE_CHARS = 160

_CAPABILITIES = {
    "equation": ("math.solve_equation", "equation"),
    "propositional_logic": ("logic.propositional", "formula"),
    "horn_deduction": ("logic.horn_deduction", None),
    "graph_path": ("graph.shortest_path", None),
}


class ReasoningRecipeError(ValueError):
    """A typed recipe request is malformed or exceeds a v0 boundary."""


def _text(value: Any, field: str, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip() or len(value) > maximum:
        raise ReasoningRecipeError(f"{field} must be a non-empty trimmed string (max {maximum}).")
    return value


def _object(value: Any, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ReasoningRecipeError(f"{field} must be an object.")
    return value


def _validate_inputs(task_type: str, raw: Any) -> dict[str, Any]:
    data = dict(_object(raw, "inputs"))
    if task_type == "equation":
        allowed = {"equation", "declared_variables", "domain"}
        if "equation" not in data or set(data) - allowed:
            raise ReasoningRecipeError("equation requires equation and optionally declared_variables/domain.")
        data["equation"] = _text(data["equation"], "inputs.equation", 2048)
        try:
            parsed_equation = parse_linear_equation(data["equation"])
        except (TypeError, ValueError) as exc:
            raise ReasoningRecipeError(f"invalid linear equation: {exc}") from exc
        declared = data.get("declared_variables")
        if declared is not None:
            if not isinstance(declared, list) or len(declared) != 1 or declared[0] != parsed_equation.variable:
                raise ReasoningRecipeError("declared_variables must contain exactly the variable used by the equation.")
            data["declared_variables"] = list(declared)
        domain = data.get("domain", {"kind": "rational", "excluded_values": []})
        if not isinstance(domain, Mapping) or set(domain) - {"kind", "excluded_values"}:
            raise ReasoningRecipeError("domain accepts only kind and excluded_values.")
        kind = domain.get("kind", "rational")
        if not isinstance(kind, str) or kind not in {"rational", "integer", "natural"}:
            raise ReasoningRecipeError("domain.kind must be rational, integer, or natural.")
        excluded = domain.get("excluded_values", [])
        if not isinstance(excluded, list) or len(excluded) > 256 or any(
            not isinstance(item, str) or not item.strip() or item != item.strip() or len(item) > 64
            for item in excluded
        ):
            raise ReasoningRecipeError("domain.excluded_values must be an array of rational strings.")
        data["domain"] = {"kind": kind, "excluded_values": list(excluded)}
    elif task_type == "propositional_logic":
        question = data.get("question", "satisfiable")
        if question in {"satisfiable", "tautology"}:
            if set(data) - {"formula", "question", "variables"} or "formula" not in data:
                raise ReasoningRecipeError(
                    "satisfiable/tautology inputs require 'formula' and optional 'variables'."
                )
            formula = _text(data["formula"], "inputs.formula", 4096)
        elif question == "entailment":
            if set(data) - {"question", "premises", "conclusion", "variables"}:
                raise ReasoningRecipeError("entailment accepts only premises, conclusion, and variables.")
            premises = data.get("premises")
            if not isinstance(premises, list) or not 1 <= len(premises) <= 16:
                raise ReasoningRecipeError("entailment premises must contain 1..16 formulas.")
            premises = [_text(item, f"inputs.premises[{index}]", 1024)
                        for index, item in enumerate(premises)]
            conclusion = _text(data.get("conclusion"), "inputs.conclusion", 1024)
            antecedent = " & ".join(f"({item})" for item in premises)
            formula = f"({antecedent}) -> ({conclusion})"
            data["premises"] = premises
            data["conclusion"] = conclusion
        else:
            raise ReasoningRecipeError(
                "question must be 'satisfiable', 'tautology', or 'entailment'."
            )
        try:
            parsed = parse_formula(formula)
        except (TypeError, ValueError) as exc:
            raise ReasoningRecipeError(f"invalid propositional formula: {exc}") from exc
        supplied_variables = data.get("variables")
        if supplied_variables is not None:
            if not isinstance(supplied_variables, list) or any(
                not isinstance(item, str) or not item or item.strip() != item
                for item in supplied_variables
            ):
                raise ReasoningRecipeError("variables must be an array of trimmed identifiers.")
            if len(set(supplied_variables)) != len(supplied_variables):
                raise ReasoningRecipeError("variables must not contain duplicates.")
            if sorted(supplied_variables) != list(parsed.variables):
                raise ReasoningRecipeError("variables must exactly match the variables used by the formula.")
        data = {"formula": formula, "question": question, "variables": list(parsed.variables)}
    elif task_type == "horn_deduction":
        if set(data) - {"facts", "rules", "goals"} or not {"facts", "rules"} <= set(data):
            raise ReasoningRecipeError("horn_deduction requires facts/rules and optionally goals.")
        if not isinstance(data["facts"], list) or not isinstance(data["rules"], list):
            raise ReasoningRecipeError("facts and rules must be arrays.")
        if len(data["facts"]) > 4096 or len(data["rules"]) > 256:
            raise ReasoningRecipeError("Horn input exceeds v0 fact/rule limits.")
        goals = data.get("goals", [])
        if not isinstance(goals, list) or len(goals) > 256:
            raise ReasoningRecipeError("goals must contain at most 256 ground atoms.")
        try:
            parsed_goals = []
            for item in goals:
                if not isinstance(item, Mapping) or set(item) != {"predicate", "arguments"} or not isinstance(item["arguments"], list):
                    raise ValueError("each goal requires predicate and arguments.")
                goal = Atom(item["predicate"], tuple(item["arguments"]))
                if not goal.is_ground:
                    raise ValueError("goal atoms must be ground.")
                parsed_goals.append(goal)
            if len({goal.canonical() for goal in parsed_goals}) != len(parsed_goals):
                raise ValueError("goals must be unique.")
        except (TypeError, ValueError) as exc:
            raise ReasoningRecipeError(f"invalid Horn goal: {exc}") from exc
        data["goals"] = [goal.to_dict() for goal in parsed_goals]
    elif task_type == "graph_path":
        if set(data) - {"graph", "source", "target", "constraints"} or not {"graph", "source", "target"} <= set(data):
            raise ReasoningRecipeError("graph_path requires graph/source/target and optionally constraints.")
        graph = dict(_object(data["graph"], "inputs.graph"))
        if set(graph) != {"nodes", "edges", "directed"}:
            raise ReasoningRecipeError("graph must contain exactly nodes, edges, and directed.")
        if not isinstance(graph["nodes"], list) or not isinstance(graph["edges"], list):
            raise ReasoningRecipeError("graph.nodes and graph.edges must be arrays.")
        if len(graph["nodes"]) > 4096 or len(graph["edges"]) > 16384:
            raise ReasoningRecipeError("graph exceeds v0 node/edge limits.")
        if not isinstance(graph["directed"], bool):
            raise ReasoningRecipeError("graph.directed must be boolean.")
        data["graph"] = graph
        data["source"] = _text(data["source"], "inputs.source", 128)
        data["target"] = _text(data["target"], "inputs.target", 128)
        constraints = data.get("constraints", {})
        if not isinstance(constraints, Mapping) or set(constraints) - {"blocked_nodes", "max_cost"}:
            raise ReasoningRecipeError("constraints accepts only blocked_nodes and max_cost.")
        blocked = constraints.get("blocked_nodes", [])
        if not isinstance(blocked, list) or len(blocked) > 4096 or any(
            not isinstance(item, str) or not item or item.strip() != item for item in blocked
        ) or len(set(blocked)) != len(blocked):
            raise ReasoningRecipeError("constraints.blocked_nodes must be unique node identifiers.")
        if set(blocked) - set(graph["nodes"]):
            raise ReasoningRecipeError("constraints.blocked_nodes contains unknown graph nodes.")
        if data["source"] in blocked or data["target"] in blocked:
            raise ReasoningRecipeError("source and target cannot be blocked nodes.")
        max_cost = constraints.get("max_cost")
        if max_cost is not None and (isinstance(max_cost, bool) or not isinstance(max_cost, int) or max_cost < 0):
            raise ReasoningRecipeError("constraints.max_cost must be a non-negative integer.")
        data["constraints"] = {"blocked_nodes": sorted(blocked), "max_cost": max_cost}
    return data


def normalize_reasoning_recipe_inputs(task_type: str, raw: Any) -> dict[str, Any]:
    """Return the canonical typed input packet shared by executor and verifier."""
    task_type = _text(task_type, "task_type", 64)
    if task_type not in _CAPABILITIES:
        raise ReasoningRecipeError(f"unsupported task_type: {task_type!r}.")
    return _validate_inputs(task_type, raw)


def compile_reasoning_recipe(request: Mapping[str, Any]) -> dict[str, Any]:
    """Compile a typed task into a validated one-operation reasoning DAG.

    Supported task_type values: equation, propositional_logic, horn_deduction,
    graph_path. Independent audit is performed by the existing audited
    capability implementations; this compiler does not weaken that contract.
    """
    raw = _object(request, "request")
    allowed = {"request_id", "task_type", "title", "inputs"}
    if set(raw) - allowed or not {"task_type", "title", "inputs"} <= set(raw):
        raise ReasoningRecipeError("request has unknown or missing fields.")
    task_type = _text(raw["task_type"], "task_type", 64)
    if task_type not in _CAPABILITIES:
        raise ReasoningRecipeError(f"unsupported task_type: {task_type!r}.")
    title = _text(raw["title"], "title", MAX_TITLE_CHARS)
    inputs = normalize_reasoning_recipe_inputs(task_type, raw["inputs"])
    request_id = raw.get("request_id")
    if request_id is not None:
        request_id = _text(request_id, "request_id", 128)

    capability, _argument = _CAPABILITIES[task_type]
    # Keep all canonical typed fields; executor and verifier receive identical values.
    arguments = dict(inputs)

    # Entailment is reduced to the equivalent implication; falsifying rows
    # in the complete truth table are concrete counterexamples.
    if task_type == "propositional_logic":
        suffix = {
            "satisfiable": "проверка выполнимости",
            "tautology": "проверка тавтологии",
            "entailment": "проверка логического следования",
        }[inputs["question"]]
        title = f"{title} — {suffix}"
    operation = {
        "node_id": "reason",
        "capability": capability,
        "arguments": arguments,
        "depends_on": [],
    }
    # The compiled value is a strict ReasoningEngine request. Planner metadata
    # is obtained separately through normalize_reasoning_recipe_inputs().
    compiled: dict[str, Any] = {"title": title, "operations": [operation]}
    if request_id is not None:
        compiled["request_id"] = request_id
    encoded = json.dumps(compiled, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if len(encoded) > MAX_RECIPE_BYTES:
        raise ReasoningRecipeError(f"compiled recipe exceeds {MAX_RECIPE_BYTES} bytes.")
    # Recipe metadata is consumed by AgentPlanner, not by the generic
    # ReasoningEngine request schema. Validate only its execution DAG here.
    engine_request = {"title": title, "operations": [operation]}
    if request_id is not None:
        engine_request["request_id"] = request_id
    try:
        validate_request(engine_request)
    except (TypeError, ValueError, RuntimeError) as exc:
        raise ReasoningRecipeError(f"recipe does not satisfy the reasoning contract: {exc}") from exc
    return compiled


__all__ = ["ReasoningRecipeError", "compile_reasoning_recipe", "normalize_reasoning_recipe_inputs"]
