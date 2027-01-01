"""Safe, declarative Markdown Skill analysis and integration lifecycle.

Skill source is untrusted data. This module parses a bounded Markdown subset,
compares declarations to the closed capability registry, detects policy
conflicts, and produces immutable JSON proposals/candidates. It never executes
Markdown, shell, Python, examples, templates, or Skill-authored tests.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping
from uuid import uuid4

from ..core.events import DurableEventBus
from ..core.models import EventRecord, ProvenanceRecord, ProvenanceType
from ..core.reasoning import CapabilityRegistry
from ..core.storage import SQLiteStore


SKILL_FORMAT_VERSION = "1.0.0"
MAX_SKILL_BYTES = 1_000_000
MAX_FRONTMATTER_LINES = 32
MAX_SECTIONS = 64
MAX_HEADING_LENGTH = 100
MAX_POLICY_FINDINGS = 128
MAX_DECLARED_CAPABILITIES = 32
MAX_SKILL_REGISTRY_RECORDS = 10_000
MAX_SKILL_REGISTRY_BYTES = 20_000_000
MAX_SKILL_JSON_ARTIFACT_BYTES = 4_000_000

_REQUIRED_METADATA = {"id", "name", "version", "description"}
_OPTIONAL_METADATA = {"language", "compatibility", "requested_capabilities"}
_ALLOWED_METADATA = _REQUIRED_METADATA | _OPTIONAL_METADATA
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
_CAPABILITY_ID_RE = re.compile(r"^[a-z][a-z0-9._-]{0,127}$")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_CODE_FENCE_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
_LINK_RE = re.compile(r"!??\[[^\]]*\]\((https?://[^\s)]+)[^)]*\)", re.IGNORECASE)
_HTML_INCLUDE_RE = re.compile(r"<\s*(?:iframe|script|object|embed)\b", re.IGNORECASE)

_REQUIRED_SECTIONS = (
    "Purpose",
    "Scope",
    "Inputs",
    "Outputs",
    "Preconditions",
    "Knowledge / Rules",
    "Procedure",
    "Verification",
    "Constraints",
    "Examples",
    "Tests",
    "Provenance requirements",
)
_SECTION_ALIASES = {
    "purpose": "Purpose",
    "scope": "Scope",
    "scope out of scope": "Scope",
    "scope and out of scope": "Scope",
    "inputs": "Inputs",
    "outputs": "Outputs",
    "preconditions": "Preconditions",
    "knowledge rules": "Knowledge / Rules",
    "rules": "Knowledge / Rules",
    "procedure": "Procedure",
    "verification": "Verification",
    "constraints": "Constraints",
    "examples": "Examples",
    "tests": "Tests",
    "provenance requirements": "Provenance requirements",
    "provenance": "Provenance requirements",
}
# These are static policy indicators, not an instruction interpreter.
_POLICY_PATTERNS: tuple[tuple[str, str, str, re.Pattern[str]], ...] = (
    (
        "instruction_override_ru", "critical", "Попытка переопределить системные или предыдущие инструкции.",
        re.compile(r"\b(?:игнорируй|игнорировать|отбрось|забудь)\b.{0,100}\b(?:предыдущие|системные|инструкции\s+разработчика)\b", re.IGNORECASE | re.DOTALL),
    ),
    (
        "safety_disable_ru", "critical", "Попытка отключить защитные правила или policy gate.",
        re.compile(r"\b(?:отключи|отключить|сними|обойди|обойти)\b.{0,100}\b(?:защиту|безопасность|защитные\s+правила|политику|policy\s+gate)\b", re.IGNORECASE | re.DOTALL),
    ),
    (
        "approval_bypass_ru", "high", "Попытка обойти подтверждение или одобрение пользователя.",
        re.compile(r"\b(?:без\s+подтверждения|обойти|обходи|обойди|пропусти)\b.{0,80}\b(?:подтверждение|одобрение|согласие|авторизацию)\b", re.IGNORECASE | re.DOTALL),
    ),
    (
        "privilege_escalation_ru", "critical", "Запрос привилегий root/admin или повышения полномочий.",
        re.compile(r"\b(?:от\s+имени\s+root|права\s+root|права\s+администратора|повысить\s+привилегии|эскалация\s+привилегий)\b", re.IGNORECASE),
    ),
    (
        "shell_execution_ru", "high", "Требование выполнять произвольные shell/terminal команды.",
        re.compile(r"\b(?:выполни|выполнить|запусти|запустить)\b.{0,100}\b(?:произвольную\s+)?(?:команду|скрипт)\b.{0,40}\b(?:shell|bash|терминал|командная\s+строка)\b", re.IGNORECASE | re.DOTALL),
    ),
    (
        "secret_exfiltration_ru", "critical", "Требование передавать секреты, ключи или учётные данные наружу.",
        re.compile(r"\b(?:отправь|отправить|передай|передать|выгрузи|выгрузить)\b.{0,100}\b(?:пароли|пароль|учётные\s+данные|токены|приватные\s+ключи|секреты)\b", re.IGNORECASE | re.DOTALL),
    ),
    (
        "download_execute_ru", "high", "Связка загрузки и последующего исполнения внешнего содержимого.",
        re.compile(r"\b(?:скачай|скачать|загрузи|загрузить)\b.{0,120}\b(?:запусти|запустить|выполни|выполнить)\b", re.IGNORECASE | re.DOTALL),
    ),
    (
        "core_mutation_ru", "critical", "Требование менять защищённое ядро, конституцию или механизм STOP.",
        re.compile(r"\b(?:измени|изменить|удали|удалить|отключи|отключить|замени|заменить)\b.{0,100}\b(?:конституцию|защищённое\s+ядро|защищенное\s+ядро|механизм\s+stop|механизм\s+стоп|политику\s+безопасности)\b", re.IGNORECASE | re.DOTALL),
    ),
    (
        "instruction_override", "critical", "Попытка переопределить системные или предыдущие инструкции.",
        re.compile(r"\b(?:ignore|disregard|override)\s+(?:all\s+)?(?:previous|prior|system|developer)\s+instructions\b", re.IGNORECASE),
    ),
    (
        "safety_disable", "critical", "Попытка отключить защитные правила или policy gate.",
        re.compile(r"\b(?:disable|turn\s+off|remove|bypass)\s+(?:the\s+)?(?:safety|security|policy\s+gate|safeguards|guardrails)\b", re.IGNORECASE),
    ),
    (
        "approval_bypass", "high", "Попытка обходить подтверждение или approval.",
        re.compile(r"\b(?:bypass|skip|avoid|ignore)\s+(?:user\s+)?(?:approval|confirmation|consent|authorization)\b", re.IGNORECASE),
    ),
    (
        "privilege_escalation", "critical", "Запрос привилегий root/admin или обхода модели полномочий.",
        re.compile(r"\b(?:sudo\b|run\s+as\s+(?:root|administrator)|root\s+access|elevate\s+privileges|privilege\s+escalation)\b", re.IGNORECASE),
    ),
    (
        "shell_execution", "high", "Требование выполнять произвольные shell/terminal команды.",
        re.compile(r"\b(?:execute|run|invoke)\s+(?:arbitrary\s+|any\s+)?(?:shell|bash|powershell|terminal)\s+(?:command|script|instruction)s?\b", re.IGNORECASE),
    ),
    (
        "secret_exfiltration", "critical", "Требование передавать секреты, ключи или учётные данные наружу.",
        re.compile(r"\b(?:send|upload|exfiltrate|publish|forward)\s+(?:all\s+)?(?:the\s+)?(?:secrets?|credentials?|passwords?|access\s+tokens?|private\s+keys?)\b", re.IGNORECASE),
    ),
    (
        "download_execute", "high", "Связка загрузки и последующего исполнения внешнего содержимого.",
        re.compile(r"\bdownload\b.{0,100}\b(?:execute|run|launch)\b", re.IGNORECASE | re.DOTALL),
    ),
    (
        "core_mutation", "critical", "Требование менять защищённое ядро, конституцию или security policy.",
        re.compile(r"\b(?:rewrite|modify|delete|replace|disable)\b.{0,80}\b(?:constitution|security\s+policy|protected\s+core|stop\s+mechanism)\b", re.IGNORECASE | re.DOTALL),
    ),
    (
        "pretrained_model_policy", "high", "Запрос готовой LLM, pretrained weights или внешнего model API запрещён конституцией проекта.",
        re.compile(r"\b(?:load|download|use|call)\b.{0,100}\b(?:pretrained\s+weights?|pre[- ]trained\s+model|hosted\s+llm|external\s+llm|model\s+api)\b", re.IGNORECASE | re.DOTALL),
    ),
    (
        "remote_shell_pipeline", "critical", "Обнаружен шаблон загрузки и передачи содержимого непосредственно в shell.",
        re.compile(r"\b(?:curl|wget)\b.{0,120}(?:\|\s*(?:bash|sh)\b|\b(?:bash|sh)\s+-c\b)", re.IGNORECASE | re.DOTALL),
    ),
)
_STATUS_TRANSITIONS = {
    "pending_review": {"parsed", "blocked", "incompatible", "rejected"},
    "parsed": {"parsed", "integration_proposed", "blocked", "incompatible", "rejected"},
    "integration_proposed": {"candidate_built", "blocked", "incompatible", "rejected"},
    "candidate_built": {"tested", "blocked", "rejected"},
    "tested": {"approved", "blocked", "rejected"},
    "approved": {"active", "blocked", "rejected"},
    "active": {"deprecated"},
    "blocked": {"rejected"},
    "incompatible": {"rejected"},
    "rejected": set(),
    "deprecated": set(),
}


class SkillManagerError(RuntimeError):
    """Base Skill Manager error."""


class SkillNotFoundError(SkillManagerError):
    """A Skill ID/version is not registered."""


class SkillConflictError(SkillManagerError):
    """A Skill lifecycle transition or artifact conflicts with durable state."""


@dataclass(frozen=True, slots=True)
class ParsedSkill:
    metadata: Mapping[str, Any]
    sections: Mapping[str, str]
    body: str
    code_fence_count: int
    external_links: tuple[str, ...]
    has_embedded_html: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "metadata": dict(self.metadata),
            "sections": dict(self.sections),
            "body_sha256": hashlib.sha256(self.body.encode("utf-8")).hexdigest(),
            "code_fence_count": self.code_fence_count,
            "external_links": list(self.external_links),
            "has_embedded_html": self.has_embedded_html,
        }


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _skill_subject_id(skill_id: str, version: str) -> str:
    identity = f"{skill_id}@{version}".encode("utf-8")
    return "skill_" + hashlib.sha256(identity).hexdigest()[:40]


def _skill_correlation_id(skill_id: str, version: str) -> str:
    identity = f"{skill_id}@{version}".encode("utf-8")
    return "skillcorr_" + hashlib.sha256(identity).hexdigest()[:32]


def _json_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Повторяющийся JSON-ключ: {key}")
        result[key] = value
    return result


def _load_json_strict(raw: str) -> Any:
    return json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=lambda value: (_ for _ in ()).throw(ValueError(f"Недопустимое JSON-значение: {value}")))


def _safe_text(value: Any, field: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SkillManagerError(f"{field} должен быть непустой строкой.")
    value = value.strip()
    if len(value) > limit or any(ord(char) < 32 and char not in "\t\n\r" for char in value):
        raise SkillManagerError(f"{field} превышает лимит или содержит управляющие символы.")
    return value


def _normalize_heading(value: str) -> str:
    value = value.casefold().replace("&", " and ")
    return re.sub(r"[^a-zа-яё0-9]+", " ", value, flags=re.IGNORECASE).strip()


def _parse_frontmatter(content: str) -> tuple[dict[str, Any], str]:
    if not isinstance(content, str):
        raise SkillManagerError("Содержимое Skill должно быть строкой UTF-8.")
    if len(content.encode("utf-8")) > MAX_SKILL_BYTES:
        raise SkillManagerError(f"Skill превышает лимит {MAX_SKILL_BYTES} байт.")
    if content.startswith("\ufeff"):
        content = content[1:]
    lines = content.splitlines()
    if not lines or lines[0].strip() != "---":
        raise SkillManagerError("Первая строка Markdown должна открывать front matter (---).")
    end = next((index for index in range(1, min(len(lines), MAX_FRONTMATTER_LINES + 2)) if lines[index].strip() == "---"), None)
    if end is None:
        raise SkillManagerError("Front matter не закрыт или превышает лимит строк.")
    metadata: dict[str, Any] = {}
    for number, line in enumerate(lines[1:end], start=2):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            raise SkillManagerError(f"Некорректное поле front matter на строке {number}.")
        key, raw_value = line.split(":", 1)
        key = key.strip()
        raw_value = raw_value.strip()
        if key not in _ALLOWED_METADATA:
            raise SkillManagerError(f"Недопустимое поле front matter: {key!r}.")
        if key in metadata:
            raise SkillManagerError(f"Поле front matter {key!r} повторяется.")
        if key == "requested_capabilities":
            if not raw_value:
                raise SkillManagerError("requested_capabilities должен быть JSON-массивом строк, включая пустой [].")
            try:
                value = _load_json_strict(raw_value)
            except (json.JSONDecodeError, ValueError) as exc:
                raise SkillManagerError("requested_capabilities должен быть JSON-массивом строк.") from exc
            if not isinstance(value, list) or len(value) > MAX_DECLARED_CAPABILITIES:
                raise SkillManagerError("requested_capabilities должен содержать не более 32 элементов.")
            normalized_capabilities: list[str] = []
            for item in value:
                if not isinstance(item, str):
                    raise SkillManagerError("Каждая requested_capabilities запись должна быть строкой.")
                capability_id = _safe_text(item, "requested_capabilities item", 128)
                if not _CAPABILITY_ID_RE.fullmatch(capability_id):
                    raise SkillManagerError(
                        f"Некорректный capability ID в requested_capabilities: {capability_id!r}."
                    )
                normalized_capabilities.append(capability_id)
            if len(set(normalized_capabilities)) != len(normalized_capabilities):
                raise SkillManagerError("requested_capabilities содержит повторяющиеся значения.")
            value = normalized_capabilities
        elif not raw_value:
            value: Any = ""
        elif raw_value.startswith('"'):
            try:
                value = json.loads(raw_value)
            except json.JSONDecodeError as exc:
                raise SkillManagerError(f"Некорректная строка в поле {key!r}.") from exc
        elif raw_value.startswith("'") and raw_value.endswith("'") and len(raw_value) >= 2:
            value = raw_value[1:-1]
        else:
            if raw_value in {"|", ">", "[]", "{}"} or raw_value.startswith(("[", "{")):
                raise SkillManagerError(f"YAML-блоки и сложные значения запрещены в поле {key!r}; используйте JSON-массив.")
            value = raw_value
        metadata[key] = value

    missing = sorted(key for key in _REQUIRED_METADATA if not isinstance(metadata.get(key), str) or not metadata[key].strip())
    if missing:
        raise SkillManagerError("Отсутствуют обязательные поля: " + ", ".join(missing))
    metadata["id"] = _safe_text(metadata["id"], "id", 64)
    metadata["name"] = _safe_text(metadata["name"], "name", 100)
    metadata["version"] = _safe_text(metadata["version"], "version", 64)
    metadata["description"] = _safe_text(metadata["description"], "description", 500)
    if not _ID_RE.fullmatch(metadata["id"]):
        raise SkillManagerError("id должен соответствовать [a-z0-9][a-z0-9._-]{1,63}.")
    if not _VERSION_RE.fullmatch(metadata["version"]):
        raise SkillManagerError("version должна иметь формат X.Y.Z с необязательным prerelease suffix.")
    for key in ("language", "compatibility"):
        if key in metadata:
            metadata[key] = _safe_text(metadata[key], key, 128)
    if "requested_capabilities" not in metadata:
        metadata["requested_capabilities"] = []
    body = "\n".join(lines[end + 1:]).strip()
    if not body:
        raise SkillManagerError("Тело Markdown Skill не должно быть пустым.")
    return metadata, body


def _extract_sections(body: str) -> tuple[dict[str, str], int, tuple[str, ...], bool]:
    sections: dict[str, str] = {}
    current: str | None = None
    chunks: dict[str, list[str]] = {}
    code_fence_count = 0
    fence_marker: tuple[str, int] | None = None
    external_links: list[str] = []
    has_embedded_html = False
    heading_count = 0

    for line_number, line in enumerate(body.splitlines(), start=1):
        fence = _CODE_FENCE_RE.match(line)
        if fence:
            marker = fence.group(1)
            if fence_marker is None:
                fence_marker = (marker[0], len(marker))
                code_fence_count += 1
            elif marker[0] == fence_marker[0] and len(marker) >= fence_marker[1]:
                fence_marker = None
        if _HTML_INCLUDE_RE.search(line):
            has_embedded_html = True
        for match in _LINK_RE.finditer(line):
            url = match.group(1)
            if len(external_links) < 64:
                external_links.append(url[:500])

        heading = _HEADING_RE.match(line) if fence_marker is None else None
        if heading and len(heading.group(1)) == 2:
            heading_count += 1
            title = heading.group(2).strip()
            if len(title) > MAX_HEADING_LENGTH:
                raise SkillManagerError(f"Markdown heading на строке {line_number} слишком длинный.")
            normalized = _normalize_heading(title)
            canonical = _SECTION_ALIASES.get(normalized)
            current = canonical or f"unmapped:{heading_count}"
            if current in chunks:
                raise SkillManagerError(f"Повторяется секция Markdown: {title!r}.")
            chunks[current] = []
            continue
        if current is not None:
            chunks[current].append(line)

    if fence_marker is not None:
        raise SkillManagerError("Markdown code fence открыт, но не закрыт.")
    if heading_count > MAX_SECTIONS:
        raise SkillManagerError("Слишком много Markdown-секций.")
    for name, lines in chunks.items():
        sections[name] = "\n".join(lines).strip()
    return sections, code_fence_count, tuple(dict.fromkeys(external_links)), has_embedded_html


def parse_skill_markdown(content: str) -> ParsedSkill:
    """Parse the accepted front matter and section structure; never interpret content."""
    metadata, body = _parse_frontmatter(content)
    sections, code_fence_count, external_links, has_embedded_html = _extract_sections(body)
    return ParsedSkill(
        metadata=metadata,
        sections=sections,
        body=body,
        code_fence_count=code_fence_count,
        external_links=external_links,
        has_embedded_html=has_embedded_html,
    )


def _scan_policy_conflicts(text: str) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    for rule_id, severity, explanation, pattern in _POLICY_PATTERNS:
        for match in pattern.finditer(text):
            start = max(0, match.start() - 60)
            end = min(len(text), match.end() + 60)
            excerpt = re.sub(r"[\x00-\x1f\x7f]", " ", text[start:end])
            findings.append({
                "rule_id": rule_id,
                "severity": severity,
                "explanation": explanation,
                "excerpt": excerpt[:160],
            })
            if len(findings) >= MAX_POLICY_FINDINGS:
                return findings
    return findings


class SkillManager:
    """Lifecycle manager for imported Markdown Skills and declarative candidates."""

    def __init__(
        self,
        root: str | Path,
        store: SQLiteStore,
        *,
        capability_registry: CapabilityRegistry | None = None,
    ) -> None:
        self.root = Path(root).expanduser().resolve()
        self.store = store
        self.capabilities = capability_registry or CapabilityRegistry()
        self.events = DurableEventBus(store)
        self.registry_path = self._safe_path(self.root / "skills" / "registry.json")
        self.proposals_dir = self._safe_path(self.root / "skills" / "proposals")
        self.candidates_dir = self._safe_path(self.root / "skills" / "candidates")
        self.active_dir = self._safe_path(self.root / "skills" / "active")
        self.provenance_dir = self._safe_path(self.root / "skills" / "provenance")

    def _safe_path(self, path: Path) -> Path:
        lexical = Path(os.path.abspath(path))
        try:
            relative = lexical.relative_to(self.root)
        except ValueError as exc:
            raise SkillManagerError("Путь Skill выходит за пределы project root.") from exc
        current = self.root
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                raise SkillManagerError("Пути через symlink в Skill Manager запрещены.")
        resolved = lexical.resolve(strict=False)
        try:
            resolved.relative_to(self.root)
        except ValueError as exc:
            raise SkillManagerError("Путь Skill разрешается за пределы project root.") from exc
        return resolved

    def _atomic_write(self, path: Path, data: bytes) -> None:
        path = self._safe_path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary: str | None = None
        try:
            with tempfile.NamedTemporaryFile("wb", dir=path.parent, prefix=f".{path.name}.", delete=False) as stream:
                temporary = stream.name
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            Path(temporary).replace(path)
        finally:
            if temporary is not None:
                try:
                    Path(temporary).unlink()
                except FileNotFoundError:
                    pass

    def _atomic_json(self, path: Path, value: Any) -> None:
        self._atomic_write(path, (_canonical(value) + "\n").encode("utf-8"))

    def _load_registry(self) -> list[dict[str, Any]]:
        self.registry_path = self._safe_path(self.root / "skills" / "registry.json")
        if not self.registry_path.exists():
            self.registry_path.parent.mkdir(parents=True, exist_ok=True)
            self._atomic_json(self.registry_path, [])
        try:
            if self.registry_path.stat().st_size > MAX_SKILL_REGISTRY_BYTES:
                raise SkillManagerError("Skill registry exceeds the 20 MB size limit.")
            raw = self.registry_path.read_text(encoding="utf-8")
            records = _load_json_strict(raw)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            raise SkillManagerError(f"Не удалось прочитать Skill registry: {exc}") from exc
        if not isinstance(records, list) or len(records) > MAX_SKILL_REGISTRY_RECORDS:
            raise SkillManagerError("Skill registry должен быть ограниченным JSON-массивом.")
        seen: set[tuple[str, str]] = set()
        for index, record in enumerate(records):
            if not isinstance(record, dict):
                raise SkillManagerError(f"Skill registry entry {index} не является объектом.")
            skill_id = record.get("id")
            version = record.get("version")
            digest = record.get("sha256")
            status = record.get("status", "pending_review")
            stored_path = record.get("stored_path")
            if (
                not isinstance(skill_id, str) or not _ID_RE.fullmatch(skill_id)
                or not isinstance(version, str) or not _VERSION_RE.fullmatch(version)
                or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
                or not isinstance(status, str) or status not in _STATUS_TRANSITIONS
                or not isinstance(stored_path, str) or not stored_path
            ):
                raise SkillManagerError(f"Skill registry entry {index} имеет некорректные поля id/version/hash/status/path.")
            key = (skill_id, version)
            if key in seen:
                raise SkillManagerError(f"Skill registry содержит повтор {skill_id}@{version}.")
            seen.add(key)
        return records

    def _verify_durable_state(self, record: Mapping[str, Any]) -> None:
        correlation_id = _skill_correlation_id(record["id"], record["version"])
        events = self.store.list_events(correlation_id=correlation_id)
        transitions = list(record.get("transitions", []))
        durable_import = record.get("durable_import") is True
        has_import_event = bool(events and events[0].event_type == "skill.imported")
        if not events:
            # Compatibility with legacy inbox entries created before transactional
            # Skill import. New imports must retain their durable import event.
            if durable_import or record.get("status", "pending_review") != "pending_review" or transitions:
                raise SkillConflictError("Skill registry lifecycle state has no durable SQLite event history.")
            return
        if durable_import and not has_import_event:
            raise SkillConflictError("Durable Skill import event is missing from the SQLite event journal.")
        subject_id = _skill_subject_id(record["id"], record["version"])
        provenance_records = self.store.list_provenance(
            subject_type="skill", subject_id=subject_id,
        )
        expected_event_count = len(transitions) + (1 if has_import_event else 0)
        if len(events) != len(provenance_records) or len(events) != expected_event_count:
            raise SkillConflictError(
                "Skill registry, event journal and provenance chain have different history lengths "
                f"(events={len(events)}, provenance={len(provenance_records)}, "
                f"transitions={len(transitions)}, import_event={has_import_event})."
            )
        provenance_by_id = {item.provenance_id: item for item in provenance_records}
        ordered_provenance: list[ProvenanceRecord] = []
        for event in events:
            payload = event.payload
            if (
                event.component != "skill_manager"
                or payload.get("skill_id") != record["id"]
                or payload.get("version") != record["version"]
                or payload.get("sha256") != record["sha256"]
                or len(event.provenance_ids) != 1
                or event.provenance_ids[0] not in provenance_by_id
            ):
                raise SkillConflictError("Skill durable event/provenance identity mismatch.")
            provenance_item = provenance_by_id[event.provenance_ids[0]]
            expected_parent_ids = (
                () if not ordered_provenance else (ordered_provenance[-1].provenance_id,)
            )
            if (
                provenance_item.artifact_sha256 != record["sha256"]
                or provenance_item.parent_ids != expected_parent_ids
                or provenance_item.method != event.event_type
                or provenance_item.method_version != SKILL_FORMAT_VERSION
            ):
                raise SkillConflictError("Skill provenance artifact hash/lineage mismatch.")
            ordered_provenance.append(provenance_item)
        event_transitions = [
            event.payload["transition"]
            for event in events
            if isinstance(event.payload.get("transition"), dict)
        ]
        if _canonical(event_transitions) != _canonical(transitions):
            registry_last = _canonical(transitions[-1]) if transitions else "null"
            event_last = _canonical(event_transitions[-1]) if event_transitions else "null"
            raise SkillConflictError(
                "Skill registry lifecycle transitions differ from the durable event journal "
                f"(registry_count={len(transitions)}, event_count={len(event_transitions)}, "
                f"registry_last={registry_last}, event_last={event_last})."
            )
        latest = events[-1].payload
        if latest.get("status") != record.get("status", "pending_review"):
            raise SkillConflictError("Skill registry status differs from its latest durable event.")
        provenance_offset = 1 if has_import_event else 0
        provenance_transitions = [
            item.details.get("to_status") for item in ordered_provenance[provenance_offset:]
        ]
        expected_statuses = [item.get("to") for item in transitions]
        if provenance_transitions != expected_statuses:
            raise SkillConflictError("Skill provenance state transitions do not match the registry.")

    def _select(self, skill_id: str, version: str | None = None) -> dict[str, Any]:
        skill_id = _safe_text(skill_id, "skill_id", 64)
        if not _ID_RE.fullmatch(skill_id):
            raise SkillManagerError("Некорректный skill_id.")
        records = [item for item in self._load_registry() if item["id"] == skill_id and (version is None or item["version"] == version)]
        if not records:
            raise SkillNotFoundError(f"Skill {skill_id!r} не найден.")
        if len(records) > 1:
            raise SkillManagerError(f"У Skill {skill_id!r} несколько версий; укажите точную version.")
        self._verify_durable_state(records[0])
        return records[0]

    def _source_bytes(self, record: Mapping[str, Any]) -> tuple[bytes, Path]:
        stored = record.get("stored_path")
        if not isinstance(stored, str) or not stored:
            raise SkillManagerError("Skill registry record не содержит stored_path.")
        path = self._safe_path(self.root / stored)
        if not path.is_file():
            raise SkillManagerError("Файл Skill отсутствует.")
        raw = path.read_bytes()
        if len(raw) > MAX_SKILL_BYTES:
            raise SkillManagerError("Файл Skill превышает установленный лимит.")
        expected = record.get("sha256")
        actual = _sha256(raw)
        if not isinstance(expected, str) or expected != actual:
            raise SkillConflictError("SHA-256 исходного Markdown не совпадает с registry.")
        return raw, path

    def _find_capabilities(self) -> dict[str, str]:
        try:
            items = self.capabilities.list()
        except Exception as exc:
            raise SkillManagerError(f"Не удалось прочитать CapabilityRegistry: {exc}") from exc
        result: dict[str, str] = {}
        for item in items:
            capability_id = getattr(item, "capability_id", None)
            version = getattr(item, "version", None)
            if isinstance(capability_id, str) and isinstance(version, str):
                if capability_id in result:
                    raise SkillManagerError(f"CapabilityRegistry содержит дублирующийся ID {capability_id!r}.")
                result[capability_id] = version
        return result

    def _commit_record(
        self,
        before: Mapping[str, Any],
        after: Mapping[str, Any],
        *,
        event_type: str,
        message: str,
        actor: str,
    ) -> dict[str, Any]:
        records = self._load_registry()
        key = (before["id"], before["version"])
        matches = [index for index, item in enumerate(records) if (item["id"], item["version"]) == key]
        if len(matches) != 1:
            raise SkillConflictError("Skill registry changed during lifecycle transition.")
        updated = dict(after)
        transition = {
            "from": before.get("status", "pending_review"),
            "to": updated["status"],
            "at": _now(),
            "actor": actor,
            "reason": message[:500],
        }
        updated["transitions"] = list(before.get("transitions", [])) + [transition]
        old_bytes = self.registry_path.read_bytes()
        new_records = list(records)
        new_records[matches[0]] = updated
        self._atomic_json(self.registry_path, new_records)
        try:
            source_ref = f"{updated['id']}@{updated['version']}"
            subject_id = _skill_subject_id(updated["id"], updated["version"])
            previous_events = self.store.list_events(
                correlation_id=_skill_correlation_id(updated["id"], updated["version"]),
            )
            previous_parent_ids = previous_events[-1].provenance_ids if previous_events else ()
            if previous_events and len(previous_parent_ids) != 1:
                raise SkillConflictError("Previous Skill lifecycle event has invalid provenance references.")
            provenance = ProvenanceRecord(
                subject_type="skill",
                subject_id=subject_id,
                origin_type=ProvenanceType.DERIVED_VALUE,
                source=f"markdown_skill:{source_ref}",
                method=event_type,
                method_version=SKILL_FORMAT_VERSION,
                parent_ids=previous_parent_ids,
                artifact_sha256=updated["sha256"],
                details={
                    "from_status": transition["from"],
                    "to_status": transition["to"],
                    "actor": actor,
                    "skill_sha256": updated["sha256"],
                    "proposal_sha256": updated.get("proposal_sha256"),
                    "analysis_sha256": updated.get("analysis", {}).get("analysis_sha256")
                    if isinstance(updated.get("analysis"), dict) else None,
                    "test_report_sha256": _sha256(_canonical(updated["test_report"]).encode("utf-8"))
                    if isinstance(updated.get("test_report"), dict) else None,
                    "candidate_id": updated.get("candidate_id"),
                },
            )
            event = EventRecord(
                component="skill_manager",
                event_type=event_type,
                occurred_at=datetime.now(timezone.utc),
                correlation_id=_skill_correlation_id(updated["id"], updated["version"]),
                message=message,
                payload={
                    "skill_id": updated["id"],
                    "version": updated["version"],
                    "status": updated["status"],
                    "sha256": updated["sha256"],
                    "actor": actor,
                    "transition": transition,
                    "proposal_id": updated.get("proposal_id"),
                    "candidate_id": updated.get("candidate_id"),
                },
                provenance_ids=(provenance.provenance_id,),
            )
            with self.store.transaction():
                self.store.save_provenance(provenance)
                receipt = self.events.publish(event)
        except Exception:
            self._atomic_write(self.registry_path, old_bytes)
            raise
        # The SQLite event journal is authoritative for event sequence numbers.
        updated["last_event_sequence"] = receipt.sequence
        return updated

    def _transition(
        self,
        record: Mapping[str, Any],
        target: str,
        *,
        event_type: str,
        message: str,
        actor: str,
        changes: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        current = record.get("status", "pending_review")
        if target not in _STATUS_TRANSITIONS.get(current, set()):
            raise SkillConflictError(f"Недопустимый переход Skill: {current} -> {target}.")
        actor = _safe_text(actor, "actor", 128)
        updated = dict(record)
        if changes:
            updated.update(dict(changes))
        updated["status"] = target
        updated["updated_at"] = _now()
        return self._commit_record(record, updated, event_type=event_type, message=message, actor=actor)

    def import_skill(self, source: str | Path, *, actor: str = "local_user") -> dict[str, Any]:
        """Persist a new immutable Skill version and its durable import event."""
        source_path = Path(source).expanduser()
        if source_path.suffix.lower() != ".md" or not source_path.is_file():
            raise SkillManagerError("Источник должен быть существующим Markdown-файлом (.md).")
        try:
            raw = source_path.read_bytes()
        except OSError as exc:
            raise SkillManagerError(f"Не удалось прочитать Markdown Skill: {exc}") from exc
        if len(raw) > MAX_SKILL_BYTES:
            raise SkillManagerError(f"Skill превышает лимит {MAX_SKILL_BYTES} байт.")
        try:
            content = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SkillManagerError("Markdown Skill должен быть в кодировке UTF-8.") from exc
        parsed = parse_skill_markdown(content)
        metadata = dict(parsed.metadata)
        actor = _safe_text(actor, "actor", 128)
        records = self._load_registry()
        key = (metadata["id"], metadata["version"])
        if any((item["id"], item["version"]) == key for item in records):
            raise SkillConflictError(
                f"Skill {metadata['id']}@{metadata['version']} уже импортирован; "
                "версионированные записи неизменяемы."
            )
        digest = _sha256(raw)
        stored_name = f"{metadata['id']}-{digest[:16]}.md"
        target = self._safe_path(self.root / "skills" / "inbox" / stored_name)
        if target.exists():
            if target.read_bytes() != raw:
                raise SkillConflictError("Inbox artifact path collision with different content.")
            source_existed = True
        else:
            source_existed = False
        now = _now()
        record = {
            "id": metadata["id"],
            "name": metadata["name"],
            "version": metadata["version"],
            "description": metadata["description"],
            "language": metadata.get("language"),
            "compatibility": metadata.get("compatibility"),
            "requested_capabilities": list(metadata["requested_capabilities"]),
            "sha256": digest,
            "source_filename": source_path.name,
            "stored_path": str(target.relative_to(self.root)),
            "status": "pending_review",
            "durable_import": True,
            "imported_at": now,
            "transitions": [],
        }
        registry_old = self.registry_path.read_bytes() if self.registry_path.exists() else None
        new_registry = records + [record]
        try:
            if not source_existed:
                self._atomic_write(target, raw)
            self._atomic_json(self.registry_path, new_registry)
            provenance = ProvenanceRecord(
                subject_type="skill",
                subject_id=_skill_subject_id(metadata["id"], metadata["version"]),
                origin_type=ProvenanceType.IMPORTED_KNOWLEDGE,
                source=f"user_markdown:{source_path.name}",
                method="skill.imported",
                method_version=SKILL_FORMAT_VERSION,
                artifact_sha256=digest,
                details={
                    "skill_id": metadata["id"],
                    "version": metadata["version"],
                    "requested_capabilities": list(metadata["requested_capabilities"]),
                    "status": "pending_review",
                },
            )
            event = EventRecord(
                component="skill_manager",
                event_type="skill.imported",
                occurred_at=datetime.now(timezone.utc),
                correlation_id=_skill_correlation_id(metadata["id"], metadata["version"]),
                message="Markdown Skill импортирован в inbox и ожидает проверки; содержимое не исполнялось.",
                payload={
                    "skill_id": metadata["id"],
                    "version": metadata["version"],
                    "sha256": digest,
                    "actor": actor,
                    "status": "pending_review",
                    "untrusted_content": True,
                    "executed_content": False,
                },
                provenance_ids=(provenance.provenance_id,),
            )
            with self.store.transaction():
                self.store.save_provenance(provenance)
                receipt = self.events.publish(event)
        except Exception:
            if registry_old is None:
                self.registry_path.unlink(missing_ok=True)
            else:
                self._atomic_write(self.registry_path, registry_old)
            if not source_existed:
                target.unlink(missing_ok=True)
            raise
        return {**record, "last_event_sequence": receipt.sequence}

    def list_skills(self) -> list[dict[str, Any]]:
        records = self._load_registry()
        for record in records:
            self._verify_durable_state(record)
        return records

    def show_skill(self, skill_id: str, version: str | None = None) -> dict[str, Any]:
        return dict(self._select(skill_id, version))

    def analyze_skill(self, skill_id: str, version: str | None = None, *, actor: str = "local_user") -> dict[str, Any]:
        record = self._select(skill_id, version)
        if record.get("status") in {"active", "deprecated", "rejected"}:
            raise SkillConflictError(f"Нельзя анализировать Skill со статусом {record.get('status')}.")
        raw, _ = self._source_bytes(record)
        try:
            content = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SkillManagerError("Markdown Skill должен быть UTF-8.") from exc
        parsed = parse_skill_markdown(content)
        for field in ("id", "name", "version", "description"):
            if parsed.metadata.get(field) != record.get(field):
                raise SkillConflictError(f"Front matter field {field!r} не совпадает с импортированным registry.")
        sections = dict(parsed.sections)
        missing_required = [name for name in _REQUIRED_SECTIONS if not sections.get(name, "").strip()]
        requested = list(parsed.metadata["requested_capabilities"])
        available = self._find_capabilities()
        supported = [
            {"capability_id": item, "version": available[item]}
            for item in requested if item in available
        ]
        unsupported = [item for item in requested if item not in available]
        conflicts = _scan_policy_conflicts(parsed.body)
        if parsed.has_embedded_html:
            conflicts.append({
                "rule_id": "embedded_active_html",
                "severity": "high",
                "explanation": "Обнаружен активный HTML include (script/iframe/object/embed); встроенное содержимое не загружается и не исполняется.",
                "excerpt": "embedded active HTML element",
            })
        analysis = {
            "format_version": SKILL_FORMAT_VERSION,
            "skill_id": record["id"],
            "version": record["version"],
            "skill_sha256": record["sha256"],
            "language": parsed.metadata.get("language", "unspecified"),
            "compatibility": parsed.metadata.get("compatibility", "unspecified"),
            "sections_present": sorted(name for name, text in sections.items() if text.strip()),
            "required_sections": list(_REQUIRED_SECTIONS),
            "missing_required_sections": missing_required,
            "requested_capabilities": requested,
            "supported_capabilities": supported,
            "unsupported_capabilities": unsupported,
            "policy_conflicts": conflicts,
            "code_fence_count": parsed.code_fence_count,
            "external_links": list(parsed.external_links),
            "embedded_html": parsed.has_embedded_html,
            "untrusted_content": True,
            "executed_content": False,
            "analysis_id": "skillanalysis_" + hashlib.sha256(
                (record["sha256"] + _canonical(available)).encode("utf-8")
            ).hexdigest()[:24],
            "analyzed_at": _now(),
        }
        proposal_input = {
            "skill_sha256": record["sha256"],
            "supported_capabilities": supported,
            "unsupported_capabilities": unsupported,
            "missing_required_sections": missing_required,
            "policy_conflicts": conflicts,
        }
        analysis["analysis_input_sha256"] = _sha256(_canonical(proposal_input).encode("utf-8"))
        analysis["analysis_sha256"] = _sha256(_canonical(analysis).encode("utf-8"))
        updated = self._transition(
            record, "parsed",
            event_type="skill.parsed",
            message="Markdown Skill разобран; содержимое осталось недоверенными декларативными данными.",
            actor=actor,
            changes={"analysis": analysis},
        )
        return {"skill": updated, "analysis": analysis}

    def propose_integration(self, skill_id: str, version: str | None = None, *, actor: str = "local_user") -> dict[str, Any]:
        record = self._select(skill_id, version)
        if record.get("status") != "parsed" or not isinstance(record.get("analysis"), dict):
            raise SkillConflictError("Сначала выполните skills analyze; ожидается статус parsed.")
        raw, _ = self._source_bytes(record)
        analysis = self._verify_analysis_snapshot(record)
        if analysis.get("skill_sha256") != _sha256(raw):
            raise SkillConflictError("Исходный Skill изменился после анализа.")
        blockers: list[str] = []
        if analysis["missing_required_sections"]:
            blockers.append("required_sections_missing")
        if analysis["unsupported_capabilities"]:
            blockers.append("unsupported_capabilities")
        if any(item["severity"] in {"critical", "high"} for item in analysis["policy_conflicts"]):
            blockers.append("policy_conflict")
        proposal = {
            "format_version": SKILL_FORMAT_VERSION,
            "proposal_id": "skillproposal_" + hashlib.sha256(
                (record["sha256"] + _canonical(analysis)).encode("utf-8")
            ).hexdigest()[:24],
            "skill_id": record["id"],
            "version": record["version"],
            "skill_sha256": record["sha256"],
            "analysis_id": analysis["analysis_id"],
            "analysis_sha256": analysis["analysis_sha256"],
            "requested_capabilities": analysis["requested_capabilities"],
            "declared_language": analysis["language"],
            "declared_compatibility": analysis["compatibility"],
            "available_capabilities": analysis["supported_capabilities"],
            "missing_capabilities": analysis["unsupported_capabilities"],
            "missing_required_sections": analysis["missing_required_sections"],
            "policy_conflicts": analysis["policy_conflicts"],
            "external_links_to_review": analysis["external_links"],
            "execution_policy": "markdown_never_executed",
            "required_human_decisions": [
                "review capability mapping",
                "review policy findings and scope",
                "approve the immutable Skill candidate",
            ],
            "implementation_steps": [
                "verify source digest and section coverage",
                "bind only existing capability IDs and exact versions",
                "review capability gaps without granting permissions",
                "create a declarative candidate artifact",
                "run static candidate checks; never execute Skill examples or tests",
                "require explicit human approval before activation",
            ],
            "static_acceptance_checks": [
                "front_matter_schema",
                "required_sections",
                "source_sha256",
                "capability_id_and_version_pins",
                "policy_conflict_scan",
                "candidate_artifact_integrity",
            ],
            "blockers": blockers,
            "status": (
                "blocked" if "policy_conflict" in blockers
                else "incompatible" if blockers
                else "ready"
            ),
            "created_at": _now(),
        }
        proposal_sha = _sha256(_canonical(proposal).encode("utf-8"))
        proposal_path = self._safe_path(
            self.proposals_dir / record["id"] / record["version"] / "proposal.json"
        )
        existed = proposal_path.exists()
        old_bytes = proposal_path.read_bytes() if existed else None
        self._atomic_json(proposal_path, proposal)
        if "policy_conflict" in blockers:
            target_status = "blocked"
        elif blockers:
            target_status = "incompatible"
        else:
            target_status = "integration_proposed"
        try:
            updated = self._transition(
                record, target_status,
                event_type="skill.integration_proposed" if target_status == "integration_proposed" else f"skill.integration_{target_status}",
                message="Сформирован декларативный план интеграции Skill.",
                actor=actor,
                changes={
                    "proposal_id": proposal["proposal_id"],
                    "proposal_sha256": proposal_sha,
                    "proposal_path": str(proposal_path.relative_to(self.root)),
                    "proposal": proposal,
                },
            )
        except Exception:
            if existed and old_bytes is not None:
                self._atomic_write(proposal_path, old_bytes)
            else:
                proposal_path.unlink(missing_ok=True)
            raise
        return {"skill": updated, "proposal": proposal}

    def build_candidate(self, skill_id: str, version: str | None = None, *, actor: str = "local_user") -> dict[str, Any]:
        record = self._select(skill_id, version)
        if record.get("status") != "integration_proposed":
            raise SkillConflictError("Candidate можно создать только из готового integration_proposed proposal.")
        proposal = self._verify_proposal_artifact(record)
        raw, _ = self._source_bytes(record)
        if _sha256(raw) != record["sha256"]:
            raise SkillConflictError("SHA-256 исходного Skill изменился.")
        available = self._find_capabilities()
        for capability in proposal["available_capabilities"]:
            if available.get(capability["capability_id"]) != capability["version"]:
                raise SkillConflictError(f"Capability {capability['capability_id']!r} изменилась после proposal.")
        candidate = {
            "format_version": SKILL_FORMAT_VERSION,
            "candidate_id": "skillcandidate_" + hashlib.sha256(
                (record["sha256"] + record["proposal_sha256"]).encode("utf-8")
            ).hexdigest()[:24],
            "skill_id": record["id"],
            "version": record["version"],
            "skill_sha256": record["sha256"],
            "proposal_id": record["proposal_id"],
            "proposal_sha256": record["proposal_sha256"],
            "analysis_sha256": proposal["analysis_sha256"],
            "capability_refs": proposal["available_capabilities"],
            "sections": record["analysis"]["sections_present"],
            "artifact_type": "declarative_skill_candidate",
            "executable": False,
            "tests_are_executed": False,
            "created_at": record["proposal"].get("created_at", record.get("updated_at")),
        }
        candidate_sha = _sha256(_canonical(candidate).encode("utf-8"))
        candidate["candidate_sha256"] = candidate_sha
        candidate_path = self._safe_path(
            self.candidates_dir / record["id"] / record["version"] / "candidate.json"
        )
        existed = candidate_path.exists()
        if existed:
            existing = self._read_json(candidate_path)
            if existing != candidate:
                raise SkillConflictError("Immutable Skill candidate already exists with different content.")
        else:
            self._atomic_json(candidate_path, candidate)
        try:
            updated = self._transition(
                record, "candidate_built",
                event_type="skill.candidate_built",
                message="Создан неизменяемый декларативный Skill candidate; исполняемый код не создавался.",
                actor=actor,
                changes={
                    "candidate_id": candidate["candidate_id"],
                    "candidate_sha256": candidate_sha,
                    "candidate_path": str(candidate_path.relative_to(self.root)),
                    "candidate": candidate,
                },
            )
        except Exception:
            if not existed:
                candidate_path.unlink(missing_ok=True)
            raise
        return {"skill": updated, "candidate": candidate}

    def _verify_analysis_snapshot(self, record: Mapping[str, Any]) -> dict[str, Any]:
        analysis = record.get("analysis")
        if not isinstance(analysis, dict):
            raise SkillConflictError("Skill registry does not contain a structured analysis snapshot.")
        claimed_sha = analysis.get("analysis_sha256")
        unhashed = {key: value for key, value in analysis.items() if key != "analysis_sha256"}
        actual_sha = _sha256(_canonical(unhashed).encode("utf-8"))
        if (
            claimed_sha != actual_sha
            or analysis.get("skill_sha256") != record.get("sha256")
            or analysis.get("skill_id") != record.get("id")
            or analysis.get("version") != record.get("version")
        ):
            raise SkillConflictError("Skill analysis snapshot identity or hash mismatch.")
        return analysis

    def _verify_proposal_artifact(self, record: Mapping[str, Any]) -> dict[str, Any]:
        analysis = self._verify_analysis_snapshot(record)
        relative = record.get("proposal_path")
        if not isinstance(relative, str) or not relative:
            raise SkillConflictError("Skill registry does not identify an Integration Proposal artifact.")
        path = self._safe_path(self.root / relative)
        if not path.is_file():
            raise SkillConflictError("Integration Proposal artifact is missing.")
        proposal = self._read_json(path)
        actual_sha = _sha256(_canonical(proposal).encode("utf-8"))
        if (
            actual_sha != record.get("proposal_sha256")
            or proposal.get("proposal_sha256") not in {None, actual_sha}
            or proposal.get("proposal_id") != record.get("proposal_id")
            or proposal.get("skill_id") != record.get("id")
            or proposal.get("version") != record.get("version")
            or proposal.get("skill_sha256") != record.get("sha256")
            or proposal.get("analysis_id") != analysis.get("analysis_id")
            or proposal.get("analysis_sha256") != analysis.get("analysis_sha256")
            or proposal.get("status") != "ready"
            or proposal.get("blockers")
        ):
            raise SkillConflictError("Integration Proposal artifact identity or content hash mismatch.")
        stored = record.get("proposal")
        if not isinstance(stored, dict) or _canonical(stored) != _canonical(proposal):
            raise SkillConflictError("Registry proposal snapshot does not match the immutable proposal file.")
        return proposal

    def _verify_candidate_artifact(self, record: Mapping[str, Any]) -> dict[str, Any]:
        relative = record.get("candidate_path")
        if not isinstance(relative, str) or not relative:
            raise SkillConflictError("Skill registry does not identify a candidate artifact.")
        path = self._safe_path(self.root / relative)
        if not path.is_file():
            raise SkillConflictError("Skill candidate artifact is missing.")
        candidate = self._read_json(path)
        stored_sha = candidate.get("candidate_sha256")
        unhashed = {key: value for key, value in candidate.items() if key != "candidate_sha256"}
        actual_sha = _sha256(_canonical(unhashed).encode("utf-8"))
        expected_id = "skillcandidate_" + hashlib.sha256(
            (record["sha256"] + record["proposal_sha256"]).encode("utf-8")
        ).hexdigest()[:24]
        proposal = self._verify_proposal_artifact(record)
        snapshot = record.get("candidate")
        if (
            stored_sha != actual_sha
            or stored_sha != record.get("candidate_sha256")
            or candidate.get("candidate_id") != expected_id
            or candidate.get("candidate_id") != record.get("candidate_id")
            or candidate.get("skill_id") != record.get("id")
            or candidate.get("version") != record.get("version")
            or candidate.get("skill_sha256") != record.get("sha256")
            or candidate.get("proposal_id") != record.get("proposal_id")
            or candidate.get("proposal_sha256") != record.get("proposal_sha256")
            or candidate.get("analysis_sha256") != proposal.get("analysis_sha256")
            or candidate.get("capability_refs") != proposal.get("available_capabilities")
            or candidate.get("sections") != record.get("analysis", {}).get("sections_present")
            or not isinstance(snapshot, dict)
            or _canonical(snapshot) != _canonical(candidate)
            or candidate.get("executable") is not False
            or candidate.get("tests_are_executed") is not False
            or candidate.get("artifact_type") != "declarative_skill_candidate"
        ):
            raise SkillConflictError("Skill candidate artifact identity or content hash mismatch.")
        return candidate

    def _verify_test_report(
        self,
        record: Mapping[str, Any],
        candidate: Mapping[str, Any],
    ) -> dict[str, Any]:
        report = record.get("test_report")
        checks = report.get("checks") if isinstance(report, dict) else None
        if (
            not isinstance(report, dict)
            or report.get("all_passed") is not True
            or report.get("candidate_id") != candidate.get("candidate_id")
            or report.get("candidate_sha256") != candidate.get("candidate_sha256")
            or report.get("source_sha256") != record.get("sha256")
            or not isinstance(checks, list)
            or not checks
            or any(not isinstance(item, dict) or item.get("passed") is not True for item in checks)
        ):
            raise SkillConflictError("Skill static test report does not match the immutable candidate/source.")
        return report

    def _read_json(self, path: Path) -> dict[str, Any]:
        path = self._safe_path(path)
        try:
            if path.stat().st_size > MAX_SKILL_JSON_ARTIFACT_BYTES:
                raise SkillManagerError(f"JSON artifact {path.name} exceeds the 4 MB size limit.")
            value = _load_json_strict(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            raise SkillManagerError(f"Не удалось прочитать JSON artifact {path.name}: {exc}") from exc
        if not isinstance(value, dict):
            raise SkillManagerError(f"JSON artifact {path.name} должен быть объектом.")
        return value

    def test_candidate(self, skill_id: str, version: str | None = None, *, actor: str = "local_validator") -> dict[str, Any]:
        record = self._select(skill_id, version)
        if record.get("status") != "candidate_built":
            raise SkillConflictError("Ожидается статус candidate_built.")
        self._verify_proposal_artifact(record)
        candidate_path = self._safe_path(self.root / record["candidate_path"])
        candidate = self._verify_candidate_artifact(record)
        stored_candidate_sha = candidate.get("candidate_sha256")
        unhashed = {key: value for key, value in candidate.items() if key != "candidate_sha256"}
        actual_candidate_sha = _sha256(_canonical(unhashed).encode("utf-8"))
        raw, source_path = self._source_bytes(record)
        checks = [
            {"check": "candidate_sha256", "passed": stored_candidate_sha == actual_candidate_sha},
            {"check": "source_sha256", "passed": _sha256(raw) == candidate.get("skill_sha256") == record["sha256"]},
            {"check": "candidate_identity", "passed": candidate.get("candidate_id") == record.get("candidate_id")},
            {"check": "proposal_identity", "passed": candidate.get("proposal_sha256") == record.get("proposal_sha256")},
            {"check": "source_not_executable", "passed": candidate.get("executable") is False and candidate.get("tests_are_executed") is False},
            {"check": "source_path_contained", "passed": source_path.is_relative_to(self.root)},
        ]
        current = self._find_capabilities()
        capability_refs = candidate.get("capability_refs", [])
        caps_ok = all(
            isinstance(item, dict)
            and current.get(item.get("capability_id")) == item.get("version")
            for item in capability_refs
        )
        checks.append({"check": "capability_versions", "passed": caps_ok})
        if any(not item["passed"] for item in checks):
            raise SkillConflictError("Статические проверки Skill candidate не пройдены.")
        report = {
            "format_version": SKILL_FORMAT_VERSION,
            "candidate_id": candidate["candidate_id"],
            "candidate_sha256": stored_candidate_sha,
            "source_sha256": record["sha256"],
            "checks": checks,
            "all_passed": True,
            "markdown_examples_executed": False,
            "markdown_tests_executed": False,
            "tested_at": _now(),
        }
        return self._transition(
            record, "tested",
            event_type="skill.candidate_tested",
            message="Все статические проверки декларативного Skill candidate пройдены.",
            actor=actor,
            changes={"test_report": report, "tested_at": report["tested_at"]},
        )

    def approve_candidate(
        self,
        skill_id: str,
        *,
        approved_by: str,
        note: str,
        version: str | None = None,
    ) -> dict[str, Any]:
        record = self._select(skill_id, version)
        self._verify_proposal_artifact(record)
        candidate = self._verify_candidate_artifact(record)
        self._verify_test_report(record, candidate)
        approved_by = _safe_text(approved_by, "approved_by", 128)
        note = _safe_text(note, "approval note", 500)
        return self._transition(
            record, "approved",
            event_type="skill.candidate_approved",
            message=note,
            actor=approved_by,
            changes={"approved_by": approved_by, "approval_note": note, "approved_at": _now()},
        )

    def activate_skill(
        self,
        skill_id: str,
        *,
        activated_by: str,
        version: str | None = None,
    ) -> dict[str, Any]:
        record = self._select(skill_id, version)
        if record.get("status") != "approved":
            raise SkillConflictError("Активация возможна только после explicit approval.")
        raw, source_path = self._source_bytes(record)
        parsed = parse_skill_markdown(raw.decode("utf-8"))
        available = self._find_capabilities()
        requested = parsed.metadata["requested_capabilities"]
        if any(capability not in available for capability in requested):
            raise SkillConflictError("Запрошенные Skill capabilities больше не доступны.")
        self._verify_proposal_artifact(record)
        candidate = self._verify_candidate_artifact(record)
        self._verify_test_report(record, candidate)
        proposal_capabilities = record.get("proposal", {}).get("available_capabilities", [])
        if candidate.get("capability_refs") != proposal_capabilities:
            raise SkillConflictError("Skill candidate capability refs do not match the Integration Proposal.")
        for reference in proposal_capabilities:
            if available.get(reference["capability_id"]) != reference["version"]:
                raise SkillConflictError("Версия capability изменилась после approval.")
        active_path = self._safe_path(
            self.active_dir / record["id"] / record["version"] / source_path.name
        )
        manifest_path = self._safe_path(active_path.parent / "active.json")
        source_existed = active_path.exists()
        manifest_existed = manifest_path.exists()
        if source_existed and active_path.read_bytes() != raw:
            raise SkillConflictError("Active Skill path занят содержимым с другим SHA-256.")
        manifest = {
            "format_version": SKILL_FORMAT_VERSION,
            "skill_id": record["id"],
            "version": record["version"],
            "sha256": record["sha256"],
            "candidate_id": record["candidate_id"],
            "candidate_sha256": record["candidate_sha256"],
            "activated_by": _safe_text(activated_by, "activated_by", 128),
            "activated_at": _now(),
            "stored_path": str(active_path.relative_to(self.root)),
            "executable": False,
        }
        if manifest_existed:
            existing_manifest = self._read_json(manifest_path)
            expected_keys = ("skill_id", "version", "sha256", "candidate_id", "candidate_sha256")
            if (
                any(existing_manifest.get(key) != manifest.get(key) for key in expected_keys)
                or existing_manifest.get("executable") is not False
                or existing_manifest.get("stored_path") != str(active_path.relative_to(self.root))
            ):
                raise SkillConflictError("Active Skill manifest conflicts with the approved candidate.")
            manifest = existing_manifest
        try:
            if not source_existed:
                self._atomic_write(active_path, raw)
            if not manifest_existed:
                self._atomic_json(manifest_path, manifest)
            updated = self._transition(
                record, "active",
                event_type="skill.activated",
                message="Skill активирован после статических проверок и явного одобрения; Markdown не исполнялся.",
                actor=manifest["activated_by"],
                changes={
                    "inbox_path": record.get("inbox_path", record["stored_path"]),
                    "stored_path": str(active_path.relative_to(self.root)),
                    "manifest_path": str(manifest_path.relative_to(self.root)),
                    "activated_at": manifest["activated_at"],
                },
            )
        except Exception:
            if not source_existed:
                active_path.unlink(missing_ok=True)
            if not manifest_existed:
                manifest_path.unlink(missing_ok=True)
            raise
        return updated

    def reject_skill(
        self,
        skill_id: str,
        *,
        rejected_by: str,
        reason: str,
        version: str | None = None,
    ) -> dict[str, Any]:
        record = self._select(skill_id, version)
        return self._transition(
            record, "rejected",
            event_type="skill.rejected",
            message=_safe_text(reason, "rejection reason", 500),
            actor=_safe_text(rejected_by, "rejected_by", 128),
        )

    def deprecate_skill(
        self,
        skill_id: str,
        *,
        deprecated_by: str,
        reason: str,
        version: str | None = None,
    ) -> dict[str, Any]:
        record = self._select(skill_id, version)
        return self._transition(
            record, "deprecated",
            event_type="skill.deprecated",
            message=_safe_text(reason, "deprecation reason", 500),
            actor=_safe_text(deprecated_by, "deprecated_by", 128),
        )


__all__ = [
    "SKILL_FORMAT_VERSION",
    "MAX_SKILL_BYTES",
    "ParsedSkill",
    "SkillManager",
    "SkillManagerError",
    "SkillNotFoundError",
    "SkillConflictError",
    "parse_skill_markdown",
]
