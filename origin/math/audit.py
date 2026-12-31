"""Audit bundle creation and an independent arithmetic verification path."""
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

from .parser import (
    BinaryNode,
    EvaluationLimits,
    EvaluationResult,
    ExpressionNode,
    NumberNode,
    ParsedExpression,
    UnaryNode,
    evaluate_parsed,
    parse_expression,
)
from .rational import Rational


class AuditVerificationError(RuntimeError):
    """Raised when the independent verifier disagrees with the engine result."""


@dataclass(frozen=True, slots=True)
class AuditedEvaluation:
    expression: str
    result: Rational
    evaluation: EvaluationResult
    operation: OperationRecord
    verification: VerificationRecord
    provenance: ProvenanceRecord
    event: EventRecord


def _fraction_oracle(node: ExpressionNode) -> Fraction:
    """Evaluate the parsed tree independently with fractions.Fraction."""
    if isinstance(node, NumberNode):
        return Fraction(node.value.numerator, node.value.denominator)
    if isinstance(node, UnaryNode):
        value = _fraction_oracle(node.operand)
        return value if node.operator == "+" else -value
    left = _fraction_oracle(node.left)
    right = _fraction_oracle(node.right)
    if node.operator == "+":
        return left + right
    if node.operator == "-":
        return left - right
    if node.operator == "*":
        return left * right
    if node.operator == "/":
        if right == 0:
            raise ZeroDivisionError("oracle division by zero")
        return left / right
    raise AuditVerificationError(f"oracle received unsupported operator {node.operator!r}.")


def _canonical_fraction(value: Fraction) -> str:
    return str(value.numerator) if value.denominator == 1 else f"{value.numerator}/{value.denominator}"


def evaluate_audited(
    expression: str,
    *,
    task_id: str,
    correlation_id: str | None = None,
    limits: EvaluationLimits | None = None,
) -> AuditedEvaluation:
    """Evaluate, independently verify, and return linked audit records.

    Records are returned as an immutable bundle. Persistence is owned by the
    caller's application/runtime layer; this function does not open a database.
    """
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError("task_id must be a non-empty string.")
    correlation = correlation_id or str(uuid4())
    started_at = datetime.now(timezone.utc)
    parsed: ParsedExpression = parse_expression(expression, limits=limits)
    evaluation = evaluate_parsed(parsed, limits=limits)
    oracle_value = _fraction_oracle(parsed.root)
    actual_value = Fraction(evaluation.value.numerator, evaluation.value.denominator)
    if actual_value != oracle_value:
        raise AuditVerificationError(
            f"independent arithmetic oracle mismatch: engine={actual_value}, oracle={oracle_value}."
        )
    finished_at = datetime.now(timezone.utc)

    operation_id = str(uuid4())
    verification_id = str(uuid4())
    provenance_id = str(uuid4())
    event_id = str(uuid4())
    input_hash = hashlib.sha256(expression.encode("utf-8")).hexdigest()
    output_payload = evaluation.value.to_dict()
    result_hash = hashlib.sha256(
        json.dumps(output_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    verification = VerificationRecord(
        subject_type="math_operation",
        subject_id=operation_id,
        verifier="stdlib_fraction_oracle",
        method="recursive_fraction_evaluation_of_parsed_ast",
        verification_id=verification_id,
        status=VerificationStatus.PASSED,
        task_id=task_id,
        independent=True,
        evidence=(f"input_sha256:{input_hash}", f"result_sha256:{result_hash}"),
        details={
            "engine_result": evaluation.value.canonical,
            "oracle_result": _canonical_fraction(oracle_value),
            "same_ast": True,
        },
        checked_at=finished_at,
    )
    provenance = ProvenanceRecord(
        subject_type="math_operation",
        subject_id=operation_id,
        origin_type=ProvenanceType.DERIVED_VALUE,
        source="exact arithmetic expression input",
        provenance_id=provenance_id,
        method="origin.math.evaluate_expression",
        method_version="0.1.0",
        artifact_sha256=result_hash,
        details={
            "input_sha256": input_hash,
            "expression": expression,
            "engine_id": "origin.exact_math",
            "engine_version": "0.1.0",
            "verification_id": verification_id,
        },
        created_at=finished_at,
    )
    event = EventRecord(
        component="exact_math",
        event_type="math.expression_evaluated",
        event_id=event_id,
        occurred_at=finished_at,
        task_id=task_id,
        correlation_id=correlation,
        message=f"Expression evaluated and verified: {evaluation.value.canonical}",
        payload={
            "operation_id": operation_id,
            "verification_id": verification_id,
            "result": evaluation.value.canonical,
            "verification_status": VerificationStatus.PASSED.value,
            "metrics": evaluation.metrics.to_dict(),
        },
        provenance_ids=(provenance_id,),
    )
    operation = OperationRecord(
        task_id=task_id,
        engine_id="origin.exact_math",
        engine_version="0.1.0",
        algorithm="recursive_descent_exact_rational",
        operation_id=operation_id,
        status=OperationStatus.SUCCEEDED,
        created_at=started_at,
        started_at=started_at,
        finished_at=finished_at,
        input_hashes=(input_hash,),
        result_hash=result_hash,
        arguments={"expression": expression},
        preconditions=("expression_matches_origin_math_grammar", "resource_limits_respected"),
        counters=evaluation.metrics.to_dict(),
        deterministic=True,
        output=output_payload,
        verification_ids=(verification_id,),
        provenance_ids=(provenance_id,),
        event_ids=(event_id,),
    )
    return AuditedEvaluation(
        expression=expression,
        result=evaluation.value,
        evaluation=evaluation,
        operation=operation,
        verification=verification,
        provenance=provenance,
        event=event,
    )
