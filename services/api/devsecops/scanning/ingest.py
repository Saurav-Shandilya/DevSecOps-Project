"""Persist scanner observations under the current fenced worker attempt."""

import hashlib
import json
from collections import Counter
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, func
from sqlalchemy.dialects.postgresql import insert

from .catalog import DB_AGE, SEVERITIES, Scanner
from .models import Finding, Observation, ScanReport
from .parsers import InvalidReport, fingerprint, parse, token


class ScanOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scanner: Scanner
    status: str = Field(pattern=r"^(completed|unavailable|failed)$")
    version: str = Field(default="", max_length=80)
    ruleset: str = Field(default="", max_length=100)
    image_digest: str = Field(default="", pattern=r"^(sha256:[0-9a-f]{64})?$")
    subject_digest: str = Field(default="", pattern=r"^(sha256:[0-9a-f]{64})?$")
    database_updated_at: datetime | None = None
    report: str = Field(default="", max_length=1_650_000)
    reason: str = Field(default="", pattern=r"^(runtime|database|scope|timeout|command|size|protocol|)$")


REASONS = {
    "runtime": "The approved scanner image is unavailable on this worker.",
    "database": "The vulnerability database is unavailable or outside its freshness limit.",
    "scope": "The detected source or approved immutable scan target is unavailable.",
    "timeout": "The scanner exceeded its deadline.",
    "command": "The scanner exited without an admissible report.",
    "size": "The scanner report exceeded the configured size limit.",
    "protocol": "The scanner report or provenance could not be verified.",
}


def record(db, run, stage, attempt, output: ScanOutput):
    status, detail = output.status, REASONS.get(output.reason)
    findings, components = [], []
    if status == "completed":
        try:
            findings, components, truncated = parse(output.scanner, json.loads(output.report))
        except (ValueError, TypeError, AttributeError, KeyError, RecursionError, InvalidReport):
            status, detail = "incomplete", REASONS["protocol"]
        else:
            if truncated:
                status, detail = "incomplete", REASONS["size"]
            if not token(output.version) or not token(output.ruleset) or not output.image_digest or (
                (output.scanner.endswith("-image") or output.scanner == "zap") and not output.subject_digest
            ):
                status, detail = "incomplete", REASONS["protocol"]
            ttl = DB_AGE.get(output.scanner)
            if ttl and (
                not output.database_updated_at or not output.database_updated_at.tzinfo
                or not datetime.now(UTC) - timedelta(hours=ttl) <= output.database_updated_at
                <= datetime.now(UTC) + timedelta(minutes=15)
            ):
                status, detail = "incomplete", REASONS["database"]
    scoped = {"organization_id": run.organization_id, "project_id": run.project_id}
    correlated: dict[str, list[dict]] = {}
    for finding in findings:
        key = hashlib.sha256(json.dumps(fingerprint(finding), separators=(",", ":")).encode()).hexdigest()
        correlated.setdefault(key, []).append(finding)
    ranked = {key: sorted(entries, key=lambda entry: SEVERITIES[entry["severity"]], reverse=True)
              for key, entries in correlated.items()}
    counts = Counter(entries[0]["severity"] for entries in ranked.values())
    report = ScanReport(**scoped, run_id=run.id, stage_id=stage.id, attempt_id=attempt.id, scanner=output.scanner,
                        status=status, version=token(output.version), ruleset=token(output.ruleset),
                        image_digest=output.image_digest, subject_digest=output.subject_digest, report_digest=hashlib.sha256(output.report.encode()).hexdigest(),
                        database_updated_at=output.database_updated_at, commit_sha=run.source["commit_sha"],
                        counts=dict(counts), components=components, detail=detail)
    db.add(report)
    db.flush()
    for key, (evidence, *additional) in sorted(ranked.items()):
        statement = insert(Finding).values(
            **scoped, fingerprint=key, category=evidence["category"], evidence=evidence,
            max_severity=SEVERITIES[evidence["severity"]], triage_state="open", last_seen_at=datetime.now(UTC),
        )
        identity = db.scalar(statement.on_conflict_do_update(
            constraint="finding_project_fingerprint", set_={
                "evidence": case((statement.excluded.max_severity >= Finding.max_severity, statement.excluded.evidence),
                                 else_=Finding.evidence),
                "max_severity": func.greatest(Finding.max_severity, statement.excluded.max_severity),
                "last_seen_at": func.greatest(Finding.last_seen_at, statement.excluded.last_seen_at),
            },
        ).returning(Finding.id))
        observation = {**evidence, "additional_occurrences": additional} if additional else evidence
        db.add(Observation(**scoped, report_id=report.id, finding_id=identity, evidence=observation))
    return report
