"""Independent truth-table verification and linked ORIGIN audit records."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import product
from uuid import uuid4

from origin.core.models import (
    EventRecord,
    OperationRecord,
    OperationStatus,
    ProvenanceRecord,
    ProvenanceType,
    VerificationRecord,
    VerificationStatus,
)

from .logic import (
    BinaryNode,
    FormulaClassification,
    FormulaNode,
    LogicResult,
    NotNode,
    VariableNode,
    solve_propositional_logic,
)


class LogicAuditError(RuntimeError):
    """Raised when the independent propositional-logic oracle disagrees."""


@dataclass(frozen=True, slots=True)
class AuditedLogicResult:
    formula: str
    result: LogicResult
    operation: OperationRecord
    verification: VerificationRecord
    provenance: ProvenanceRecord
    event: EventRecord


def _reference_value(node: FormulaNode, values: dict[str, bool]) -> bool:
    """Reference evaluator kept separate from the production evaluation path."""
    if isinstance(node, VariableNode):
        return values[node.name]
    if isinstance(node, NotNode):
        operand_value = _reference_value(node.operand, values)
        return operand_value is False

    left_value = _reference_value(node.left, values)
    right_value = _reference_value(node.right, values)
    match node.operator:
        case "&":
            return left_value is True and right_value is True
        case "^":
            return left_value != right_value
        case "|":
            return left_value is True or right_value is True
        case "->":
            return left_value is False or right_value is True
        case "<->":
            return left_value == right_value
        case _:
            raise LogicAuditError(f"oracle received unknown operator {node.operator!r}.")


def verify_logic_result(result: LogicResult) -> dict[str, object]:
    """Rebuild and compare every row without calling the production evaluator."""
    variables = result.parsed.variables
    expected_rows: list[tuple[tuple[tuple[str, bool], ...], bool]] = []
    for combination in product((False, True), repeat=len(variables)):
        assignment = dict(zip(variables, combination, strict=True))
        expected_rows.append(
            (tuple((name, assignment[name]) for name in variables),
             _reference_value(result.parsed.root, assignment))
        )

    actual_rows = [(row.assignment, row.value) for row in result.rows]
    expected_true = sum(1 for _assignment, value in expected_rows if value)
    expected_classification = (
        FormulaClassification.SAT if expected_true else FormulaClassification.UNSAT
    )
    rows_match = actual_rows == expected_rows
    classification_match = result.classification is expected_classification
    tautology_expected = expected_true == len(expected_rows)
    contradiction_expected = expected_true == 0
    tautology_match = result.is_tautology is tautology_expected
    contradiction_match = result.is_contradiction is contradiction_expected

    return {
        "passed": (
            rows_match
            and classification_match
            and tautology_match
            and contradiction_match
        ),
        "rows_match": rows_match,
        "classification_match": classification_match,
        "tautology_match": tautology_match,
        "contradiction_match": contradiction_match,
        "oracle_classification": expected_classification.value,
        "oracle_satisfying_assignments": expected_true,
        "oracle_rows": len(expected_rows),
        "oracle_tautology": tautology_expected,
        "oracle_contradiction": contradiction_expected,
    }


def solve_logic_audited(
    formula: str,
    *,
    task_id: str,
    correlation_id: str | None = None,
) -> AuditedLogicResult:
    """Solve, verify with the reference evaluator, and return audit records.

    Persistence remains the responsibility of the caller's runtime layer.
    """
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError("task_id must be a non-empty string.")

    correlation = correlation_id or str(uuid4())
    started_at = datetime.now(timezone.utc)
    result = solve_propositional_logic(formula)
    oracle = verify_logic_result(result)
    if not oracle["passed"]:
        raise LogicAuditError(f"independent logic verification failed: {oracle!r}.")
    finished_at = datetime.now(timezone.utc)

    operation_id = str(uuid4())
    verification_id = str(uuid4())
    provenance_id = str(uuid4())
    event_id = str(uuid4())
    input_hash = hashlib.sha256(formula.encode("utf-8")).hexdigest()
    output_payload = result.to_dict()
    result_hash = hashlib.sha256(
        json.dumps(
            output_payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()

    verification = VerificationRecord(
        subject_type="propositional_formula",
        subject_id=operation_id,
        verifier="origin_independent_truth_table_oracle",
        method="separate_recursive_boolean_semantics_and_exhaustive_assignments",
        verification_id=verification_id,
        status=VerificationStatus.PASSED,
        task_id=task_id,
        independent=True,
        evidence=(f"input_sha256:{input_hash}", f"result_sha256:{result_hash}"),
        details={
            "oracle": oracle,
            "solver_classification": result.classification.value,
            "solver_satisfying_assignments": result.satisfying_count,
        },
        checked_at=finished_at,
    )
    provenance = ProvenanceRecord(
        subject_type="propositional_formula",
        subject_id=operation_id,
        origin_type=ProvenanceType.DERIVED_VALUE,
        source="explicit propositional formula input",
        provenance_id=provenance_id,
        method="origin.math.solve_propositional_logic",
        method_version="0.1.0",
        artifact_sha256=result_hash,
        details={
            "input_sha256": input_hash,
            "formula": formula,
            "variables": list(result.parsed.variables),
            "classification": result.classification.value,
            "satisfying_assignments": result.satisfying_count,
            "verification_id": verification_id,
        },
        created_at=finished_at,
    )
    event = EventRecord(
        component="propositional_logic",
        event_type="logic.formula_classified",
        event_id=event_id,
        occurred_at=finished_at,
        task_id=task_id,
        correlation_id=correlation,
        message=(
            f"Propositional formula classified: {result.classification.value}"
        ),
        payload={
            "operation_id": operation_id,
            "verification_id": verification_id,
            "classification": result.classification.value,
            "tautology": result.is_tautology,
            "contradiction": result.is_contradiction,
            "satisfying_assignments": result.satisfying_count,
            "metrics": result.metrics.to_dict(),
            "verification_status": VerificationStatus.PASSED.value,
        },
        provenance_ids=(provenance_id,),
    )
    operation = OperationRecord(
        task_id=task_id,
        engine_id="origin.propositional_logic",
        engine_version="0.1.0",
        algorithm="bounded_truth_table_exhaustive_evaluation",
        operation_id=operation_id,
        status=OperationStatus.SUCCEEDED,
        created_at=started_at,
        started_at=started_at,
        finished_at=finished_at,
        input_hashes=(input_hash,),
        result_hash=result_hash,
        arguments={"formula": formula},
        preconditions=(
            "formula_matches_origin_propositional_logic_grammar",
            "variable_and_truth_table_limits_respected",
        ),
        counters=result.metrics.to_dict(),
        deterministic=True,
        output=output_payload,
        verification_ids=(verification_id,),
        provenance_ids=(provenance_id,),
        event_ids=(event_id,),
    )
    return AuditedLogicResult(
        formula=formula,
        result=result,
        operation=operation,
        verification=verification,
        provenance=provenance,
        event=event,
    )


__all__ = [
    "AuditedLogicResult",
    "LogicAuditError",
    "solve_logic_audited",
    "verify_logic_result",
]
