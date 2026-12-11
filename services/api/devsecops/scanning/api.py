"""Workspace and execution security views over persisted, sanitized evidence."""

import json
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import func, select

from ..errors import Problem
from ..models import Project
from ..pipelines.service import lookup_run
from ..remediation.models import finding_disposition
from ..repositories.connections import prefix
from ..repositories.project_scope import ScopedProject, require_active
from ..security import DB, Principal
from ..workspaces import BUILDERS, MANAGERS, Scope, audit, lock_workspace_role, require_role
from .catalog import LABELS, SEVERITIES, Scanner
from .models import Finding, Observation, OrganizationPolicy, ScanReport
from .policy import Controls

workspace = APIRouter(prefix=prefix + "/security", tags=["Security"])
project = APIRouter(prefix=prefix + "/projects/{project_id}", tags=["Security"])


def finding_view(row: Finding, name: str | None = None):
    return {"id": row.id, "project_id": row.project_id, "project_name": name, "triage_state": row.triage_state,
            "assignee_id": row.assignee_id, "first_seen_at": row.created_at, "last_seen_at": row.last_seen_at,
            **row.evidence}


def report_view(row: ScanReport, name: str | None = None):
    return {"id": row.id, "project_id": row.project_id, "project_name": name, "run_id": row.run_id,
            "stage_id": row.stage_id, "attempt_id": row.attempt_id, "scanner": row.scanner, "name": LABELS[row.scanner],
            "status": row.status, "version": row.version, "ruleset": row.ruleset, "image_digest": row.image_digest,
            "subject_digest": row.subject_digest,
            "report_digest": row.report_digest, "database_updated_at": row.database_updated_at,
            "commit_sha": row.commit_sha, "detail": row.detail, "counts": row.counts,
            "component_count": len(row.components), "created_at": row.created_at}


@workspace.get("/overview")
def overview(db: DB, scope: Scope, project_id: UUID | None = None):
    constraints = (Finding.organization_id == scope.id,)
    scan_scope = (ScanReport.organization_id == scope.id,)
    if project_id:
        constraints += (Finding.project_id == project_id,)
        scan_scope += (ScanReport.project_id == project_id,)
    findings = dict(db.execute(select(Finding.max_severity, func.count()).where(*constraints)
                               .group_by(Finding.max_severity)).all())
    coverage = dict(db.execute(select(ScanReport.status, func.count()).where(*scan_scope)
                               .group_by(ScanReport.status)).all())
    categories = dict(db.execute(select(Finding.category, func.count()).where(*constraints)
                                 .group_by(Finding.category)).all())
    return {"severity": {key: findings.get(value, 0) for key, value in SEVERITIES.items()},
            "reports": coverage, "categories": categories, "total": sum(findings.values())}


@workspace.get("/findings")
def findings(db: DB, scope: Scope, project_id: UUID | None = None, severity: str | None = None,
             category: str | None = None, scanner: Scanner | None = None, before: UUID | None = None,
             q: str = Query("", max_length=100), limit: int = Query(30, ge=1, le=100),
             sort: Literal["recent", "severity"] = "recent",
             disposition: Literal["open", "verified_resolution", "false_positive", "risk_acceptance",
                                  "temporary_suppression", "reopen"] | None = None):
    constraints = [Finding.organization_id == scope.id]
    if project_id:
        constraints.append(Finding.project_id == project_id)
    if severity is not None:
        if severity not in SEVERITIES:
            raise Problem(422, "invalid_severity", "Choose a supported severity.")
        constraints.append(Finding.max_severity == SEVERITIES[severity])
    if category:
        constraints.append(Finding.category == category)
    if scanner:
        constraints.append(select(Observation.id).where(
            Observation.finding_id == Finding.id, Observation.evidence["scanner"].astext == scanner,
        ).exists())
    if q.strip():
        search = q.strip()
        constraints.append(
            Finding.evidence["rule"].astext.icontains(search, autoescape=True)
            | Finding.evidence["package"].astext.icontains(search, autoescape=True)
            | Finding.evidence["file"].astext.icontains(search, autoescape=True)
        )
    current_disposition = finding_disposition(Finding)
    if disposition:
        constraints.append(current_disposition == disposition)
    statement = select(Finding, Project.name, current_disposition).join(
        Project, Project.id == Finding.project_id).where(*constraints)
    if before:
        anchor = db.scalar(statement.with_only_columns(Finding).where(Finding.id == before))
        if anchor is None:
            raise Problem(404, "finding_cursor_unavailable", "Finding cursor unavailable.")
        previous = (Finding.last_seen_at < anchor.last_seen_at) | (
            (Finding.last_seen_at == anchor.last_seen_at) & (Finding.id < anchor.id)
        )
        if sort == "severity":
            previous = (Finding.max_severity < anchor.max_severity) | (
                (Finding.max_severity == anchor.max_severity) & previous
            )
        statement = statement.where(previous)
    order = (Finding.last_seen_at.desc(), Finding.id.desc())
    if sort == "severity":
        order = (Finding.max_severity.desc(), *order)
    items = list(db.execute(statement.order_by(*order).limit(limit + 1)))
    return {"items": [{**finding_view(row, name), "disposition": review} for row, name, review in items[:limit]],
            "next_cursor": items[limit - 1][0].id if len(items) > limit else None}


