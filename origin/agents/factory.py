"""Safe declarative Agent Factory v0.

Candidates are JSON specifications only. This module never executes code from a
candidate, Markdown skill, or user-supplied test definition. Regression suites
are a fixed allowlist of repository-owned benchmark runners.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping
from uuid import uuid4

from ..core.events import DurableEventBus
from ..core.models import EventRecord, ProvenanceRecord, ProvenanceType
from ..core.reasoning import CapabilityRegistry, validate_request
from ..core.storage import SQLiteStore


AGENT_SPEC_FORMAT_VERSION = "1.0.0"
MAX_AGENT_SPEC_BYTES = 65_536
MAX_CANDIDATE_RECORD_BYTES = 1_000_000
_AGENT_ID_RE = re.compile(r"^[a-z][a-z0-9._-]{1,63}$")
_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_CONTRACT_TYPES = {"object", "array", "string", "integer", "number", "boolean"}
_SPEC_FIELDS = {
    "format_version", "agent_id", "name", "version", "description", "purpose",
    "autonomy_level", "memory_policy", "capabilities", "skill_refs",
    "input_contract", "output_contract", "budgets",
}
_BUDGET_FIELDS = {"max_operations", "max_input_bytes", "max_output_bytes"}
_MAX_AGENT_CONTRACT_VALIDATION_NODES = 4096


class AgentFactoryError(RuntimeError):
    """Base error for candidate lifecycle and persistence operations."""


class CandidateNotFoundError(AgentFactoryError):
    """The requested candidate does not exist."""


class CandidateConflictError(AgentFactoryError):
    """A candidate ID or immutable active version conflicts with stored content."""


class CandidateTransitionError(AgentFactoryError):
    """The requested candidate lifecycle transition is not allowed."""


class CandidateStatus(str, Enum):
    DRAFT = "draft"
    VALIDATING = "validation"
    TESTING = "tests"
    TESTED = "tested"
    APPROVED = "approved"
    ACTIVE = "active"
    REJECTED = "rejected"
    BLOCKED = "blocked"
    ROLLED_BACK = "rolled_back"


_ALLOWED_TRANSITIONS = {
    CandidateStatus.DRAFT: {CandidateStatus.VALIDATING, CandidateStatus.REJECTED},
    CandidateStatus.VALIDATING: {CandidateStatus.TESTING, CandidateStatus.BLOCKED, CandidateStatus.REJECTED},
    CandidateStatus.TESTING: {CandidateStatus.TESTED, CandidateStatus.BLOCKED, CandidateStatus.REJECTED},
    CandidateStatus.TESTED: {CandidateStatus.APPROVED, CandidateStatus.REJECTED},
    CandidateStatus.APPROVED: {CandidateStatus.ACTIVE, CandidateStatus.REJECTED},
    CandidateStatus.ACTIVE: {CandidateStatus.ROLLED_BACK},
    CandidateStatus.ROLLED_BACK: {CandidateStatus.ACTIVE},
    CandidateStatus.BLOCKED: {CandidateStatus.REJECTED},
    CandidateStatus.REJECTED: set(),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key!r}.")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"Non-finite JSON number {value!r} is not allowed.")


def _loads_strict(value: str) -> Any:
    return json.loads(
        value,
        object_pairs_hook=_reject_duplicate_pairs,
        parse_constant=_reject_json_constant,
    )


def _freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    return value


def _thaw(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _thaw(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw(item) for item in value]
    return value


def _text(value: Any, field: str, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip() or len(value) > maximum:
        raise AgentFactoryError(f"{field} must be a non-empty trimmed string (max {maximum}).")
    return value


def _identifier(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _AGENT_ID_RE.fullmatch(value):
        raise AgentFactoryError(f"{field} must match {_AGENT_ID_RE.pattern}.")
    return value


def _object(value: Any, field: str, allowed: set[str], required: set[str] | None = None) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise AgentFactoryError(f"{field} must be a JSON object.")
    unknown = set(value) - allowed
    missing = (required or set()) - set(value)
    if unknown:
        raise AgentFactoryError(f"{field} has unknown fields: {', '.join(sorted(unknown))}.")
    if missing:
        raise AgentFactoryError(f"{field} is missing fields: {', '.join(sorted(missing))}.")
    return value


def _validate_contract(contract: Any, field: str, *, depth: int = 0, budget: list[int] | None = None) -> dict[str, Any]:
    if budget is None:
        budget = [0]
    budget[0] += 1
    if budget[0] > 512 or depth > 12:
        raise AgentFactoryError(f"{field} exceeds contract complexity limits.")
    allowed = {
        "type", "description", "required", "properties", "items", "enum",
        "maxLength", "maxItems", "minimum", "maximum", "additionalProperties",
    }
    item = _object(contract, field, allowed, {"type"})
    if not isinstance(item["type"], str) or item["type"] not in _CONTRACT_TYPES:
        raise AgentFactoryError(f"{field}.type is unsupported.")
    if "description" in item:
        _text(item["description"], f"{field}.description", 500)
    if "required" in item and item["type"] != "object":
        raise AgentFactoryError(f"{field}.required is valid only for object contracts.")
    if "additionalProperties" in item and (item["type"] != "object" or not isinstance(item["additionalProperties"], bool)):
        raise AgentFactoryError(f"{field}.additionalProperties must be boolean on object contracts.")
    if "maxLength" in item and item["type"] != "string":
        raise AgentFactoryError(f"{field}.maxLength is valid only for string contracts.")
    if "maxItems" in item and item["type"] != "array":
        raise AgentFactoryError(f"{field}.maxItems is valid only for array contracts.")
    if any(key in item for key in ("minimum", "maximum")) and item["type"] not in {"integer", "number"}:
        raise AgentFactoryError(f"{field}.minimum/maximum are valid only for numeric contracts.")
    if "required" in item:
        required = item["required"]
        if not isinstance(required, list) or len(required) > 64 or any(
            not isinstance(name, str) or not _AGENT_ID_RE.fullmatch(name) for name in required
        ) or len(set(required)) != len(required):
            raise AgentFactoryError(f"{field}.required must be a unique array of identifiers.")
    if "properties" in item:
        properties = item["properties"]
        if item["type"] != "object" or not isinstance(properties, dict) or len(properties) > 64:
            raise AgentFactoryError(f"{field}.properties is valid only for bounded object contracts.")
        for name, child in properties.items():
            _identifier(name, f"{field}.property")
            _validate_contract(child, f"{field}.properties.{name}", depth=depth + 1, budget=budget)
        if set(item.get("required", [])) - set(properties):
            raise AgentFactoryError(f"{field}.required references an unknown property.")
    if "items" in item:
        if item["type"] != "array":
            raise AgentFactoryError(f"{field}.items is valid only for array contracts.")
        _validate_contract(item["items"], f"{field}.items", depth=depth + 1, budget=budget)
    if "enum" in item:
        enum = item["enum"]
        if not isinstance(enum, list) or not 1 <= len(enum) <= 64:
            raise AgentFactoryError(f"{field}.enum must contain 1–64 values.")
        if len({_canonical(value) for value in enum}) != len(enum):
            raise AgentFactoryError(f"{field}.enum values must be unique.")
    for key, low, high in (("maxLength", 0, 65_536), ("maxItems", 0, 4096)):
        if key in item and (isinstance(item[key], bool) or not isinstance(item[key], int) or not low <= item[key] <= high):
            raise AgentFactoryError(f"{field}.{key} is outside its allowed range.")
    for key in ("minimum", "maximum"):
        if key in item and (
            isinstance(item[key], bool) or not isinstance(item[key], (int, float))
            or not math.isfinite(item[key])
        ):
            raise AgentFactoryError(f"{field}.{key} must be a finite number.")
    if "minimum" in item and "maximum" in item and item["minimum"] > item["maximum"]:
        raise AgentFactoryError(f"{field}.minimum cannot exceed maximum.")
    return item


@dataclass(frozen=True, slots=True)
class CapabilityReference:
    capability_id: str
    version: str
    scope: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"capability_id": self.capability_id, "version": self.version,
                "scope": list(self.scope)}


@dataclass(frozen=True, slots=True)
class SkillReference:
    skill_id: str
    version: str
    sha256: str

    def to_dict(self) -> dict[str, str]:
        return {"skill_id": self.skill_id, "version": self.version, "sha256": self.sha256}


@dataclass(frozen=True, slots=True)
class AgentSpec:
    agent_id: str
    name: str
    version: str
    description: str
    purpose: str
    autonomy_level: str
    memory_policy: Mapping[str, Any]
    capabilities: tuple[CapabilityReference, ...]
    skill_refs: tuple[SkillReference, ...]
    input_contract: Mapping[str, Any]
    output_contract: Mapping[str, Any]
    budgets: Mapping[str, int]
    spec_sha256: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "format_version": AGENT_SPEC_FORMAT_VERSION,
            "agent_id": self.agent_id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "purpose": self.purpose,
            "autonomy_level": self.autonomy_level,
            "memory_policy": _thaw(self.memory_policy),
            "capabilities": [item.to_dict() for item in self.capabilities],
            "skill_refs": [item.to_dict() for item in self.skill_refs],
            "input_contract": _thaw(self.input_contract),
            "output_contract": _thaw(self.output_contract),
            "budgets": dict(self.budgets),
        }


@dataclass(frozen=True, slots=True)
class CandidateTransition:
    from_status: str | None
    to_status: str
    at: str
    actor: str
    reason: str

    def to_dict(self) -> dict[str, str | None]:
        return {
            "from_status": self.from_status, "to_status": self.to_status,
            "at": self.at, "actor": self.actor, "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class AgentCandidate:
    candidate_id: str
    spec: AgentSpec
    status: CandidateStatus
    created_at: str
    updated_at: str
    transitions: tuple[CandidateTransition, ...] = ()
    validation_report: Mapping[str, Any] | None = None
    approved_by: str | None = None
    approval_note: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "spec": self.spec.to_dict(),
            "status": self.status.value,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "transitions": [item.to_dict() for item in self.transitions],
            "validation_report": _thaw(self.validation_report) if self.validation_report is not None else None,
            "approved_by": self.approved_by,
            "approval_note": self.approval_note,
        }



def _validate_open_json(value: Any, field: str, *, depth: int, budget: list[int]) -> None:
    budget[0] += 1
    if budget[0] > _MAX_AGENT_CONTRACT_VALIDATION_NODES or depth > 16:
        raise AgentFactoryError(f"{field} exceeds the contract validation complexity limit.")
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise AgentFactoryError(f"{field} must contain only finite JSON numbers.")
        return
    if isinstance(value, list):
        for index, child in enumerate(value):
            _validate_open_json(child, f"{field}[{index}]", depth=depth + 1, budget=budget)
        return
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str):
                raise AgentFactoryError(f"{field} object keys must be strings.")
            _validate_open_json(child, f"{field}.{key}", depth=depth + 1, budget=budget)
        return
    raise AgentFactoryError(f"{field} contains a non-JSON value.")


def _validate_contract_value(contract: Mapping[str, Any], value: Any, field: str, *,
                             depth: int = 0, budget: list[int] | None = None) -> None:
    """Validate JSON data against the deliberately small Agent Factory contract subset."""
    if budget is None:
        budget = [0]
    budget[0] += 1
    if budget[0] > _MAX_AGENT_CONTRACT_VALIDATION_NODES or depth > 16:
        raise AgentFactoryError(f"{field} exceeds the contract validation complexity limit.")
    kind = contract["type"]
    if kind == "object":
        if not isinstance(value, dict):
            raise AgentFactoryError(f"{field} must be an object.")
        properties = contract.get("properties", {})
        unknown = set(value) - set(properties)
        if unknown and not contract.get("additionalProperties", False):
            raise AgentFactoryError(f"{field} contains unknown fields: {', '.join(sorted(unknown))}.")
        if unknown:
            for key in sorted(unknown):
                _validate_open_json(value[key], f"{field}.{key}", depth=depth + 1, budget=budget)
        missing = set(contract.get("required", [])) - set(value)
        if missing:
            raise AgentFactoryError(f"{field} is missing required fields: {', '.join(sorted(missing))}.")
        for key, child in value.items():
            if key in properties:
                _validate_contract_value(properties[key], child, f"{field}.{key}",
                                         depth=depth + 1, budget=budget)
            else:
                _validate_open_json(child, f"{field}.{key}", depth=depth + 1, budget=budget)
    elif kind == "array":
        if not isinstance(value, list):
            raise AgentFactoryError(f"{field} must be an array.")
        if "maxItems" in contract and len(value) > contract["maxItems"]:
            raise AgentFactoryError(f"{field} exceeds maxItems.")
        if "items" in contract:
            for index, child_value in enumerate(value):
                _validate_contract_value(contract["items"], child_value, f"{field}[{index}]",
                                         depth=depth + 1, budget=budget)
    elif kind == "string":
        if not isinstance(value, str):
            raise AgentFactoryError(f"{field} must be a string.")
        if "maxLength" in contract and len(value) > contract["maxLength"]:
            raise AgentFactoryError(f"{field} exceeds maxLength.")
    elif kind == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            raise AgentFactoryError(f"{field} must be an integer.")
    elif kind == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise AgentFactoryError(f"{field} must be a finite number.")
    elif kind == "boolean":
        if not isinstance(value, bool):
            raise AgentFactoryError(f"{field} must be a boolean.")
    if "enum" in contract and _canonical(value) not in {_canonical(item) for item in contract["enum"]}:
        raise AgentFactoryError(f"{field} is not one of the allowed enum values.")
    if kind in {"integer", "number"}:
        if "minimum" in contract and value < contract["minimum"]:
            raise AgentFactoryError(f"{field} is below minimum.")
        if "maximum" in contract and value > contract["maximum"]:
            raise AgentFactoryError(f"{field} exceeds maximum.")


def _resolve_input_references(value: Any, inputs: Mapping[str, Any], *,
                              depth: int = 0, budget: list[int] | None = None) -> Any:
    """Resolve only explicit {$input: 'field.path'} placeholders in declarative arguments."""
    if budget is None:
        budget = [0]
    budget[0] += 1
    if budget[0] > 2048 or depth > 16:
        raise AgentFactoryError("Input reference expansion exceeds the configured complexity limit.")
    if isinstance(value, dict):
        if "$input" in value:
            if set(value) != {"$input"}:
                raise AgentFactoryError("An input reference must contain only the $input key.")
            path = _text(value["$input"], "$input", 256)
            current: Any = inputs
            for part in path.split("."):
                if not part or not isinstance(current, dict) or part not in current:
                    raise AgentFactoryError(f"Input reference {path!r} does not resolve.")
                current = current[part]
            return current
        return {
            key: _resolve_input_references(child, inputs, depth=depth + 1, budget=budget)
            for key, child in value.items()
        }
    if isinstance(value, list):
        return [
            _resolve_input_references(child, inputs, depth=depth + 1, budget=budget)
            for child in value
        ]
    return value

def _parse_spec(data: Any) -> AgentSpec:
    item = _object(data, "agent_spec", _SPEC_FIELDS, _SPEC_FIELDS)
    if item["format_version"] != AGENT_SPEC_FORMAT_VERSION:
        raise AgentFactoryError("Unsupported agent spec format_version.")
    agent_id = _identifier(item["agent_id"], "agent_id")
    name = _text(item["name"], "name", 100)
    description = _text(item["description"], "description", 1000)
    purpose = _text(item["purpose"], "purpose", 2000)
    version = _text(item["version"], "version", 64)
    if not _VERSION_RE.fullmatch(version):
        raise AgentFactoryError("version must use semantic version syntax.")
    autonomy_level = item["autonomy_level"]
    if not isinstance(autonomy_level, str) or autonomy_level not in {"A0", "A1"}:
        raise AgentFactoryError("Agent Factory v0 supports only autonomy levels A0 and A1.")
    memory_policy = _object(
        item["memory_policy"], "memory_policy",
        {"mode", "max_bytes", "retention_seconds"},
        {"mode", "max_bytes", "retention_seconds"},
    )
    if not isinstance(memory_policy["mode"], str) or memory_policy["mode"] not in {"none", "task_scoped", "ephemeral"}:
        raise AgentFactoryError("memory_policy.mode must be none, task_scoped or ephemeral.")
    checked_memory: dict[str, Any] = {"mode": memory_policy["mode"]}
    for key, minimum, maximum in (
        ("max_bytes", 0, 65_536), ("retention_seconds", 0, 604_800),
    ):
        value = memory_policy[key]
        if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
            raise AgentFactoryError(f"memory_policy.{key} must be between {minimum} and {maximum}.")
        checked_memory[key] = value
    if checked_memory["mode"] == "none" and (checked_memory["max_bytes"] or checked_memory["retention_seconds"]):
        raise AgentFactoryError("memory_policy mode=none requires zero size and retention.")
    raw_capabilities = item["capabilities"]
    if not isinstance(raw_capabilities, list) or not 1 <= len(raw_capabilities) <= 16:
        raise AgentFactoryError("capabilities must contain 1–16 immutable references.")
    capabilities: list[CapabilityReference] = []
    seen_capabilities: set[str] = set()
    for index, raw in enumerate(raw_capabilities):
        ref = _object(
            raw, f"capabilities[{index}]",
            {"capability_id", "version", "scope"},
            {"capability_id", "version", "scope"},
        )
        capability_id = _text(ref["capability_id"], f"capabilities[{index}].capability_id", 128)
        capability_version = _text(ref["version"], f"capabilities[{index}].version", 64)
        raw_scope = ref["scope"]
        if not isinstance(raw_scope, list) or not 1 <= len(raw_scope) <= 16:
            raise AgentFactoryError("Each capability scope must contain 1–16 explicit entries.")
        scope = tuple(_text(value, f"capabilities[{index}].scope item", 128) for value in raw_scope)
        if len(set(scope)) != len(scope):
            raise AgentFactoryError("Capability scope entries must be unique.")
        if not _VERSION_RE.fullmatch(capability_version) or capability_id in seen_capabilities:
            raise AgentFactoryError("Capability references must have valid versions and unique IDs.")
        seen_capabilities.add(capability_id)
        capabilities.append(CapabilityReference(capability_id, capability_version, scope))
    raw_skills = item["skill_refs"]
    if not isinstance(raw_skills, list) or len(raw_skills) > 16:
        raise AgentFactoryError("skill_refs must contain at most 16 immutable references.")
    skills: list[SkillReference] = []
    seen_skills: set[str] = set()
    for index, raw in enumerate(raw_skills):
        ref = _object(raw, f"skill_refs[{index}]", {"skill_id", "version", "sha256"},
                      {"skill_id", "version", "sha256"})
        skill_id = _identifier(ref["skill_id"], f"skill_refs[{index}].skill_id")
        skill_version = _text(ref["version"], f"skill_refs[{index}].version", 64)
        digest = _text(ref["sha256"], f"skill_refs[{index}].sha256", 64)
        if not _VERSION_RE.fullmatch(skill_version) or not _SHA256_RE.fullmatch(digest) or skill_id in seen_skills:
            raise AgentFactoryError("Skill references must have valid versions/hashes and unique IDs.")
        seen_skills.add(skill_id)
        skills.append(SkillReference(skill_id, skill_version, digest))
    input_contract = _validate_contract(item["input_contract"], "input_contract")
    output_contract = _validate_contract(item["output_contract"], "output_contract")
    if input_contract["type"] != "object" or output_contract["type"] != "object":
        raise AgentFactoryError("Agent input_contract and output_contract must be objects.")
    budgets = _object(item["budgets"], "budgets", _BUDGET_FIELDS, _BUDGET_FIELDS)
    limits = {
        "max_operations": (1, 64),
        "max_input_bytes": (1, MAX_AGENT_SPEC_BYTES),
        "max_output_bytes": (1, 1_000_000),
    }
    checked_budgets: dict[str, int] = {}
    for key, (minimum, maximum) in limits.items():
        value = budgets[key]
        if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
            raise AgentFactoryError(f"budgets.{key} must be between {minimum} and {maximum}.")
        checked_budgets[key] = value
    canonical = _canonical(item)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return AgentSpec(
        agent_id=agent_id, name=name, version=version, description=description,
        purpose=purpose, autonomy_level=autonomy_level,
        memory_policy=MappingProxyType(checked_memory),
        capabilities=tuple(capabilities), skill_refs=tuple(skills),
        input_contract=_freeze(input_contract), output_contract=_freeze(output_contract),
        budgets=MappingProxyType(checked_budgets), spec_sha256=digest,
    )


def load_agent_spec(path: str | Path) -> AgentSpec:
    source = Path(path)
    try:
        raw = source.read_bytes()
    except OSError as exc:
        raise AgentFactoryError(f"Cannot read agent spec: {exc}") from exc
    if len(raw) > MAX_AGENT_SPEC_BYTES:
        raise AgentFactoryError(f"Agent spec exceeds {MAX_AGENT_SPEC_BYTES} bytes.")
    try:
        data = _loads_strict(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise AgentFactoryError(f"Agent spec must be valid UTF-8 JSON: {exc}") from exc
    return _parse_spec(data)


def _load_spec_from_data(data: Mapping[str, Any]) -> AgentSpec:
    try:
        clone = _loads_strict(_canonical(dict(data)))
    except (TypeError, ValueError) as exc:
        raise AgentFactoryError(f"Agent spec must contain JSON values only: {exc}") from exc
    if len(_canonical(clone).encode("utf-8")) > MAX_AGENT_SPEC_BYTES:
        raise AgentFactoryError(f"Agent spec exceeds {MAX_AGENT_SPEC_BYTES} bytes.")
    return _parse_spec(clone)


def _transition_from_dict(value: Mapping[str, Any]) -> CandidateTransition:
    return CandidateTransition(
        from_status=value.get("from_status"), to_status=value["to_status"],
        at=value["at"], actor=value["actor"], reason=value["reason"],
    )


def _candidate_from_dict(data: Mapping[str, Any]) -> AgentCandidate:
    spec = _parse_spec(data["spec"])
    expected_id = "candidate_" + spec.spec_sha256[:24]
    if data.get("candidate_id") != expected_id:
        raise AgentFactoryError("Candidate ID does not match its immutable spec hash.")
    try:
        status = CandidateStatus(data["status"])
    except (KeyError, ValueError, TypeError) as exc:
        raise AgentFactoryError("Candidate has an invalid lifecycle status.") from exc
    raw_transitions = data.get("transitions", [])
    if not isinstance(raw_transitions, list) or len(raw_transitions) > 64:
        raise AgentFactoryError("Candidate transition history is invalid or exceeds its limit.")
    transitions = tuple(_transition_from_dict(item) for item in raw_transitions)
    expected_status = CandidateStatus.DRAFT
    for transition in transitions:
        try:
            target = CandidateStatus(transition.to_status)
        except ValueError as exc:
            raise AgentFactoryError("Candidate history contains an unknown target status.") from exc
        if transition.from_status != expected_status.value or target not in _ALLOWED_TRANSITIONS[expected_status]:
            raise AgentFactoryError("Candidate lifecycle history contains an invalid transition.")
        _text(transition.actor, "transition.actor", 128)
        _text(transition.reason, "transition.reason", 1000)
        _text(transition.at, "transition.at", 64)
        expected_status = target
    if expected_status is not status:
        raise AgentFactoryError("Candidate current status does not match its transition history.")
    created_at = _text(data.get("created_at"), "created_at", 64)
    updated_at = _text(data.get("updated_at"), "updated_at", 64)
    approved_by = data.get("approved_by")
    approval_note = data.get("approval_note")
    if status in {CandidateStatus.APPROVED, CandidateStatus.ACTIVE, CandidateStatus.ROLLED_BACK}:
        _text(approved_by, "approved_by", 128)
        _text(approval_note, "approval_note", 1000)
    return AgentCandidate(
        candidate_id=expected_id, spec=spec, status=status,
        created_at=created_at, updated_at=updated_at,
        transitions=transitions,
        validation_report=_freeze(data["validation_report"]) if data.get("validation_report") is not None else None,
        approved_by=approved_by, approval_note=approval_note,
    )


def run_regression_suite(repository_root: str | Path | None = None) -> dict[str, Any]:
    """Run only repository-owned deterministic baseline benchmark suites."""
    root = Path(repository_root) if repository_root is not None else Path(__file__).resolve().parents[2]
    from ..core.reasoning_benchmark import load_manifest as load_reasoning, run_suite as run_reasoning
    from ..math.benchmark import run_suite as run_math
    from ..math.deduction_benchmark import load_manifest as load_deduction, run_suite as run_deduction
    from ..math.equation_benchmark import run_suite as run_equations
    from ..math.graph_benchmark import load_manifest as load_graph, run_suite as run_graph
    from ..math.logic_benchmark import load_manifest as load_logic, run_suite as run_logic

    suites = [
        ("exact_math", lambda: run_math(root / "benchmarks/math-v0/manifest.json")),
        ("linear_equations", lambda: run_equations(root / "benchmarks/equations-v0/manifest.json")),
        ("propositional_logic", lambda: run_logic(load_logic(root / "benchmarks/propositional-logic-v0/manifest.json"))),
        ("horn_deduction", lambda: run_deduction(load_deduction(root / "benchmarks/deduction-v0/manifest.json"))),
        ("graph_path", lambda: run_graph(load_graph(root / "benchmarks/graph-path-v0/manifest.json"))),
        ("reasoning_integration", lambda: run_reasoning(load_reasoning(root / "benchmarks/reasoning-integration-v0/manifest.json"))),
    ]
    results: list[dict[str, Any]] = []
    for suite_id, runner in suites:
        try:
            report = runner()
            results.append({
                "suite_id": suite_id, "passed": report.passed, "total": report.total,
                "deterministic": report.deterministic, "success": report.success,
            })
        except Exception as exc:
            results.append({
                "suite_id": suite_id, "passed": 0, "total": 0,
                "deterministic": 0, "success": False,
                "error": f"{type(exc).__name__}: {str(exc)[:500]}",
            })
    return {
        "suite_count": len(results),
        "passed_suites": sum(1 for item in results if item["success"]),
        "success": bool(results) and all(item["success"] for item in results),
        "suites": results,
    }


class AgentFactory:
    """Build, validate, approve, activate and roll back declarative agent candidates."""

    def __init__(
        self,
        root: str | Path,
        store: SQLiteStore,
        registry: CapabilityRegistry | None = None,
    ) -> None:
        if not isinstance(store, SQLiteStore):
            raise TypeError("store must be a SQLiteStore.")
        self.root = Path(root).resolve()
        self.store = store
        self.events = DurableEventBus(store)
        self.registry = registry or CapabilityRegistry()
        self.candidates_dir = self.root / "agents" / "candidates"
        self.active_dir = self.root / "agents" / "active"
        self.rejected_dir = self.root / "agents" / "rejected"
        for directory in (self.candidates_dir, self.active_dir, self.rejected_dir):
            self._safe_path(directory)
            directory.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, path: Path) -> Path:
        lexical = Path(os.path.abspath(path))
        try:
            relative = lexical.relative_to(self.root)
        except ValueError as exc:
            raise AgentFactoryError("Factory path escapes the configured project root.") from exc
        current = self.root
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                raise AgentFactoryError("Symlink paths are not allowed inside Agent Factory storage.")
        resolved = lexical.resolve(strict=False)
        try:
            resolved.relative_to(self.root)
        except ValueError as exc:
            raise AgentFactoryError("Factory path resolves outside the configured project root.") from exc
        return resolved

    def _atomic_json(self, path: Path, data: Mapping[str, Any]) -> None:
        path = self._safe_path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
        fd, temporary = tempfile.mkstemp(prefix=".origin-", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except BaseException:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise

    def _read_json(self, path: Path, *, maximum: int = MAX_CANDIDATE_RECORD_BYTES) -> dict[str, Any]:
        path = self._safe_path(path)
        try:
            raw = path.read_bytes()
        except OSError as exc:
            raise AgentFactoryError(f"Cannot read factory record: {exc}") from exc
        if len(raw) > maximum:
            raise AgentFactoryError("Factory record exceeds its size limit.")
        try:
            value = _loads_strict(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AgentFactoryError(f"Factory record is not valid UTF-8 JSON: {exc}") from exc
        if not isinstance(value, dict):
            raise AgentFactoryError("Factory record must be a JSON object.")
        return value

    def _candidate_path(self, candidate_id: str) -> Path:
        if not isinstance(candidate_id, str) or not re.fullmatch(r"candidate_[0-9a-f]{24}", candidate_id):
            raise AgentFactoryError("Invalid candidate_id.")
        return self._safe_path(self.candidates_dir / candidate_id / "candidate.json")

    def _emit(self, candidate: AgentCandidate, event_type: str, message: str, **payload: Any) -> int:
        previous = self.store.list_provenance(
            subject_type="agent_candidate", subject_id=candidate.candidate_id,
        )
        provenance = ProvenanceRecord(
            subject_type="agent_candidate", subject_id=candidate.candidate_id,
            origin_type=ProvenanceType.DERIVED_VALUE, source="AgentFactory lifecycle",
            method=event_type, method_version=AGENT_SPEC_FORMAT_VERSION,
            parent_ids=(previous[-1].provenance_id,) if previous else (),
            artifact_sha256=candidate.spec.spec_sha256,
            details={"status": candidate.status.value, **payload},
        )
        event = EventRecord(
            component="agent_factory", event_type=event_type,
            occurred_at=datetime.now(timezone.utc), correlation_id=candidate.candidate_id,
            message=message,
            payload={
                "candidate_id": candidate.candidate_id, "agent_id": candidate.spec.agent_id,
                "version": candidate.spec.version, "status": candidate.status.value,
                "spec_sha256": candidate.spec.spec_sha256,
                "candidate_snapshot": candidate.to_dict(), **payload,
            },
            provenance_ids=(provenance.provenance_id,),
        )
        with self.store.transaction():
            self.store.save_provenance(provenance)
            receipt = self.events.publish(event)
        return receipt.sequence

    def _save(self, candidate: AgentCandidate) -> None:
        self._atomic_json(self._candidate_path(candidate.candidate_id), candidate.to_dict())

    def _load(self, candidate_id: str) -> AgentCandidate:
        path = self._candidate_path(candidate_id)
        # The append-only event journal is authoritative; JSON is a recoverable workspace snapshot.
        events = self.store.list_events(correlation_id=candidate_id)
        snapshot = next((
            event.payload.get("candidate_snapshot")
            for event in reversed(events)
            if isinstance(event.payload.get("candidate_snapshot"), Mapping)
        ), None)
        if snapshot is None:
            raise CandidateNotFoundError(f"Candidate {candidate_id!r} has no durable creation record.")
        candidate = _candidate_from_dict(_thaw(snapshot))
        if candidate.candidate_id != candidate_id:
            raise AgentFactoryError("Durable candidate snapshot identity mismatch.")
        try:
            current = self._read_json(path)
        except AgentFactoryError:
            current = None
        expected = candidate.to_dict()
        if current != expected:
            self._save(candidate)
        return candidate

    def create_candidate(self, spec_data: Mapping[str, Any] | AgentSpec) -> AgentCandidate:
        # Re-parse even typed AgentSpec values; public dataclass construction must not
        # become a validation bypass for nested contracts or pinned references.
        raw_spec = spec_data.to_dict() if isinstance(spec_data, AgentSpec) else spec_data
        spec = _load_spec_from_data(raw_spec)
        candidate_id = "candidate_" + spec.spec_sha256[:24]
        path = self._candidate_path(candidate_id)
        try:
            existing = self._load(candidate_id)
        except CandidateNotFoundError:
            # A file written before a crash but without a durable creation event is an orphan.
            if path.is_file():
                path.unlink()
            existing = None
        if existing is not None:
            if existing.spec != spec:
                raise CandidateConflictError("Candidate hash collision or inconsistent stored spec.")
            return existing
        now = _now()
        candidate = AgentCandidate(
            candidate_id=candidate_id, spec=spec, status=CandidateStatus.DRAFT,
            created_at=now, updated_at=now,
        )
        self._save(candidate)
        try:
            self._emit(candidate, "agent.candidate_created", "Создан изолированный кандидат агента.")
        except Exception:
            try:
                path.unlink()
                path.parent.rmdir()
            except OSError:
                pass
            raise
        return candidate

    def get_candidate(self, candidate_id: str) -> AgentCandidate:
        return self._load(candidate_id)

    def list_candidates(self) -> tuple[AgentCandidate, ...]:
        created_events = self.store.list_events(event_type="agent.candidate_created")
        candidate_ids = sorted({
            event.payload.get("candidate_id")
            for event in created_events
            if isinstance(event.payload.get("candidate_id"), str)
        })
        return tuple(self._load(candidate_id) for candidate_id in candidate_ids)

    def _transition(
        self, candidate: AgentCandidate, target: CandidateStatus, *,
        actor: str, reason: str, event_type: str,
        approved_by: str | None = None, approval_note: str | None = None,
    ) -> AgentCandidate:
        if target not in _ALLOWED_TRANSITIONS[candidate.status]:
            raise CandidateTransitionError(
                f"Transition {candidate.status.value} -> {target.value} is not allowed."
            )
        actor = _text(actor, "actor", 128)
        reason = _text(reason, "reason", 1000)
        transition = CandidateTransition(candidate.status.value, target.value, _now(), actor, reason)
        updated = replace(
            candidate, status=target, updated_at=transition.at,
            transitions=candidate.transitions + (transition,),
            approved_by=approved_by if approved_by is not None else candidate.approved_by,
            approval_note=approval_note if approval_note is not None else candidate.approval_note,
        )
        if target is CandidateStatus.APPROVED:
            _text(updated.approved_by, "approved_by", 128)
            _text(updated.approval_note, "approval_note", 1000)
        self._save(updated)
        try:
            self._emit(updated, event_type, reason, actor=actor, from_status=candidate.status.value)
        except Exception:
            self._save(candidate)
            raise
        return updated

    def _validate_references(self, spec: AgentSpec) -> list[dict[str, Any]]:
        checks: list[dict[str, Any]] = []
        for reference in spec.capabilities:
            capability = self.registry.get(reference.capability_id)
            passed = capability.version == reference.version
            checks.append({
                "check": "capability_reference", "id": reference.capability_id,
                "expected_version": reference.version, "available_version": capability.version,
                "passed": passed,
            })
            if not passed:
                raise AgentFactoryError(
                    f"Capability {reference.capability_id} version {reference.version} is unavailable; "
                    f"runtime provides {capability.version}."
                )
        registry_path = self._safe_path(self.root / "skills" / "registry.json")
        if spec.skill_refs:
            if not registry_path.exists():
                raise AgentFactoryError("Skill references require an existing skill registry.")
            try:
                raw_registry = _loads_strict(registry_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
                raise AgentFactoryError(f"Cannot read skill registry: {exc}") from exc
            if not isinstance(raw_registry, list) or len(raw_registry) > 10_000:
                raise AgentFactoryError("Skill registry must be a bounded JSON array.")
        else:
            raw_registry = []
        skill_by_id: dict[tuple[str, str], dict[str, Any]] = {}
        for index, item in enumerate(raw_registry):
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("id"), str)
                or not isinstance(item.get("version"), str)
            ):
                raise AgentFactoryError(f"Skill registry record {index} is malformed.")
            key = (item["id"], item["version"])
            if key in skill_by_id:
                raise AgentFactoryError(
                    f"Skill registry contains duplicate id/version {item['id']}@{item['version']}."
                )
            skill_by_id[key] = item
        for reference in spec.skill_refs:
            skill = skill_by_id.get((reference.skill_id, reference.version))
            if skill is None:
                raise AgentFactoryError(
                    f"Skill {reference.skill_id!r} version {reference.version!r} is not registered."
                )
            if skill.get("status") != "active":
                raise AgentFactoryError(
                    f"Skill {reference.skill_id!r} is {skill.get('status', 'unknown')}; only active skills can be referenced."
                )
            if skill.get("version") != reference.version or skill.get("sha256") != reference.sha256:
                raise AgentFactoryError(f"Skill {reference.skill_id!r} version/hash does not match the registry.")
            stored_path = skill.get("stored_path")
            if not isinstance(stored_path, str) or not stored_path:
                raise AgentFactoryError(f"Skill {reference.skill_id!r} has no stored source path.")
            source_path = self._safe_path(self.root / stored_path)
            try:
                source_bytes = source_path.read_bytes()
            except OSError as exc:
                raise AgentFactoryError(f"Cannot read skill {reference.skill_id!r} source: {exc}") from exc
            if hashlib.sha256(source_bytes).hexdigest() != reference.sha256:
                raise AgentFactoryError(f"Skill {reference.skill_id!r} source hash mismatch.")
            checks.append({
                "check": "skill_reference", "id": reference.skill_id,
                "version": reference.version, "sha256": reference.sha256, "passed": True,
            })
        if not spec.skill_refs:
            checks.append({"check": "skill_references", "count": 0, "passed": True})
        checks.append({
            "check": "declarative_permissions",
            "autonomy_level": spec.autonomy_level,
            "granted": False,
            "scope_entries": sum(len(item.scope) for item in spec.capabilities),
            "note": "Declared scope is descriptive only; Agent Factory v0 does not grant runtime permissions.",
        })
        checks.append({
            "check": "memory_policy",
            "mode": spec.memory_policy["mode"],
            "implemented": False,
            "note": "Memory policy is recorded for review; Agent Factory v0 does not create agent memory stores.",
        })
        return checks

    def validate_candidate(self, candidate_id: str, *, actor: str = "system") -> AgentCandidate:
        candidate = self._load(candidate_id)
        candidate = self._transition(
            candidate, CandidateStatus.VALIDATING, actor=actor,
            reason="Начата статическая проверка декларативной спецификации.",
            event_type="agent.validation_started",
        )
        try:
            checks = self._validate_references(candidate.spec)
        except Exception as exc:
            report = {"static_checks": [], "regression": None, "success": False,
                      "error": f"{type(exc).__name__}: {str(exc)[:500]}"}
            candidate = replace(candidate, validation_report=_freeze(report))
            self._save(candidate)
            return self._transition(
                candidate, CandidateStatus.BLOCKED, actor=actor,
                reason="Статическая проверка не пройдена.", event_type="agent.candidate_blocked",
            )
        candidate = self._transition(
            candidate, CandidateStatus.TESTING, actor=actor,
            reason="Статическая проверка пройдена; запускаются доверенные baseline benchmarks.",
            event_type="agent.tests_started",
        )
        regression = run_regression_suite()
        report = {"static_checks": checks, "regression": regression, "success": regression["success"]}
        candidate = replace(candidate, validation_report=_freeze(report), updated_at=_now())
        self._save(candidate)
        if not regression["success"]:
            return self._transition(
                candidate, CandidateStatus.BLOCKED, actor=actor,
                reason="Regression benchmarks выявили ошибку или недетерминированность.",
                event_type="agent.candidate_blocked",
            )
        return self._transition(
            candidate, CandidateStatus.TESTED, actor=actor,
            reason="Все статические проверки и baseline benchmarks пройдены.",
            event_type="agent.candidate_tested",
        )

    def approve_candidate(self, candidate_id: str, *, approved_by: str, note: str) -> AgentCandidate:
        candidate = self._load(candidate_id)
        approved_by = _text(approved_by, "approved_by", 128)
        note = _text(note, "approval_note", 1000)
        return self._transition(
            candidate, CandidateStatus.APPROVED, actor=approved_by, reason=note,
            event_type="agent.candidate_approved",
            approved_by=approved_by, approval_note=note,
        )

    def reject_candidate(self, candidate_id: str, *, rejected_by: str, reason: str) -> AgentCandidate:
        candidate = self._load(candidate_id)
        return self._transition(
            candidate, CandidateStatus.REJECTED, actor=rejected_by, reason=reason,
            event_type="agent.candidate_rejected",
        )

    def _active_agent_dir(self, agent_id: str) -> Path:
        return self._safe_path(self.active_dir / _identifier(agent_id, "agent_id"))

    def activate_candidate(self, candidate_id: str, *, activated_by: str) -> AgentCandidate:
        candidate = self._load(candidate_id)
        if candidate.status not in {CandidateStatus.APPROVED, CandidateStatus.ROLLED_BACK}:
            raise CandidateTransitionError("Only explicitly approved candidates can be activated.")
        activated_by = _text(activated_by, "activated_by", 128)
        # Recheck immutable capability/skill references at the activation boundary.
        self._validate_references(candidate.spec)
        agent_dir = self._active_agent_dir(candidate.spec.agent_id)
        version_dir = self._safe_path(agent_dir / candidate.spec.version)
        artifact_path = self._safe_path(version_dir / "agent.json")
        artifact = {"spec": candidate.spec.to_dict(), "spec_sha256": candidate.spec.spec_sha256,
                    "candidate_id": candidate.candidate_id}
        if artifact_path.exists():
            existing = self._read_json(artifact_path)
            if existing != artifact:
                raise CandidateConflictError("An immutable active version already exists with different content.")
        else:
            self._atomic_json(artifact_path, artifact)
        pointer_path = self._safe_path(agent_dir / "current.json")
        previous = self._read_json(pointer_path) if pointer_path.exists() else None
        history = list(previous.get("history", [])) if previous else []
        if previous and previous.get("version") != candidate.spec.version:
            history.append({key: previous.get(key) for key in ("version", "candidate_id", "spec_sha256")})
        pointer = {
            "agent_id": candidate.spec.agent_id, "version": candidate.spec.version,
            "candidate_id": candidate.candidate_id, "spec_sha256": candidate.spec.spec_sha256,
            "artifact": str(artifact_path.relative_to(self.root)),
            "updated_at": _now(), "history": history[-32:],
        }

        previous_candidate: AgentCandidate | None = None
        if previous and previous.get("candidate_id") != candidate.candidate_id:
            try:
                previous_candidate = self._load(previous["candidate_id"])
            except CandidateNotFoundError:
                previous_candidate = None
            if previous_candidate is not None and previous_candidate.status is CandidateStatus.ACTIVE:
                previous_candidate = self._transition(
                    previous_candidate, CandidateStatus.ROLLED_BACK, actor=activated_by,
                    reason=f"Версия заменена активацией {candidate.spec.version}.",
                    event_type="agent.candidate_superseded",
                )

        try:
            self._atomic_json(pointer_path, pointer)
            return self._transition(
                candidate, CandidateStatus.ACTIVE, actor=activated_by,
                reason="Кандидат активирован после явного одобрения.",
                event_type="agent.candidate_activated",
            )
        except Exception:
            if previous is None:
                try:
                    pointer_path.unlink()
                except OSError:
                    pass
            else:
                self._atomic_json(pointer_path, previous)
            if previous_candidate is not None:
                latest_previous = self._load(previous_candidate.candidate_id)
                if latest_previous.status is CandidateStatus.ROLLED_BACK:
                    self._transition(
                        latest_previous, CandidateStatus.ACTIVE, actor="factory-rollback",
                        reason="Новая активация не завершилась; восстановлена предыдущая активная версия.",
                        event_type="agent.candidate_reactivated",
                    )
            raise

    def rollback_agent(self, agent_id: str, *, target_version: str, rolled_back_by: str) -> dict[str, Any]:
        agent_dir = self._active_agent_dir(agent_id)
        pointer_path = self._safe_path(agent_dir / "current.json")
        if not pointer_path.exists():
            raise AgentFactoryError(f"Agent {agent_id!r} has no active version.")
        pointer = self._read_json(pointer_path)
        if not isinstance(target_version, str) or not _VERSION_RE.fullmatch(target_version):
            raise AgentFactoryError("target_version must use semantic version syntax.")
        allowed_versions = {item.get("version") for item in pointer.get("history", [])}
        if target_version not in allowed_versions:
            raise AgentFactoryError("Rollback target must be a previously active version.")
        target_dir = self._safe_path(agent_dir / target_version)
        artifact_path = self._safe_path(target_dir / "agent.json")
        artifact = self._read_json(artifact_path)
        spec = _parse_spec(artifact["spec"])
        if (
            spec.agent_id != agent_id or spec.version != target_version
            or artifact.get("spec_sha256") != spec.spec_sha256
            or artifact.get("candidate_id") != "candidate_" + spec.spec_sha256[:24]
        ):
            raise AgentFactoryError("Rollback artifact identity mismatch.")
        target_candidate = self._load(artifact["candidate_id"])
        if target_candidate.status is not CandidateStatus.ROLLED_BACK:
            raise CandidateTransitionError("Rollback target candidate is not in rolled_back state.")
        self._validate_references(spec)
        old_pointer = pointer
        history = [item for item in pointer.get("history", []) if item.get("version") != target_version]
        history.append({key: pointer.get(key) for key in ("version", "candidate_id", "spec_sha256")})
        updated_pointer = {
            "agent_id": agent_id, "version": target_version,
            "candidate_id": artifact["candidate_id"], "spec_sha256": artifact["spec_sha256"],
            "artifact": str(artifact_path.relative_to(self.root)),
            "updated_at": _now(), "history": history[-32:],
        }
        actor = _text(rolled_back_by, "rolled_back_by", 128)
        current_candidate_id = old_pointer.get("candidate_id")
        current_candidate: AgentCandidate | None = None
        if current_candidate_id and current_candidate_id != target_candidate.candidate_id:
            try:
                current_candidate = self._load(current_candidate_id)
            except CandidateNotFoundError:
                current_candidate = None
        original_candidates = {
            item.candidate_id: item
            for item in (target_candidate, current_candidate)
            if item is not None
        }
        # The pointer, both lifecycle transitions, events and provenance commit as
        # one SQLite transaction. Workspace files are compensated on any failure.
        try:
            with self.store.transaction():
                self._atomic_json(pointer_path, updated_pointer)
                self._emit(
                    target_candidate, "agent.rolled_back",
                    "Активная версия агента возвращена к ранее активированному снимку.",
                    from_version=old_pointer["version"], to_version=target_version,
                    actor=actor,
                )
                if current_candidate is not None and current_candidate.status is CandidateStatus.ACTIVE:
                    self._transition(
                        current_candidate, CandidateStatus.ROLLED_BACK, actor=actor,
                        reason=f"Откат на версию {target_version}.",
                        event_type="agent.candidate_rolled_back",
                    )
                self._transition(
                    target_candidate, CandidateStatus.ACTIVE, actor=actor,
                    reason="Ранее активная версия восстановлена rollback.",
                    event_type="agent.candidate_reactivated",
                )
        except Exception:
            self._atomic_json(pointer_path, old_pointer)
            for original in original_candidates.values():
                self._save(original)
            raise
        return updated_pointer

    def prepare_execution_request(
        self,
        agent_id: str,
        inputs: Mapping[str, Any],
        operations: list[Mapping[str, Any]],
        *,
        title: str | None = None,
    ) -> dict[str, Any]:
        """Validate an active agent's input and prepare a bounded typed ReasoningEngine request.

        Argument values may use explicit {"$input": "field.path"} placeholders.
        The returned object is still declarative JSON; callers execute it only through
        the existing ReasoningEngine.
        """
        active = self.get_active_agent(agent_id)
        if active is None:
            raise AgentFactoryError(f"Agent {agent_id!r} has no active version.")
        spec = _parse_spec(active["artifact"]["spec"])
        if not isinstance(inputs, Mapping):
            raise AgentFactoryError("Agent inputs must be a JSON object.")
        try:
            input_data = _thaw(_freeze(dict(inputs)))
            input_bytes = _canonical(input_data).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise AgentFactoryError(f"Agent inputs must be finite JSON data: {exc}") from exc
        if len(input_bytes) > spec.budgets["max_input_bytes"]:
            raise AgentFactoryError("Agent inputs exceed max_input_bytes.")
        _validate_contract_value(spec.input_contract, input_data, "inputs")
        if not isinstance(operations, list) or not 1 <= len(operations) <= spec.budgets["max_operations"]:
            raise AgentFactoryError("Agent operation count is outside max_operations.")
        allowed = {item.capability_id: item for item in spec.capabilities}
        prepared: list[dict[str, Any]] = []
        for index, raw in enumerate(operations):
            if not isinstance(raw, Mapping):
                raise AgentFactoryError(f"operations[{index}] must be an object.")
            operation = _thaw(_freeze(dict(raw)))
            capability_id = operation.get("capability")
            reference = allowed.get(capability_id)
            if reference is None:
                raise AgentFactoryError(
                    f"Operation {index} uses capability {capability_id!r} not declared by this agent."
                )
            capability = self.registry.get(capability_id)
            if capability.version != reference.version:
                raise AgentFactoryError(
                    f"Capability {capability_id!r} version changed since agent activation."
                )
            if "arguments" not in operation:
                raise AgentFactoryError(f"operations[{index}] is missing arguments.")
            operation["arguments"] = _resolve_input_references(operation["arguments"], input_data)
            prepared.append(operation)
        request_id = "agent-" + hashlib.sha256(
            (spec.spec_sha256 + _canonical({"inputs": input_data, "operations": prepared})).encode("utf-8")
        ).hexdigest()[:40]
        request = {
            "request_id": request_id,
            "title": _text(title, "title", 200) if title is not None else spec.name,
            "operations": prepared,
        }
        validate_request(request, self.registry)
        return request

    def validate_agent_output(self, agent_id: str, output: Mapping[str, Any]) -> dict[str, Any]:
        """Validate output data against the active agent's declared output contract and budget."""
        active = self.get_active_agent(agent_id)
        if active is None:
            raise AgentFactoryError(f"Agent {agent_id!r} has no active version.")
        spec = _parse_spec(active["artifact"]["spec"])
        if not isinstance(output, Mapping):
            raise AgentFactoryError("Agent output must be a JSON object.")
        try:
            value = _thaw(_freeze(dict(output)))
            encoded = _canonical(value).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise AgentFactoryError(f"Agent output must be finite JSON data: {exc}") from exc
        if len(encoded) > spec.budgets["max_output_bytes"]:
            raise AgentFactoryError("Agent output exceeds max_output_bytes.")
        _validate_contract_value(spec.output_contract, value, "output")
        return value

    def get_active_agent(self, agent_id: str) -> dict[str, Any] | None:
        pointer_path = self._safe_path(self._active_agent_dir(agent_id) / "current.json")
        if not pointer_path.exists():
            return None
        pointer = self._read_json(pointer_path)
        if pointer.get("agent_id") != agent_id:
            raise AgentFactoryError("Active pointer agent_id does not match the requested agent.")
        artifact_path = self._safe_path(self.root / pointer["artifact"])
        artifact = self._read_json(artifact_path)
        spec = _parse_spec(artifact.get("spec"))
        if (
            artifact.get("spec_sha256") != pointer.get("spec_sha256")
            or artifact.get("spec_sha256") != spec.spec_sha256
            or artifact.get("candidate_id") != pointer.get("candidate_id")
            or spec.agent_id != agent_id or spec.version != pointer.get("version")
        ):
            raise AgentFactoryError("Active pointer does not match its immutable artifact.")
        candidate = self._load(pointer["candidate_id"])
        if candidate.status is not CandidateStatus.ACTIVE or candidate.spec.spec_sha256 != spec.spec_sha256:
            raise AgentFactoryError("Active pointer does not reference an active candidate with matching provenance.")
        return {"pointer": pointer, "artifact": artifact}


__all__ = [
    "AGENT_SPEC_FORMAT_VERSION", "AgentCandidate", "AgentFactory",
    "AgentFactoryError", "AgentSpec", "CandidateConflictError", "CandidateNotFoundError",
    "CandidateStatus", "CandidateTransition", "CandidateTransitionError",
    "CapabilityReference", "SkillReference", "load_agent_spec", "run_regression_suite",
]
