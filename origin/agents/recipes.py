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
        if set(data) != {"equation"}:
            raise ReasoningRecipeError("equation inputs must contain exactly 'equation'.")
        data["equation"] = _text(data["equation"], "inputs.equation", 2048)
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
                raise ReasoningRecipeError(
                    "variables must exactly match the variables used by the formula."
                )
            data["variables"] = sorted(supplied_variables)
        data["formula"] = formula
        data["question"] = question
    elif task_type == "horn_deduction":
        if set(data) != {"facts", "rules"}:
            raise ReasoningRecipeError("horn_deduction inputs require exactly 'facts' and 'rules'.")
        if not isinstance(data["facts"], list) or not isinstance(data["rules"], list):
            raise ReasoningRecipeError("facts and rules must be arrays.")
        if len(data["facts"]) > 4096 or len(data["rules"]) > 256:
            raise ReasoningRecipeError("Horn input exceeds v0 fact/rule limits.")
    elif task_type == "graph_path":
        if set(data) != {"graph", "source", "target"}:
            raise ReasoningRecipeError("graph_path inputs require exactly 'graph', 'source', and 'target'.")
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
    return data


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
    inputs = _validate_inputs(task_type, raw["inputs"])
    request_id = raw.get("request_id")
    if request_id is not None:
        request_id = _text(request_id, "request_id", 128)

    capability, argument = _CAPABILITIES[task_type]
    if argument is not None:
        arguments = {argument: inputs[argument]}
    elif task_type == "horn_deduction":
        arguments = inputs
    else:
        arguments = inputs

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
    compiled: dict[str, Any] = {"title": title, "operations": [operation]}
    if request_id is not None:
        compiled["request_id"] = request_id
    encoded = json.dumps(compiled, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if len(encoded) > MAX_RECIPE_BYTES:
        raise ReasoningRecipeError(f"compiled recipe exceeds {MAX_RECIPE_BYTES} bytes.")
    try:
        validate_request(compiled)
    except (TypeError, ValueError, RuntimeError) as exc:
        raise ReasoningRecipeError(f"recipe does not satisfy the reasoning contract: {exc}") from exc
    return compiled


__all__ = ["ReasoningRecipeError", "compile_reasoning_recipe"]
