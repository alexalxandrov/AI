"""Independent derivation verifier and linked audit records for Horn deduction."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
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

from .deduction import (
    Atom,
    DeductionLimitError,
    DeductionLimits,
    DeductionResult,
    DerivationStep,
    FactRecord,
    Rule,
    deduce,
)


class DeductionAuditError(RuntimeError):
    """Raised when a derivation or fixed-point certificate fails verification."""


@dataclass(frozen=True, slots=True)
class AuditedDeduction:
    result: DeductionResult
    operation: OperationRecord
    verification: VerificationRecord
    provenance: ProvenanceRecord
    event: EventRecord


def _reference_fact_id(atom: Atom) -> str:
    raw = json.dumps(
        [atom.predicate, list(atom.arguments)],
        ensure_ascii=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return "fact_" + hashlib.sha256(raw).hexdigest()


def _reference_match(
    pattern: Atom, candidate: Atom, current: dict[str, str]
) -> dict[str, str] | None:
    """Small reference unifier, intentionally separate from production _unify."""
    if pattern.predicate != candidate.predicate:
        return None
    if len(pattern.arguments) != len(candidate.arguments):
        return None
    next_bindings = dict(current)
    for pattern_term, actual_term in zip(pattern.arguments, candidate.arguments, strict=True):
        is_variable = pattern_term.startswith("?")
        if is_variable:
            previous = next_bindings.get(pattern_term)
            if previous is not None and previous != actual_term:
                return None
            next_bindings[pattern_term] = actual_term
        elif pattern_term != actual_term:
            return None
    return next_bindings


def _reference_apply(atom: Atom, bindings: dict[str, str]) -> Atom:
    grounded: list[str] = []
    for term in atom.arguments:
        if term.startswith("?"):
            if term not in bindings:
                raise DeductionAuditError(f"unbound variable {term!r} in verified rule.")
            grounded.append(bindings[term])
        else:
            grounded.append(term)
    return Atom(atom.predicate, tuple(grounded))


def _reference_rule_bindings(
    rule: Rule,
    facts: tuple[FactRecord, ...],
    budget: list[int],
    max_attempts: int,
) -> list[dict[str, str]]:
    solutions: list[dict[str, str]] = []

    def descend(index: int, bindings: dict[str, str]) -> None:
        if index == len(rule.premises):
            solutions.append(bindings)
            return
        wanted = rule.premises[index]
        for candidate in facts:
            budget[0] += 1
            if budget[0] > max_attempts:
                raise DeductionLimitError(
                    f"independent verification match count exceeds limit {max_attempts}."
                )
            updated = _reference_match(wanted, candidate.atom, bindings)
            if updated is not None:
                descend(index + 1, updated)

    descend(0, {})
    return solutions


def verify_deduction_result(
    result: DeductionResult,
    *,
    limits: DeductionLimits | None = None,
) -> dict[str, object]:
    """Verify each cited inference and prove that the returned set is closed.

    The verifier does not call the production matcher or the forward-chaining
    function. It checks the derivation DAG step-by-step, then independently
    tests every rule against the final fact set to establish fixed-point closure.
    """
    active_limits = limits or DeductionLimits()
    if not isinstance(result, DeductionResult):
        raise TypeError("result must be a DeductionResult.")

    initial = result.initial_facts
    rules = result.rules
    records = result.facts
    steps = result.derivations

    if len(initial) > active_limits.max_facts:
        raise DeductionAuditError("initial facts exceed verification limit.")
    if len(rules) > active_limits.max_rules:
        raise DeductionAuditError("rule count exceeds verification limit.")
    if len(records) > active_limits.max_facts:
        raise DeductionAuditError("final fact count exceeds verification limit.")
    if len(steps) > active_limits.max_derivations:
        raise DeductionAuditError("derivation count exceeds verification limit.")

    program_atoms = [
        *initial,
        *(
            atom
            for rule in rules
            for atom in (*rule.premises, rule.conclusion)
        ),
    ]
    program_term_count = sum(len(atom.arguments) for atom in program_atoms)
    maximum_arity = max((len(atom.arguments) for atom in program_atoms), default=0)
    if maximum_arity > active_limits.max_atom_arity:
        raise DeductionAuditError("atom arity exceeds verification limit.")
    if program_term_count > active_limits.max_total_terms:
        raise DeductionAuditError("program term count exceeds verification limit.")

    rules_by_id = {rule.rule_id: rule for rule in rules}
    if len(rules_by_id) != len(rules):
        raise DeductionAuditError("rule identifiers are not unique.")
    facts_by_id: dict[str, FactRecord] = {}
    facts_by_atom: dict[Atom, FactRecord] = {}
    for record in records:
        if record.fact_id in facts_by_id or record.atom in facts_by_atom:
            raise DeductionAuditError("result contains duplicate fact identifiers or atoms.")
        facts_by_id[record.fact_id] = record
        facts_by_atom[record.atom] = record

    known_ids: set[str] = set()
    known_atoms: set[Atom] = set()
    expected_initial = tuple(sorted(initial, key=lambda item: item.canonical()))
    if expected_initial != initial:
        raise DeductionAuditError("initial facts are not in canonical order.")

    for atom in initial:
        if not isinstance(atom, Atom) or not atom.is_ground:
            raise DeductionAuditError("initial facts must be ground Atom records.")
        fact_id = _reference_fact_id(atom)
        record = facts_by_id.get(fact_id)
        if (
            record is None
            or record.atom != atom
            or record.origin != "input"
            or record.derivation_step_id is not None
        ):
            raise DeductionAuditError("input fact record does not match its declared atom.")
        known_ids.add(fact_id)
        known_atoms.add(atom)

    if len(known_ids) != len(initial):
        raise DeductionAuditError("initial facts contain duplicates.")

    last_round = 0
    for index, step in enumerate(steps, start=1):
        expected_step_id = f"step_{index:06d}"
        if step.step_id != expected_step_id:
            raise DeductionAuditError("derivation step sequence is not canonical.")
        if step.round_number < last_round or step.round_number > active_limits.max_rounds:
            raise DeductionAuditError("derivation rounds are not monotonic or exceed limit.")
        last_round = step.round_number
        rule = rules_by_id.get(step.rule_id)
        if rule is None:
            raise DeductionAuditError(f"step refers to unknown rule {step.rule_id!r}.")
        if len(step.premise_fact_ids) != len(rule.premises):
            raise DeductionAuditError("step premise count does not match its rule.")

        derived_bindings: dict[str, str] = {}
        for premise, fact_id in zip(rule.premises, step.premise_fact_ids, strict=True):
            if fact_id not in known_ids:
                raise DeductionAuditError("step cites a fact not available before this step.")
            candidate = facts_by_id[fact_id].atom
            matched = _reference_match(premise, candidate, derived_bindings)
            if matched is None:
                raise DeductionAuditError("cited fact does not satisfy the corresponding premise.")
            derived_bindings = matched

        recorded_bindings = dict(step.bindings)
        if recorded_bindings != derived_bindings:
            raise DeductionAuditError("recorded variable bindings do not match premise unification.")
        expected_conclusion = _reference_apply(rule.conclusion, derived_bindings)
        if not expected_conclusion.is_ground:
            raise DeductionAuditError("rule conclusion is not ground after substitution.")
        if expected_conclusion in known_atoms:
            raise DeductionAuditError("derivation step redundantly reintroduces an existing fact.")

        conclusion_id = _reference_fact_id(expected_conclusion)
        if step.conclusion_fact_id != conclusion_id:
            raise DeductionAuditError("step conclusion fact id does not match the derived atom.")
        record = facts_by_id.get(conclusion_id)
        if (
            record is None
            or record.atom != expected_conclusion
            or record.origin != "derived"
            or record.derivation_step_id != step.step_id
        ):
            raise DeductionAuditError("derived fact record does not match its inference step.")
        known_ids.add(conclusion_id)
        known_atoms.add(expected_conclusion)

    if known_ids != set(facts_by_id):
        raise DeductionAuditError("result contains facts without a valid input or derivation origin.")
    if len(known_ids) != len(records):
        raise DeductionAuditError("some fact records were not uniquely accounted for.")
    if len(steps) != sum(1 for record in records if record.origin == "derived"):
        raise DeductionAuditError("derived facts and derivation steps are not one-to-one.")

    # Least-fixed-point closure check: if any rule still matches the complete
    # returned fact set, its grounded conclusion must already be present.
    final_records = tuple(sorted(records, key=lambda item: item.atom.canonical()))
    closure_budget = [0]
    missing_conclusions: list[str] = []
    for rule in sorted(rules, key=lambda item: item.rule_id):
        for bindings in _reference_rule_bindings(
            rule,
            final_records,
            closure_budget,
            active_limits.max_rule_matches,
        ):
            conclusion = _reference_apply(rule.conclusion, bindings)
            if conclusion not in known_atoms:
                missing_conclusions.append(conclusion.canonical())

    metrics_ok = (
        result.metrics.initial_fact_count == len(initial)
        and result.metrics.rule_count == len(rules)
        and result.metrics.program_atom_count == len(program_atoms)
        and result.metrics.program_term_count == program_term_count
        and result.metrics.max_atom_arity == maximum_arity
        and result.metrics.final_fact_count == len(records)
        and result.metrics.derivation_count == len(steps)
        and result.metrics.rounds <= active_limits.max_rounds
        and result.metrics.rule_match_attempts <= active_limits.max_rule_matches
        and result.metrics.successful_rule_applications <= active_limits.max_rule_applications
    )

    return {
        "passed": not missing_conclusions and metrics_ok,
        "step_count": len(steps),
        "fact_count": len(records),
        "closure_match_attempts": closure_budget[0],
        "closure_complete": not missing_conclusions,
        "missing_conclusions": missing_conclusions,
        "metrics_consistent": metrics_ok,
        "verified_rule_steps": len(steps),
    }


def deduce_audited(
    facts: tuple[Atom, ...] | list[Atom],
    rules: tuple[Rule, ...] | list[Rule],
    *,
    task_id: str,
    correlation_id: str | None = None,
    limits: DeductionLimits | None = None,
) -> AuditedDeduction:
    """Run bounded forward chaining, independently verify, and return audit records."""
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError("task_id must be a non-empty string.")
    active_limits = limits or DeductionLimits()
    correlation = correlation_id or str(uuid4())
    started_at = datetime.now(timezone.utc)
    result = deduce(facts, rules, limits=active_limits)
    oracle = verify_deduction_result(result, limits=active_limits)
    if not oracle["passed"]:
        raise DeductionAuditError(f"independent deduction verification failed: {oracle!r}.")
    finished_at = datetime.now(timezone.utc)

    input_payload = {
        "facts": [atom.to_dict() for atom in result.initial_facts],
        "rules": [
            {
                "rule_id": rule.rule_id,
                "premises": [atom.to_dict() for atom in rule.premises],
                "conclusion": rule.conclusion.to_dict(),
            }
            for rule in result.rules
        ],
        "limits": {
            name: getattr(active_limits, name)
            for name in active_limits.__dataclass_fields__
        },
    }
    input_json = json.dumps(
        input_payload, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    )
    input_hash = hashlib.sha256(input_json.encode("utf-8")).hexdigest()
    output_payload = result.to_dict()
    output_json = json.dumps(
        output_payload, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    )
    result_hash = hashlib.sha256(output_json.encode("utf-8")).hexdigest()

    operation_id = str(uuid4())
    verification_id = str(uuid4())
    provenance_id = str(uuid4())
    event_id = str(uuid4())

    verification = VerificationRecord(
        subject_type="horn_deduction",
        subject_id=operation_id,
        verifier="origin_independent_horn_derivation_verifier",
        method="stepwise_premise_unification_and_fixed_point_closure",
        verification_id=verification_id,
        status=VerificationStatus.PASSED,
        task_id=task_id,
        independent=True,
        evidence=(f"input_sha256:{input_hash}", f"result_sha256:{result_hash}"),
        details={
            "oracle": oracle,
            "initial_fact_count": len(result.initial_facts),
            "derived_fact_count": len(result.derived_facts),
        },
        checked_at=finished_at,
    )
    provenance = ProvenanceRecord(
        subject_type="horn_deduction",
        subject_id=operation_id,
        origin_type=ProvenanceType.DERIVED_VALUE,
        source="explicit typed Horn facts and rules",
        provenance_id=provenance_id,
        method="origin.math.deduce",
        method_version="0.1.0",
        artifact_sha256=result_hash,
        details={
            "input_sha256": input_hash,
            "fact_count": len(result.facts),
            "rule_count": len(result.rules),
            "derivation_count": len(result.derivations),
            "verification_id": verification_id,
        },
        created_at=finished_at,
    )
    event = EventRecord(
        component="explicit_rule_deduction",
        event_type="reasoning.horn_closure_computed",
        event_id=event_id,
        occurred_at=finished_at,
        task_id=task_id,
        correlation_id=correlation,
        message=f"Explicit rule closure computed: {len(result.derived_facts)} derived facts",
        payload={
            "operation_id": operation_id,
            "verification_id": verification_id,
            "input_fact_count": len(result.initial_facts),
            "final_fact_count": len(result.facts),
            "derivation_count": len(result.derivations),
            "metrics": result.metrics.to_dict(),
            "verification_status": VerificationStatus.PASSED.value,
        },
        provenance_ids=(provenance_id,),
    )
    operation = OperationRecord(
        task_id=task_id,
        engine_id="origin.explicit_rule_deduction",
        engine_version="0.1.0",
        algorithm="bounded_round_based_positive_horn_forward_chaining",
        operation_id=operation_id,
        status=OperationStatus.SUCCEEDED,
        created_at=started_at,
        started_at=started_at,
        finished_at=finished_at,
        input_hashes=(input_hash,),
        result_hash=result_hash,
        arguments={
            "input_fact_count": len(result.initial_facts),
            "rule_count": len(result.rules),
            "limits": input_payload["limits"],
        },
        preconditions=(
            "facts_are_ground_typed_atoms",
            "rules_are_positive_range_restricted_horn_clauses",
            "resource_limits_respected",
        ),
        counters=result.metrics.to_dict(),
        deterministic=True,
        output=output_payload,
        verification_ids=(verification_id,),
        provenance_ids=(provenance_id,),
        event_ids=(event_id,),
    )
    return AuditedDeduction(
        result=result,
        operation=operation,
        verification=verification,
        provenance=provenance,
        event=event,
    )


__all__ = [
    "AuditedDeduction",
    "DeductionAuditError",
    "deduce_audited",
    "verify_deduction_result",
]
