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
    ExpressionError,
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


@dataclass(frozen=True, slots=True)
class AuditedRationalVerification:
    expression: str
    output: dict[str, object]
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


def verify_rational_audited(
    expression: str,
    numerator: int,
    denominator: int,
    output_sha256: str,
    *,
    task_id: str,
    correlation_id: str | None = None,
    limits: EvaluationLimits | None = None,
) -> AuditedRationalVerification:
    """Independently compare an agent's claimed rational result with a Fraction oracle."""
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError("task_id must be a non-empty string.")
    if isinstance(numerator, bool) or not isinstance(numerator, int):
        raise ValueError("numerator must be an integer.")
    if isinstance(denominator, bool) or not isinstance(denominator, int) or denominator <= 0:
        raise ValueError("denominator must be a positive integer.")
    if (
        not isinstance(output_sha256, str) or len(output_sha256) != 64
        or any(char not in "0123456789abcdef" for char in output_sha256)
    ):
        raise ValueError("output_sha256 must be a lowercase SHA-256 hex digest.")

    correlation = correlation_id or str(uuid4())
    started_at = datetime.now(timezone.utc)
    claimed = Fraction(numerator, denominator)
    expression_hash = hashlib.sha256(expression.encode("utf-8")).hexdigest()
    verdict = "inconclusive"
    oracle_value: Fraction | None = None
    try:
        parsed = parse_expression(expression, limits=limits)
        oracle_value = _fraction_oracle(parsed.root)
        verdict = "passed" if claimed == oracle_value else "failed"
        evidence = (
            f"method=stdlib_fraction_oracle.v1;"
            f"claimed={_canonical_fraction(claimed)};"
            f"oracle={_canonical_fraction(oracle_value)};"
            f"expression_sha256={expression_hash}"
        )
    except (ExpressionError, ZeroDivisionError) as exc:
        evidence = (
            f"method=stdlib_fraction_oracle.v1;verdict=inconclusive;"
            f"reason={type(exc).__name__}:{str(exc)[:300]};"
            f"expression_sha256={expression_hash}"
        )

    finished_at = datetime.now(timezone.utc)
    # This record verifies that the independent oracle executed and emitted evidence.
    # The claim verdict is carried separately and interpreted by AgentCoordinator.
    verification_status = VerificationStatus.PASSED
    output: dict[str, object] = {
        "verdict": verdict,
        "checked_output_sha256": output_sha256,
        "evidence": evidence,
        "method_id": "stdlib_fraction_oracle.v1",
    }
    if oracle_value is not None:
        output["expected_numerator"] = oracle_value.numerator
        output["expected_denominator"] = oracle_value.denominator
    input_payload = {
        "expression": expression,
        "numerator": numerator,
        "denominator": denominator,
        "output_sha256": output_sha256,
    }
    input_hash = hashlib.sha256(
        json.dumps(input_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    output_hash = hashlib.sha256(
        json.dumps(output, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    operation_id, verification_id, provenance_id, event_id = (str(uuid4()) for _ in range(4))
    verification = VerificationRecord(
        subject_type="math_verifier_execution",
        subject_id=operation_id,
        verifier="stdlib_fraction_oracle",
        method="independent_fraction_oracle_execution",
        verification_id=verification_id,
        status=verification_status,
        task_id=task_id,
        independent=True,
        evidence=(f"claim_output_sha256:{output_sha256}", f"verifier_output_sha256:{output_hash}", evidence),
        details={
            "verdict": verdict,
            "claimed_result": _canonical_fraction(claimed),
            "oracle_result": _canonical_fraction(oracle_value) if oracle_value is not None else None,
            "expression_sha256": expression_hash,
            "checked_output_sha256": output_sha256,
        },
        checked_at=finished_at,
    )
    provenance = ProvenanceRecord(
        subject_type="math_rational_verification",
        subject_id=operation_id,
        origin_type=ProvenanceType.DERIVED_VALUE,
        source=f"agent_output_sha256:{output_sha256}",
        provenance_id=provenance_id,
        method="origin.math.verify_rational",
        method_version="0.1.0",
        artifact_sha256=output_hash,
        details={
            "input_sha256": input_hash,
            "output_sha256": output_hash,
            "checked_output_sha256": output_sha256,
            "verification_id": verification_id,
            "method_id": "stdlib_fraction_oracle.v1",
        },
        created_at=finished_at,
    )
    event = EventRecord(
        component="math_rational_verifier",
        event_type="math.rational_verified",
        event_id=event_id,
        occurred_at=finished_at,
        task_id=task_id,
        correlation_id=correlation,
        message=f"Независимая проверка рационального результата: {verdict}.",
        payload={
            "operation_id": operation_id,
            "verification_id": verification_id,
            "verdict": verdict,
            "checked_output_sha256": output_sha256,
            "verification_status": verification_status.value,
            "method_id": "stdlib_fraction_oracle.v1",
        },
        provenance_ids=(provenance_id,),
    )
    operation = OperationRecord(
        task_id=task_id,
        engine_id="origin.math.rational_verifier",
        engine_version="0.1.0",
        algorithm="stdlib_fraction_oracle",
        operation_id=operation_id,
        status=OperationStatus.SUCCEEDED,
        created_at=started_at,
        started_at=started_at,
        finished_at=finished_at,
        input_hashes=(input_hash,),
        result_hash=output_hash,
        arguments=input_payload,
        preconditions=("candidate_is_a_finite_rational", "output_sha256_is_well_formed"),
        deterministic=True,
        output=output,
        verification_ids=(verification_id,),
        provenance_ids=(provenance_id,),
        event_ids=(event_id,),
    )
    return AuditedRationalVerification(
        expression=expression,
        output=output,
        operation=operation,
        verification=verification,
        provenance=provenance,
        event=event,
    )
