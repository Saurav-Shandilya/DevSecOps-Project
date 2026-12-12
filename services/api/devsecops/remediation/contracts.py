"""Versioned contracts for the remediation trust boundaries."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from ..agents.contracts import Contract

Sha = Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Fixture = Literal["remediation-build", "remediation-test", "remediation-docker", "remediation-dependency"]


class Generate(Contract):
    investigation_id: UUID


class Draft(Contract):
    model_config = {"str_strip_whitespace": False}
    line: int = Field(ge=1, le=200)
    replacement: str = Field(min_length=1, max_length=280, pattern=r"^[^\r\n]+$")
    hypothesis: str = Field(default="", max_length=140)
    expected: str = Field(default="", max_length=120)
    side_effects: str = Field(default="", max_length=120)


class ArithmeticDraft(Contract):
    operator: Literal["+", "-", "*", "/"]
    hypothesis: str = Field(default="", max_length=140)


class DependencyDraft(Contract):
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    hypothesis: str = Field(default="", max_length=140)


class Candidate(Contract):
    model_config = {"extra": "forbid", "str_strip_whitespace": False}
    schema_version: Literal["1"]
    fixture: Fixture
    base_sha: Sha
    diff: str = Field(min_length=1, max_length=8000)


class Binding(Contract):
    version: Literal["1"] = "1"
    action: Literal["apply_patch"] = "apply_patch"
    organization_id: UUID
    project_id: UUID
    proposal_id: UUID
    patch_id: UUID
    original_run_id: UUID
    configuration_id: UUID
    pipeline_version_id: UUID
    policy_digest: Digest
    reviewer_policy_revision: int = Field(ge=0)
    fixture: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9._:/-]+$")
    base_sha: Sha
    checksum: Digest


class Apply(Candidate):
    binding: Binding
    binding_digest: Digest
    approval_id: UUID
    capability_id: UUID
    expires_at: datetime


class Archive(Contract):
    schema_version: Literal["1"]
    fixture: Fixture
    organization_id: UUID
    project_id: UUID
    approval_id: UUID
    commit: Sha


class Review(Contract):
    action: Literal["approve", "reject", "revise", "revoke"]
    comment: str = Field(default="", max_length=500)


class ReviewerAssignment(Contract):
    reviewer_id: UUID


class PolicyInput(Contract):
    revision: int = Field(ge=0)
    allow_self: bool = False
    high_risk_reviewers: int = Field(default=2, ge=2, le=5)
    expiration_minutes: int = Field(default=120, ge=5, le=1440)
    max_attempts: int = Field(default=3, ge=1, le=5)


class FindingRequest(Contract):
    kind: Literal["false_positive", "risk_acceptance", "temporary_suppression", "reopen"]
    justification: str = Field(min_length=12, max_length=500)
    days: int = Field(default=14, ge=1, le=90)
