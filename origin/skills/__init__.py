"""Declarative Skill analysis and safe integration subsystem."""
from .manager import (
    SKILL_FORMAT_VERSION,
    MAX_SKILL_BYTES,
    REQUIRED_SKILL_SECTIONS,
    ParsedSkill,
    SkillManager,
    SkillManagerError,
    SkillNotFoundError,
    SkillConflictError,
    parse_skill_markdown,
)

__all__ = [
    "SKILL_FORMAT_VERSION", "MAX_SKILL_BYTES", "REQUIRED_SKILL_SECTIONS", "ParsedSkill",
    "SkillManager", "SkillManagerError", "SkillNotFoundError",
    "SkillConflictError", "parse_skill_markdown",
]
