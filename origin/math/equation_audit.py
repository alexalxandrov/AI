"""Independent verification and audit records for exact linear equations."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from fractions import Fraction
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

from .equations import (
    EquationSolution,
    EquationSolutionStatus,
    solve_linear_equation,
)
from .rational import Rational


class EquationAuditError(RuntimeError):
    """Raised when the independent equation oracle disagrees with the solver."""


@dataclass(frozen=True, slots=True)
class AuditedEquationSolution:
    equation: str
    solution: EquationSolution
    operation: OperationRecord
    verification: VerificationRecord
    provenance: ProvenanceRecord
    event: EventRecord


def _fraction(value: Rational) -> Fraction:
    return Fraction(value.numerator, value.denominator)


def _independent_verification(solution: EquationSolution) -> dict[str, str | bool | None]:
    """Recompute the classification and check substitution using Fraction."""
    left_a = _fraction(solution.parsed.left.coefficient)
    left_b = _fraction(solution.parsed.left.constant)
    right_a = _fraction(solution.parsed.right.coefficient)
    right_b = _fraction(solution.parsed.right.constant)

    coefficient = left_a - right_a
    rhs = right_b - left_b
    if coefficient != 0:
        expected_status = EquationSolutionStatus.UNIQUE
        expected_value = rhs / coefficient
        if solution.value is None:
            raise EquationAuditError("unique solution is missing its exact value.")
        actual_value = _fraction(solution.value)
        left_at_value = left_a * actual_value + left_b
        right_at_value = right_a * actual_value + right_b
        substitution_passed = left_at_value == right_at_value
        classification_passed = (
            solution.status is expected_status and actual_value == expected_value
        )
        oracle_value = (
            str(expected_value.numerator)
            if expected_value.denominator == 1
            else f"{expected_value.numerator}/{expected_value.denominator}"
        )
        return {
            "classification_passed": classification_passed,
            "substitution_applicable": True,
            "substitution_passed": substitution_passed,
            "oracle_status": expected_status.value,
            "oracle_value": oracle_value,
            "left_at_solution": _fraction_text(left_at_value),
            "right_at_solution": _fraction_text(right_at_value),
        }

    if rhs == 0:
        expected_status = EquationSolutionStatus.INFINITE
    else:
        expected_status = EquationSolutionStatus.NONE
    classification_passed = (
        solution.status is expected_status and solution.value is None
    )
    return {
        "classification_passed": classification_passed,
        "substitution_applicable": False,
        "substitution_passed": None,
        "oracle_status": expected_status.value,
        "oracle_value": "none",
        "left_at_solution": "not_applicable",
        "right_at_solution": "not_applicable",
    }


def _fraction_text(value: Fraction) -> str:
    return str(value.numerator) if value.denominator == 1 else f"{value.numerator}/{value.denominator}"


def solve_equation_audited(
    equation: str,
    *,
    task_id: str,
    correlation_id: str | None = None,
) -> AuditedEquationSolution:
    """Solve one linear equation and independently verify its classification."""
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError("task_id must be a non-empty string.")
    correlation = correlation_id or str(uuid4())
    started_at = datetime.now(timezone.utc)
    solution = solve_linear_equation(equation)
    oracle = _independent_verification(solution)
    if not oracle["classification_passed"] or oracle["substitution_passed"] is False:
        raise EquationAuditError(
            f"independent equation verification failed: {oracle!r}."
        )
    finished_at = datetime.now(timezone.utc)

    operation_id = str(uuid4())
    verification_id = str(uuid4())
    provenance_id = str(uuid4())
    event_id = str(uuid4())
    input_hash = hashlib.sha256(equation.encode("utf-8")).hexdigest()
    output_payload = solution.to_dict()
    result_hash = hashlib.sha256(
        json.dumps(
            output_payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()

    verification = VerificationRecord(
        subject_type="linear_equation",
        subject_id=operation_id,
        verifier="stdlib_fraction_equation_oracle",
        method="independent_linear_form_reduction_and_substitution",
        verification_id=verification_id,
        status=VerificationStatus.PASSED,
        task_id=task_id,
        independent=True,
        evidence=(f"input_sha256:{input_hash}", f"result_sha256:{result_hash}"),
        details={
            "oracle": oracle,
            "solver_status": solution.status.value,
            "solver_value": solution.value.canonical if solution.value is not None else None,
        },
        checked_at=finished_at,
    )
    provenance = ProvenanceRecord(
        subject_type="linear_equation",
        subject_id=operation_id,
        origin_type=ProvenanceType.DERIVED_VALUE,
        source="exact linear equation input",
        provenance_id=provenance_id,
        method="origin.math.solve_linear_equation",
        method_version="0.1.0",
        artifact_sha256=result_hash,
        details={
            "input_sha256": input_hash,
            "equation": equation,
            "variable": solution.parsed.variable,
            "status": solution.status.value,
            "value": solution.value.canonical if solution.value is not None else None,
            "verification_id": verification_id,
        },
        created_at=finished_at,
    )
    event = EventRecord(
        component="exact_equations",
        event_type="math.linear_equation_solved",
        event_id=event_id,
        occurred_at=finished_at,
        task_id=task_id,
        correlation_id=correlation,
        message=f"Linear equation classified: {solution.status.value}",
        payload={
            "operation_id": operation_id,
            "verification_id": verification_id,
            "variable": solution.parsed.variable,
            "status": solution.status.value,
            "value": solution.value.canonical if solution.value is not None else None,
            "verification_status": VerificationStatus.PASSED.value,
            "metrics": solution.metrics.to_dict(),
            "step_count": len(solution.steps),
        },
        provenance_ids=(provenance_id,),
    )
    operation = OperationRecord(
        task_id=task_id,
        engine_id="origin.exact_equations",
        engine_version="0.1.0",
        algorithm="linear_form_reduction_exact_rational",
        operation_id=operation_id,
        status=OperationStatus.SUCCEEDED,
        created_at=started_at,
        started_at=started_at,
        finished_at=finished_at,
        input_hashes=(input_hash,),
        result_hash=result_hash,
        arguments={"equation": equation},
        preconditions=(
            "equation_matches_single_variable_linear_grammar",
            "resource_limits_respected",
        ),
        counters=solution.metrics.to_dict(),
        deterministic=True,
        output=output_payload,
        verification_ids=(verification_id,),
        provenance_ids=(provenance_id,),
        event_ids=(event_id,),
    )
    return AuditedEquationSolution(
        equation=equation,
        solution=solution,
        operation=operation,
        verification=verification,
        provenance=provenance,
        event=event,
    )


__all__ = [
    "AuditedEquationSolution",
    "EquationAuditError",
    "solve_equation_audited",
]
