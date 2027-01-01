"""Agent candidate factory and lifecycle management for ORIGIN."""
from .factory import (
    AGENT_SPEC_FORMAT_VERSION,
    AgentCandidate,
    AgentFactory,
    AgentFactoryError,
    AgentSpec,
    CandidateStatus,
    CapabilityReference,
    SkillReference,
    load_agent_spec,
    run_regression_suite,
)

__all__ = [
    "AGENT_SPEC_FORMAT_VERSION", "AgentCandidate", "AgentFactory",
    "AgentFactoryError", "AgentSpec", "CandidateStatus",
    "CapabilityReference", "SkillReference", "load_agent_spec",
    "run_regression_suite",
]
