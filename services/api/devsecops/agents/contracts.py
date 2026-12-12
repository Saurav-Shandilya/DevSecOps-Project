"""Versioned input and result contracts for read-only investigations."""

import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

Agent = Literal["planner", "code", "build", "test", "security", "release", "deployment", "incident-response"]
AGENTS = ("planner", "code", "build", "test", "security", "release", "deployment", "incident-response")
Provider = Literal["ollama", "openai", "gemini", "anthropic", "deepseek", "groq", "openrouter", "lm-studio",
                   "azure-openai", "compatible"]
LOCAL_PROVIDERS = {"ollama", "lm-studio"}
Trigger = Literal["manual", "assistant", "readiness", "repository", "run_failed", "build_failed", "test_failed",
                  "scan_completed", "critical_finding", "gate_blocked"]
TERMINAL = {"completed", "failed", "cancelled", "blocked"}
SAFE_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/@+ -]{0,159}$")
CREDENTIAL = re.compile(
    r"(?im)(?:-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"\b(?:gh[pousr]_[A-Za-z0-9]{10,}|github_pat_[A-Za-z0-9_]{12,}|AKIA[A-Z0-9]{16}|"
    r"sk-[A-Za-z0-9_-]{12,}|glpat-[A-Za-z0-9_-]{12,}|PHASE4_DEMO_MARKER_[A-Za-z0-9_-]+)\b|"
    r"\b(?:bearer\s+[A-Za-z0-9._~+/=-]{6,}|"
    r"(?:password|passwd|api[_-]?key|secret|token|authorization)\s*[:=]\s*\S+))"
)
CVE = re.compile(r"\bCVE-[0-9]{4}-[0-9]{4,}\b", re.I)
CWE = re.compile(r"\bCWE-[0-9]{1,5}\b", re.I)


def redact(value: str) -> str:
    return CREDENTIAL.sub("[redacted]", value)


def identifier(value: object) -> str | None:
    if isinstance(value, str) and SAFE_IDENTIFIER.fullmatch(value) and not CREDENTIAL.search(value):
        return value
    return None


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Profile(Contract):
    enabled: bool = False
    provider: Provider = "ollama"
    model: str = Field(default="qwen2.5:1.5b", pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:/@-]{0,119}$")
    endpoint: str = Field(default="", max_length=250)
    connection_mode: Literal["same_host", "private_network", "remote_tunnel"] = "same_host"
    temperature: float = Field(default=0, ge=0, le=2)
    output_tokens: int = Field(default=512, ge=192, le=2048)
    context_chars: int = Field(default=6000, ge=2000, le=16000)
    timeout_seconds: int = Field(default=45, ge=3, le=120)
    retries: int = Field(default=1, ge=0, le=2)
    deadline_seconds: int = Field(default=140, ge=15, le=300)
    investigation_tokens: int = Field(default=24000, ge=2048, le=50000)
    daily_tokens: int = Field(default=100000, ge=2048, le=2_000_000)
    daily_cost_micros: int = Field(default=0, ge=0, le=50_000_000)
    input_price_micros_per_million: int = Field(default=0, ge=0, le=100_000_000)
    output_price_micros_per_million: int = Field(default=0, ge=0, le=250_000_000)
    tool_limit: int = Field(default=15, ge=2, le=24)
    automatic: bool = False
    manual: bool = True
    agents: list[Agent] = Field(default_factory=lambda: list(AGENTS), max_length=8)
    notifications: Literal["off", "activity"] = "activity"
    external_evidence: bool = False
    retain_days: int = Field(default=30, ge=1, le=90)

    @model_validator(mode="after")
    def external_requires_opt_in(self):
        if self.enabled and self.provider not in LOCAL_PROVIDERS and not self.external_evidence:
            raise ValueError("Enable external evidence sharing to use a hosted provider.")
        if len(set(self.agents)) != len(self.agents):
            raise ValueError("Agent identifiers must be unique.")
        return self


class SaveProfile(Profile):
    revision: int = Field(ge=0)
    api_key: SecretStr | None = Field(default=None, max_length=1024)
    clear_key: bool = False


class Start(Contract):
    request_id: UUID
    run_id: UUID | None = None
    finding_id: UUID | None = None
    conversation_id: UUID | None = None
    deployment_id: UUID | None = None
    intent: Literal["manual", "assistant", "readiness"] = "manual"
    question: str = Field(default="", max_length=500)


class Reference(Contract):
    evidence_id: UUID
    fact: str = Field(pattern=r"^[a-z][a-z0-9_]{0,40}$")


class Hypothesis(Contract):
    description: str = Field(min_length=1, max_length=260)
    evidence_ids: list[UUID] = Field(min_length=1, max_length=4)
    verification_status: Literal["unverified"] = "unverified"


class Recommendation(Contract):
    action: str = Field(min_length=1, max_length=280)
    evidence_ids: list[UUID] = Field(min_length=1, max_length=4)
    affected_files: list[str] = Field(default_factory=list, max_length=4)
    expected_outcome: str = Field(default="", max_length=200)
    risks: list[str] = Field(default_factory=list, max_length=3)
    required_checks: list[Literal["rerun_build", "rerun_tests", "rescan", "inspect_configuration", "review_source"]] = Field(
        default_factory=list, max_length=5,
    )
    requires_human_approval: Literal[True] = True


class Analysis(Contract):
    status: Literal["analyzed", "insufficient_evidence"]
    problem: str = Field(min_length=1, max_length=180)
    observations: list[Reference] = Field(default_factory=list, max_length=5)
    hypotheses: list[Hypothesis] = Field(default_factory=list, max_length=3)
    recommendations: list[Recommendation] = Field(default_factory=list, max_length=3)
    missing_information: list[str] = Field(default_factory=list, max_length=4)


class ModelDraft(Contract):
    """Compact model-facing form. The platform expands aliases into scoped UUIDs."""

    references: list[str] = Field(max_length=4)
    action: str = Field(pattern=r"^[a-z_]{0,50}$")
    hypothesis: str = Field(default="", pattern=r"^[a-z_]{0,50}$")
    missing: str = Field(default="", pattern=r"^[a-z_]{0,50}$")


class ToolRequest(Contract):
    name: str
    arguments: dict = Field(default_factory=dict)


class ToolPlan(Contract):
    requests: list[ToolRequest] = Field(default_factory=list, max_length=3)


class Usage(Contract):
    input_tokens: int = Field(default=0, ge=0, le=2_000_000)
    output_tokens: int = Field(default=0, ge=0, le=200_000)


class ModelAnswer(Contract):
    content: str = Field(max_length=24000)
    usage: Usage
