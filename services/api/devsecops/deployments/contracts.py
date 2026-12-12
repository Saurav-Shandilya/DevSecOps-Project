"""Allowlisted delivery configuration and wire formats."""

from ipaddress import IPv4Address
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from ..pipelines.graph import Contract
from ..repositories.contracts import EnvironmentName

Provider = Literal["docker", "compose", "ec2", "kubernetes", "ssh"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
ServiceName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,30}$")]
VariableName = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]{0,79}$")]
HealthPath = Annotated[str, StringConstraints(pattern=r"^/(?:[A-Za-z0-9_.~-]+/)*[A-Za-z0-9_.~-]*$", max_length=150)]
Digest = Annotated[str, StringConstraints(pattern=r"^sha256:[a-f0-9]{64}$")]


class Service(Contract):
    name: ServiceName
    port: int = Field(ge=1024, le=65535)
    protocol: Literal["http", "tcp"] = "http"
    health_path: HealthPath = "/health"
    memory_mb: int = Field(default=128, ge=32, le=1024)
    cpu_millis: int = Field(default=250, ge=100, le=2000)
    variables: list[VariableName] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def unique_variables(self):
        if len(self.variables) != len(set(self.variables)) or "PORT" in self.variables:
            raise ValueError("Variable names must be distinct and PORT is reserved.")
        return self


class TargetInput(Contract):
    name: Name
    provider: Provider
    environment: EnvironmentName
    require_approval: bool = True
    health_timeout: int = Field(default=25, ge=5, le=60)
    health_interval: int = Field(default=2, ge=1, le=10)
    services: list[Service] = Field(min_length=1, max_length=6)

    @model_validator(mode="after")
    def topology(self):
        if len({service.name for service in self.services}) != len(self.services):
            raise ValueError("Service names must be distinct.")
        if self.provider == "docker" and len(self.services) != 1:
            raise ValueError("A Docker target runs one service. Use Compose for multiple services.")
        return self


class Schedule(Contract):
    request_id: UUID
    target_id: UUID
    release_id: UUID
    configuration_id: UUID


class Rollback(Contract):
    request_id: UUID
    restore_deployment_id: UUID
    database_compatibility_reviewed: Literal[True]


class Review(Contract):
    decision: Literal["approve", "reject"]
    binding_digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class Claim(Contract):
    schema_version: Literal[1] = 1
    target_id: UUID


class Lease(Claim):
    deployment_id: UUID
    token: str = Field(min_length=43, max_length=43)


class Check(Contract):
    service: ServiceName
    endpoint: Annotated[str, StringConstraints(pattern=r"^(http|tcp)://[0-9.]{7,15}:[0-9]{1,5}(/[A-Za-z0-9_./~-]*)?$",
                                                max_length=190)]
    duration_ms: int = Field(ge=0, le=120_000)
    response_status: int | None = Field(default=None, ge=100, le=599)
    outcome: Literal["passed", "failed"]
    reason: Literal["connection_failed", "unexpected_status", "runtime_unavailable"] | None = None

    @model_validator(mode="after")
    def private_endpoint(self):
        target = urlsplit(self.endpoint)
        if not IPv4Address(target.hostname).is_private or not target.port:
            raise ValueError("Expected a private Docker network endpoint.")
        return self


class Report(Lease):
    phase: Literal["running", "finish"]
    image_id: Digest | None = None
    checks: list[Check] = Field(default_factory=list, max_length=120)
    reason: Literal["image_unavailable", "image_mismatch", "target_unavailable", "rollout_failed",
                    "health_failed", "worker_error"] | None = None