@workspace.get("/findings/{finding_id}")
def finding(finding_id: UUID, db: DB, scope: Scope):
    row = db.scalar(select(Finding).where(Finding.id == finding_id, Finding.organization_id == scope.id))
    if row is None:
        raise Problem(404, "finding_not_found", "Security finding not found.")
    provenance = db.execute(select(Observation, ScanReport).join(ScanReport, ScanReport.id == Observation.report_id)
                            .where(Observation.finding_id == row.id).order_by(Observation.created_at.desc()).limit(40))
    return {**finding_view(row), "observations": [
        {"report_id": report.id, "run_id": report.run_id, "scanner": report.scanner, "commit_sha": report.commit_sha,
         "created_at": observation.created_at, "evidence": observation.evidence} for observation, report in provenance
    ]}


@project.post("/security/findings/{finding_id}/review")
def review(finding_id: UUID, db: DB, scope: Scope, actor: Principal, project: ScopedProject):
    require_role(scope, BUILDERS)
    require_active(project)
    row = db.scalar(select(Finding).where(Finding.id == finding_id, Finding.project_id == project.id,
                                         Finding.organization_id == scope.id).with_for_update())
    if row is None:
        raise Problem(404, "finding_not_found", "Security finding not found.")
    if row.triage_state == "open" or row.assignee_id != actor.id:
        row.triage_state = "in_review"
        row.assignee_id = actor.id
        audit(db, scope.id, actor, "security.review_started", str(row.id), project_id=project.id)
    return finding_view(row)


def _reports(db: DB, org: UUID, *, project_id: UUID | None = None, run_id: UUID | None = None,
             before: UUID | None = None, scanner: Scanner | None = None):
    statement = select(ScanReport, Project.name).join(Project, Project.id == ScanReport.project_id).where(
        ScanReport.organization_id == org,
    )
    if project_id:
        statement = statement.where(ScanReport.project_id == project_id)
    if run_id:
        statement = statement.where(ScanReport.run_id == run_id)
    if scanner:
        statement = statement.where(ScanReport.scanner == scanner)
    if before:
        anchor = db.scalar(statement.with_only_columns(ScanReport).where(ScanReport.id == before))
        if anchor is None:
            raise Problem(404, "report_cursor_unavailable", "Scanner report cursor unavailable.")
        statement = statement.where((ScanReport.created_at < anchor.created_at) | (
            (ScanReport.created_at == anchor.created_at) & (ScanReport.id < anchor.id)
        ))
    items = list(db.execute(statement.order_by(ScanReport.created_at.desc(), ScanReport.id.desc()).limit(41)))
    return {"items": [report_view(row, name) for row, name in items[:40]],
            "next_cursor": items[39][0].id if len(items) > 40 else None}


@workspace.get("/reports")
def reports(db: DB, scope: Scope, project_id: UUID | None = None, before: UUID | None = None,
            scanner: Scanner | None = None):
    return _reports(db, scope.id, project_id=project_id, before=before, scanner=scanner)


@project.get("/executions/{run_id}/security")
def execution_reports(run_id: UUID, db: DB, scope: Scope, project: ScopedProject, before: UUID | None = None):
    lookup_run(db, project, run_id)
    return _reports(db, scope.id, project_id=project.id, run_id=run_id, before=before)


def scoped_report(db: DB, scope: Scope, report_id: UUID) -> ScanReport:
    row = db.scalar(select(ScanReport).where(ScanReport.organization_id == scope.id, ScanReport.id == report_id))
    if row is None:
        raise Problem(404, "report_not_found", "Scanner report not found.")
    return row


def _report_content(db: DB, row: ScanReport):
    observations = db.scalars(select(Observation).where(Observation.report_id == row.id)
                              .order_by(Observation.created_at, Observation.id).limit(2500))
    return {**report_view(row), "findings": [{"id": item.finding_id, **item.evidence} for item in observations],
            "components": row.components}


@workspace.get("/reports/{report_id}")
def report(report_id: UUID, db: DB, scope: Scope):
    return _report_content(db, scoped_report(db, scope, report_id))


@workspace.get("/reports/{report_id}/download")
def download(report_id: UUID, db: DB, scope: Scope):
    row = scoped_report(db, scope, report_id)
    content = json.dumps(jsonable_encoder(_report_content(db, row)), indent=2)
    return Response(content, media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="security-{row.scanner}-{row.id}.json"'})

class WorkspacePolicy(Controls):
    revision: int = Field(ge=0)


@workspace.get("/policy")
def read_policy(db: DB, scope: Scope):
    row = db.get(OrganizationPolicy, scope.id)
    return {"revision": row.revision if row else 0, **(row.rules if row else Controls().model_dump())}


@workspace.put("/policy")
def write_policy(body: WorkspacePolicy, db: DB, scope: Scope, actor: Principal):
    current = lock_workspace_role(db, scope, actor)
    require_role(current, MANAGERS)
    row = db.get(OrganizationPolicy, scope.id)
    revision = row.revision if row else 0
    if revision != body.revision:
        raise Problem(409, "security_policy_changed", "Reload the workspace policy before saving changes.")
    rules = body.model_dump(exclude={"revision"})
    rules["required_scanners"] = sorted(set(rules["required_scanners"]))
    if row:
        row.revision, row.rules, row.updated_at, row.updated_by = revision + 1, rules, datetime.now(UTC), actor.id
    else:
        db.add(OrganizationPolicy(organization_id=scope.id, revision=1, rules=rules,
                                  updated_at=datetime.now(UTC), updated_by=actor.id))
    audit(db, scope.id, actor, "security.workspace_policy_updated", f"v{revision + 1}")
    return {"revision": revision + 1, **rules}
