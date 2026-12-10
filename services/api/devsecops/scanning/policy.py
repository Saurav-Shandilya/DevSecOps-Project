from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .catalog import SEVERITIES, Scanner
from .models import OrganizationPolicy


class Controls(BaseModel):
    model_config = ConfigDict(extra="forbid")
    required_scanners: list[Scanner] = Field(default_factory=list, max_length=12)
    severity_threshold: Literal["low", "medium", "high", "critical"] | None = None
    require_source_security: bool = False
    require_container_security: bool = False


def inherited(db, organization_id, policy):
    record = db.get(OrganizationPolicy, organization_id)
    if not record:
        return policy
    rules = Controls.model_validate(record.rules)
    thresholds = [key for key in (policy.severity_threshold, rules.severity_threshold) if key]
    return policy.model_copy(update={
        "required_scanners": sorted(set(policy.required_scanners) | set(rules.required_scanners)),
        "severity_threshold": min(thresholds, key=SEVERITIES.get) if thresholds else None,
        "require_source_security": policy.require_source_security or rules.require_source_security,
        "require_container_security": policy.require_container_security or rules.require_container_security,
    })
