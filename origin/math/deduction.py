"""Bounded forward chaining for explicit, range-restricted Horn rules.

The engine consumes typed Atom and Rule records only. It does not parse or
execute free-form text, evaluate code, load models, or perform negation.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Iterable, Iterator, Mapping, Sequence


_IDENTIFIER = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
_VARIABLE = re.compile(r"^\?[A-Za-z][A-Za-z0-9_]{0,63}$")


class DeductionError(ValueError):
    """Base class for explicit rule deduction errors."""


class DeductionSyntaxError(DeductionError):
    """Raised when facts or rules violate the supported Horn-clause contract."""


class DeductionLimitError(DeductionError):
    """Raised when a deterministic deduction budget is exhausted."""


@dataclass(frozen=True, slots=True)
class Atom:
    """A predicate application whose terms are constants or ?variables."""

    predicate: str
    arguments: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.predicate, str) or not _IDENTIFIER.fullmatch(self.predicate):
            raise DeductionSyntaxError("predicate must be an ASCII identifier of 1..64 characters.")
        if isinstance(self.arguments, (str, bytes)) or not isinstance(self.arguments, Sequence):
            raise DeductionSyntaxError("arguments must be a sequence of terms.")
        arguments = tuple(self.arguments)
        for term in arguments:
            if not isinstance(term, str) or not (
                _IDENTIFIER.fullmatch(term) or _VARIABLE.fullmatch(term)
            ):
                raise DeductionSyntaxError(
                    f"term {term!r} must be an ASCII constant or ?variable."
                )
        object.__setattr__(self, "arguments", arguments)

    @property
    def variables(self) -> frozenset[str]:
        return frozenset(term for term in self.arguments if _VARIABLE.fullmatch(term))

    @property
    def is_ground(self) -> bool:
        return not self.variables

    def substitute(self, bindings: Mapping[str, str]) -> Atom:
        output: list[str] = []
        for term in self.arguments:
            if _VARIABLE.fullmatch(term):
                if term not in bindings:
                    raise DeductionSyntaxError(f"variable {term!r} has no binding.")
                output.append(bindings[term])
            else:
                output.append(term)
        return Atom(self.predicate, tuple(output))

    def canonical(self) -> str:
        return json.dumps(
            [self.predicate, list(self.arguments)],
            ensure_ascii=True,
            separators=(",", ":"),
        )

    def to_dict(self) -> dict[str, object]:
        return {"predicate": self.predicate, "arguments": list(self.arguments)}


@dataclass(frozen=True, slots=True)
class Rule:
    """A positive Horn rule: premises -> conclusion, without function terms."""

    rule_id: str
    premises: tuple[Atom, ...]
    conclusion: Atom

    def __post_init__(self) -> None:
        if not isinstance(self.rule_id, str) or not _IDENTIFIER.fullmatch(self.rule_id):
            raise DeductionSyntaxError("rule_id must be an ASCII identifier of 1..64 characters.")
        if isinstance(self.premises, (str, bytes)) or not isinstance(self.premises, Sequence):
            raise DeductionSyntaxError("rule premises must be a sequence of Atom records.")
        premises = tuple(self.premises)
        if not premises:
            raise DeductionSyntaxError("rules must contain at least one premise.")
        if any(not isinstance(item, Atom) for item in premises):
            raise DeductionSyntaxError("every rule premise must be an Atom.")
        if not isinstance(self.conclusion, Atom):
            raise DeductionSyntaxError("rule conclusion must be an Atom.")
        bound_variables = frozenset().union(*(item.variables for item in premises))
        unbound = self.conclusion.variables - bound_variables
        if unbound:
            raise DeductionSyntaxError(
                "rule conclusion contains variables absent from premises: "
                + ", ".join(sorted(unbound))
            )
        object.__setattr__(self, "premises", premises)


@dataclass(frozen=True, slots=True)
class DeductionLimits:
    max_facts: int = 4096
    max_rules: int = 256
    max_rule_premises: int = 16
    max_atom_arity: int = 16
    max_total_terms: int = 65536
    max_rounds: int = 128
    max_rule_matches: int = 65536
    max_rule_applications: int = 32768
    max_derivations: int = 4096

    def __post_init__(self) -> None:
        for name in (
            "max_facts",
            "max_rules",
            "max_rule_premises",
            "max_atom_arity",
            "max_total_terms",
            "max_rounds",
            "max_rule_matches",
            "max_rule_applications",
            "max_derivations",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer.")


@dataclass(frozen=True, slots=True)
class FactRecord:
    fact_id: str
    atom: Atom
    origin: str
    derivation_step_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.fact_id, str) or not self.fact_id:
            raise DeductionSyntaxError("fact_id must be non-empty.")
        if not isinstance(self.atom, Atom) or not self.atom.is_ground:
            raise DeductionSyntaxError("FactRecord requires a ground Atom.")
        if self.origin not in {"input", "derived"}:
            raise DeductionSyntaxError("fact origin must be input or derived.")
        if self.origin == "input" and self.derivation_step_id is not None:
            raise DeductionSyntaxError("input facts cannot have a derivation step.")
        if self.origin == "derived" and not self.derivation_step_id:
            raise DeductionSyntaxError("derived facts require a derivation step id.")

    def to_dict(self) -> dict[str, object]:
        return {
            "fact_id": self.fact_id,
            "atom": self.atom.to_dict(),
            "origin": self.origin,
            "derivation_step_id": self.derivation_step_id,
        }


@dataclass(frozen=True, slots=True)
class DerivationStep:
    step_id: str
    round_number: int
    rule_id: str
    bindings: tuple[tuple[str, str], ...]
    premise_fact_ids: tuple[str, ...]
    conclusion_fact_id: str

    def __post_init__(self) -> None:
        if not self.step_id or not self.rule_id or not self.conclusion_fact_id:
            raise DeductionSyntaxError("derivation step identifiers must be non-empty.")
        if isinstance(self.round_number, bool) or not isinstance(self.round_number, int) or self.round_number < 1:
            raise DeductionSyntaxError("round_number must be a positive integer.")
        bindings = tuple(tuple(pair) for pair in self.bindings)
        if any(len(pair) != 2 for pair in bindings):
            raise DeductionSyntaxError("each binding must contain a variable and a value.")
        if len({key for key, _value in bindings}) != len(bindings):
            raise DeductionSyntaxError("derivation step contains duplicate bindings.")
        if any(not _VARIABLE.fullmatch(key) or not _IDENTIFIER.fullmatch(value) for key, value in bindings):
            raise DeductionSyntaxError("derivation step contains an invalid binding.")
        object.__setattr__(self, "bindings", tuple(sorted(bindings)))
        object.__setattr__(self, "premise_fact_ids", tuple(self.premise_fact_ids))

    def to_dict(self) -> dict[str, object]:
        return {
            "step_id": self.step_id,
            "round_number": self.round_number,
            "rule_id": self.rule_id,
            "bindings": dict(self.bindings),
            "premise_fact_ids": list(self.premise_fact_ids),
            "conclusion_fact_id": self.conclusion_fact_id,
        }


@dataclass(frozen=True, slots=True)
class RuleMatchTrace:
    """One actual attempt to unify a Horn premise with a known fact."""

    sequence: int
    round_number: int
    rule_id: str
    premise_index: int
    pattern: Atom
    candidate_fact_id: str
    candidate_atom: Atom
    bindings_before: tuple[tuple[str, str], ...]
    matched: bool
    bindings_after: tuple[tuple[str, str], ...] | None
    reason: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "bindings_before", tuple(sorted(tuple(item) for item in self.bindings_before)))
        if self.bindings_after is not None:
            object.__setattr__(self, "bindings_after", tuple(sorted(tuple(item) for item in self.bindings_after)))

    def to_dict(self) -> dict[str, object]:
        return {
            "sequence": self.sequence,
            "round_number": self.round_number,
            "rule_id": self.rule_id,
            "premise_index": self.premise_index,
            "pattern": self.pattern.to_dict(),
            "candidate_fact_id": self.candidate_fact_id,
            "candidate_atom": self.candidate_atom.to_dict(),
            "bindings_before": dict(self.bindings_before),
            "matched": self.matched,
            "bindings_after": dict(self.bindings_after) if self.bindings_after is not None else None,
            "reason": self.reason,
        }


_MAX_RULE_MATCH_TRACE_RECORDS = 128
_MAX_RULE_MATCH_TRACE_RECORD_BYTES = 4096
_MAX_RULE_MATCH_TRACE_TOTAL_BYTES = 65_536


@dataclass(frozen=True, slots=True)
class DeductionMetrics:
    initial_fact_count: int
    rule_count: int
    program_atom_count: int
    program_term_count: int
    max_atom_arity: int
    final_fact_count: int
    derivation_count: int
    rounds: int
    rule_match_attempts: int
    successful_rule_applications: int

    def to_dict(self) -> dict[str, int]:
        return {
            "initial_fact_count": self.initial_fact_count,
            "rule_count": self.rule_count,
            "program_atom_count": self.program_atom_count,
            "program_term_count": self.program_term_count,
            "max_atom_arity": self.max_atom_arity,
            "final_fact_count": self.final_fact_count,
            "derivation_count": self.derivation_count,
            "rounds": self.rounds,
            "rule_match_attempts": self.rule_match_attempts,
            "successful_rule_applications": self.successful_rule_applications,
        }


@dataclass(frozen=True, slots=True)
class DeductionResult:
    initial_facts: tuple[Atom, ...]
    rules: tuple[Rule, ...]
    facts: tuple[FactRecord, ...]
    derivations: tuple[DerivationStep, ...]
    metrics: DeductionMetrics
    rule_match_trace: tuple[RuleMatchTrace, ...] = ()
    rule_match_trace_omitted_count: int = 0
    rule_match_trace_total_count: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "rule_match_trace", tuple(self.rule_match_trace))
        if any(not isinstance(item, RuleMatchTrace) for item in self.rule_match_trace):
            raise DeductionSyntaxError("rule_match_trace must contain RuleMatchTrace records.")
        for name in ("rule_match_trace_omitted_count", "rule_match_trace_total_count"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise DeductionSyntaxError(f"{name} must be a non-negative integer.")
        if self.rule_match_trace_total_count != len(self.rule_match_trace) + self.rule_match_trace_omitted_count:
            raise DeductionSyntaxError("rule match trace total must equal recorded plus omitted attempts.")
        if any(item.sequence != index for index, item in enumerate(self.rule_match_trace, start=1)):
            raise DeductionSyntaxError("recorded rule match trace must be a contiguous prefix.")

    def contains(self, atom: Atom) -> bool:
        if not isinstance(atom, Atom) or not atom.is_ground:
            raise ValueError("query must be a ground Atom.")
        return any(item.atom == atom for item in self.facts)

    @property
    def derived_facts(self) -> tuple[FactRecord, ...]:
        return tuple(item for item in self.facts if item.origin == "derived")

    def to_dict(self) -> dict[str, object]:
        return {
            "initial_facts": [item.to_dict() for item in self.initial_facts],
            "rules": [
                {
                    "rule_id": rule.rule_id,
                    "premises": [item.to_dict() for item in rule.premises],
                    "conclusion": rule.conclusion.to_dict(),
                }
                for rule in self.rules
            ],
            "facts": [item.to_dict() for item in self.facts],
            "derivations": [item.to_dict() for item in self.derivations],
            "metrics": self.metrics.to_dict(),
            "rule_match_trace": [item.to_dict() for item in self.rule_match_trace],
            "rule_match_trace_omitted_count": self.rule_match_trace_omitted_count,
            "rule_match_trace_total_count": self.rule_match_trace_total_count,
        }


def fact_identifier(atom: Atom) -> str:
    if not isinstance(atom, Atom) or not atom.is_ground:
        raise ValueError("fact identifiers require a ground Atom.")
    digest = hashlib.sha256(atom.canonical().encode("utf-8")).hexdigest()
    return "fact_" + digest


def _check_program(
    facts: Sequence[Atom], rules: Sequence[Rule], limits: DeductionLimits
) -> tuple[tuple[Atom, ...], tuple[Rule, ...]]:
    if isinstance(facts, (str, bytes)) or not isinstance(facts, Sequence):
        raise DeductionSyntaxError("facts must be a sequence of Atom records.")
    if isinstance(rules, (str, bytes)) or not isinstance(rules, Sequence):
        raise DeductionSyntaxError("rules must be a sequence of Rule records.")
    fact_items = tuple(facts)
    rule_items = tuple(rules)
    if len(fact_items) > limits.max_facts:
        raise DeductionLimitError(f"initial fact count exceeds limit {limits.max_facts}.")
    if len(rule_items) > limits.max_rules:
        raise DeductionLimitError(f"rule count exceeds limit {limits.max_rules}.")
    if any(not isinstance(item, Atom) for item in fact_items):
        raise DeductionSyntaxError("every input fact must be an Atom.")
    if any(not item.is_ground for item in fact_items):
        raise DeductionSyntaxError("input facts must be ground; variables are rule-only.")
    if any(not isinstance(item, Rule) for item in rule_items):
        raise DeductionSyntaxError("every rule must be a Rule record.")
    if len({item.canonical() for item in fact_items}) != len(fact_items):
        raise DeductionSyntaxError("duplicate input facts are not allowed.")
    if len({item.rule_id for item in rule_items}) != len(rule_items):
        raise DeductionSyntaxError("rule_id values must be unique.")
    for rule in rule_items:
        if len(rule.premises) > limits.max_rule_premises:
            raise DeductionLimitError(
                f"rule {rule.rule_id!r} has more than {limits.max_rule_premises} premises."
            )

    program_atoms = [
        *fact_items,
        *(
            atom
            for rule in rule_items
            for atom in (*rule.premises, rule.conclusion)
        ),
    ]
    total_terms = 0
    for atom in program_atoms:
        arity = len(atom.arguments)
        if arity > limits.max_atom_arity:
            raise DeductionLimitError(
                f"atom arity {arity} exceeds limit {limits.max_atom_arity}."
            )
        total_terms += arity
        if total_terms > limits.max_total_terms:
            raise DeductionLimitError(
                f"program term count exceeds limit {limits.max_total_terms}."
            )

    arities: dict[str, int] = {}

    def register(atom: Atom) -> None:
        previous = arities.setdefault(atom.predicate, len(atom.arguments))
        if previous != len(atom.arguments):
            raise DeductionSyntaxError(
                f"predicate {atom.predicate!r} is used with inconsistent arity."
            )

    for fact in fact_items:
        register(fact)
    for rule in rule_items:
        for atom in (*rule.premises, rule.conclusion):
            register(atom)

    ordered_facts = tuple(sorted(fact_items, key=Atom.canonical))
    ordered_rules = tuple(sorted(rule_items, key=lambda item: item.rule_id))
    return ordered_facts, ordered_rules


@dataclass(slots=True)
class _Budget:
    match_attempts: int = 0
    applications: int = 0


def _unify_with_reason(
    pattern: Atom, fact: Atom, bindings: Mapping[str, str]
) -> tuple[dict[str, str] | None, str]:
    if pattern.predicate != fact.predicate:
        return None, "predicate_mismatch"
    if len(pattern.arguments) != len(fact.arguments):
        return None, "arity_mismatch"
    result = dict(bindings)
    for expected, actual in zip(pattern.arguments, fact.arguments, strict=True):
        if _VARIABLE.fullmatch(expected):
            bound = result.get(expected)
            if bound is None:
                result[expected] = actual
            elif bound != actual:
                return None, "variable_conflict"
        elif expected != actual:
            return None, "constant_mismatch"
    return result, "matched"


def _unify(
    pattern: Atom, fact: Atom, bindings: Mapping[str, str]
) -> dict[str, str] | None:
    return _unify_with_reason(pattern, fact, bindings)[0]


@dataclass(slots=True)
class _RuleMatchTraceCollector:
    records: list[RuleMatchTrace] = field(default_factory=list)
    total_count: int = 0
    omitted_count: int = 0
    encoded_bytes: int = 0
    closed: bool = False

    def record(
        self,
        *,
        round_number: int,
        rule: Rule,
        premise_index: int,
        pattern: Atom,
        candidate: FactRecord,
        bindings_before: Mapping[str, str],
        updated: Mapping[str, str] | None,
        reason: str,
    ) -> None:
        self.total_count += 1
        item = RuleMatchTrace(
            sequence=self.total_count,
            round_number=round_number,
            rule_id=rule.rule_id,
            premise_index=premise_index,
            pattern=pattern,
            candidate_fact_id=candidate.fact_id,
            candidate_atom=candidate.atom,
            bindings_before=tuple(bindings_before.items()),
            matched=updated is not None,
            bindings_after=tuple(updated.items()) if updated is not None else None,
            reason=reason,
        )
        encoded = json.dumps(item.to_dict(), ensure_ascii=True, sort_keys=True, separators=(",", ":"))
        item_bytes = len(encoded.encode("utf-8"))
        if (
            self.closed
            or len(self.records) >= _MAX_RULE_MATCH_TRACE_RECORDS
            or item_bytes > _MAX_RULE_MATCH_TRACE_RECORD_BYTES
            or self.encoded_bytes + item_bytes > _MAX_RULE_MATCH_TRACE_TOTAL_BYTES
        ):
            self.omitted_count += 1
            self.closed = True
        else:
            self.records.append(item)
            self.encoded_bytes += item_bytes


def _matches(
    rule: Rule,
    known: Sequence[FactRecord],
    budget: _Budget,
    limits: DeductionLimits,
    trace: _RuleMatchTraceCollector,
    round_number: int,
) -> Iterator[tuple[dict[str, str], tuple[str, ...]]]:
    def visit(
        index: int,
        bindings: dict[str, str],
        premise_ids: tuple[str, ...],
    ) -> Iterator[tuple[dict[str, str], tuple[str, ...]]]:
        if index == len(rule.premises):
            budget.applications += 1
            if budget.applications > limits.max_rule_applications:
                raise DeductionLimitError(
                    f"rule application count exceeds limit {limits.max_rule_applications}."
                )
            yield bindings, premise_ids
            return
        pattern = rule.premises[index]
        for candidate in known:
            budget.match_attempts += 1
            if budget.match_attempts > limits.max_rule_matches:
                raise DeductionLimitError(
                    f"rule match attempts exceed limit {limits.max_rule_matches}."
                )
            before = dict(bindings)
            updated, reason = _unify_with_reason(pattern, candidate.atom, bindings)
            trace.record(
                round_number=round_number,
                rule=rule,
                premise_index=index,
                pattern=pattern,
                candidate=candidate,
                bindings_before=before,
                updated=updated,
                reason=reason,
            )
            if updated is not None:
                yield from visit(
                    index + 1,
                    updated,
                    premise_ids + (candidate.fact_id,),
                )

    yield from visit(0, {}, ())


def deduce(
    facts: Sequence[Atom],
    rules: Sequence[Rule],
    *,
    limits: DeductionLimits | None = None,
) -> DeductionResult:
    """Compute the least positive Horn closure by bounded, round-based chaining."""
    active_limits = limits or DeductionLimits()
    initial_facts, ordered_rules = _check_program(facts, rules, active_limits)
    records: list[FactRecord] = [
        FactRecord(fact_identifier(atom), atom, "input") for atom in initial_facts
    ]
    known_by_atom = {record.atom: record for record in records}
    budget = _Budget()
    trace = _RuleMatchTraceCollector()
    derivations: list[DerivationStep] = []
    rounds = 0

    while ordered_rules:
        if rounds >= active_limits.max_rounds:
            # If the preceding round added facts, another round is needed to
            # establish closure. Do not silently return an incomplete result.
            raise DeductionLimitError(
                f"forward-chaining rounds exceed limit {active_limits.max_rounds}."
            )
        rounds += 1
        snapshot = tuple(sorted(records, key=lambda item: item.atom.canonical()))
        proposed: dict[str, tuple[Atom, Rule, dict[str, str], tuple[str, ...]]] = {}

        for rule in ordered_rules:
            for bindings, premise_ids in _matches(
                rule, snapshot, budget, active_limits, trace, rounds,
            ):
                conclusion = rule.conclusion.substitute(bindings)
                if not conclusion.is_ground:
                    raise DeductionSyntaxError("rule produced a non-ground conclusion.")
                if conclusion in known_by_atom:
                    continue
                canonical = conclusion.canonical()
                if canonical not in proposed:
                    proposed[canonical] = (conclusion, rule, bindings, premise_ids)

        if not proposed:
            break
        if len(records) + len(proposed) > active_limits.max_facts:
            raise DeductionLimitError(
                f"derived fact count would exceed limit {active_limits.max_facts}."
            )
        if len(derivations) + len(proposed) > active_limits.max_derivations:
            raise DeductionLimitError(
                f"derivation count would exceed limit {active_limits.max_derivations}."
            )

        for canonical in sorted(proposed):
            atom, rule, bindings, premise_ids = proposed[canonical]
            step_id = f"step_{len(derivations) + 1:06d}"
            record = FactRecord(
                fact_identifier(atom), atom, "derived", step_id
            )
            step = DerivationStep(
                step_id=step_id,
                round_number=rounds,
                rule_id=rule.rule_id,
                bindings=tuple(bindings.items()),
                premise_fact_ids=premise_ids,
                conclusion_fact_id=record.fact_id,
            )
            records.append(record)
            known_by_atom[atom] = record
            derivations.append(step)

    program_atoms = [
        *initial_facts,
        *(
            atom
            for rule in ordered_rules
            for atom in (*rule.premises, rule.conclusion)
        ),
    ]
    metrics = DeductionMetrics(
        initial_fact_count=len(initial_facts),
        rule_count=len(ordered_rules),
        program_atom_count=len(program_atoms),
        program_term_count=sum(len(atom.arguments) for atom in program_atoms),
        max_atom_arity=max((len(atom.arguments) for atom in program_atoms), default=0),
        final_fact_count=len(records),
        derivation_count=len(derivations),
        rounds=rounds,
        rule_match_attempts=budget.match_attempts,
        successful_rule_applications=budget.applications,
    )
    return DeductionResult(
        initial_facts=initial_facts,
        rules=ordered_rules,
        facts=tuple(records),
        derivations=tuple(derivations),
        metrics=metrics,
        rule_match_trace=tuple(trace.records),
        rule_match_trace_omitted_count=trace.omitted_count,
        rule_match_trace_total_count=trace.total_count,
    )


__all__ = [
    "Atom",
    "DeductionError",
    "DeductionLimitError",
    "DeductionMetrics",
    "DeductionResult",
    "DeductionSyntaxError",
    "DeductionLimits",
    "DerivationStep",
    "FactRecord",
    "RuleMatchTrace",
    "Rule",
    "deduce",
    "fact_identifier",
]
