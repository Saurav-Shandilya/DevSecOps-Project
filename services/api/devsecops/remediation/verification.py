"""Compare independently recorded runs at their exact commits."""

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import insert, select

from ..agents.models import Document
from ..pipelines.graph import Graph, Policy, scanner_required
from ..pipelines.models import Result, Run, Version
from ..pipelines.state import TERMINAL, canonical_digest, now, stages_for
from ..scanning.models import Observation, ScanReport
from .models import Approval, Attempt, Event, FindingReview, Patch, Proposal


def records(db, model, run):
    return select(model).where(model.organization_id == run.organization_id, model.project_id == run.project_id)


def snapshot(db, run):
    graph = Graph.model_validate(db.get(Version, run.pipeline_version_id).graph)
    stages = stages_for(db, run)
    tests = {}
    for result in db.scalars(records(db, Result, run).where(Result.run_id == run.id)
                             .order_by(Result.created_at, Result.attempt_id)):
        tests[result.stage_id] = result.summary
    reports = {}
    for report in db.scalars(records(db, ScanReport, run).where(ScanReport.run_id == run.id)
                             .order_by(ScanReport.created_at, ScanReport.id)):
        reports[report.stage_id] = report
    findings = {}
    scans = {}
    for stage in graph.stages:
        if stage.adapter != "scan" or (record := reports.get(stages[stage.id].id)) is None:
            continue
        scans[stage.id] = record
        if record.status == "completed":
            for observation in db.scalars(records(db, Observation, run).where(Observation.report_id == record.id)):
                findings[observation.finding_id] = observation.evidence
    summary = {
        "run_id": str(run.id), "commit": run.source["commit_sha"], "status": run.status,
        "build": {spec.id: stages[spec.id].status for spec in graph.stages if spec.adapter == "build"},
        "tests": {spec.id: {key: tests[stages[spec.id].id].get(key) for key in ("passed", "failed", "skipped")}
                  for spec in graph.stages if spec.adapter == "test" and stages[spec.id].id in tests},
        "findings": {level: sum(value.get("severity") == level for value in findings.values())
                     if any(record.status == "completed" for record in scans.values()) else None
                     for level in ("critical", "high")},
        "policy": {"run_status": run.status, "configuration": str(run.configuration_id),
                   "required_scans": [spec.id for spec in graph.stages if scanner_required(spec, Policy.model_validate(run.policy))]},
        "scans": {key: {"id": str(record.id), "status": record.status, "digest": record.report_digest,
                        "version": record.version, "ruleset": record.ruleset} for key, record in scans.items()},
    }
    return summary, stages, scans, findings


def equivalent(before, after):
    return bool(before and after and before.status == after.status == "completed"
                and (before.scanner, before.version, before.ruleset, before.image_digest) ==
                (after.scanner, after.version, after.ruleset, after.image_digest)
                and (before.database_updated_at == after.database_updated_at or
                     before.database_updated_at and after.database_updated_at and
                     after.database_updated_at >= before.database_updated_at))


def compare(db, proposal, patch, attempt, before_run, after_run):
    before, original_stages, original_scans, original_findings = snapshot(db, before_run)
    after, stages, scans, findings = snapshot(db, after_run)
    new_findings = sorted(str(item) for item in findings.keys() - original_findings.keys())
    failed, incomplete = [], []
    expected_commit = attempt.operation.get("commit") or patch.validation["commit"]
    if (after["commit"] != expected_commit
            or before_run.pipeline_version_id != after_run.pipeline_version_id
            or before_run.configuration_id != after_run.configuration_id or before_run.policy != after_run.policy):
        incomplete.append("execution_binding_mismatch")
    if after_run.status in {"blocked", "canceled", "timed_out"}:
        incomplete.append(f"validation_{after_run.status}")
    elif after_run.status != "succeeded":
        failed.append("validation_failed")
    if new_findings and all(equivalent(original_scans.get(key), scans.get(key)) for key in scans):
        failed.append("new_security_findings")
    elif new_findings:
        incomplete.append("new_observations_under_different_coverage")
    for key in before["policy"]["required_scans"]:
        if not scans.get(key) or scans[key].status != "completed" or scans[key].commit_sha != after["commit"]:
            incomplete.append(f"required_scan_missing:{key}")
    for key, record in original_scans.items():
        if record.status == "completed" and (not equivalent(record, scans.get(key))
                                             or scans[key].commit_sha != after["commit"]):
            incomplete.append(f"scan_coverage_changed:{key}")
    for key, stage in original_stages.items():
        if stage.status == "succeeded" and stages[key].status != "succeeded":
            failed.append(f"stage_regression:{key}")
    if key := proposal.issue.get("stage"):
        if stages[key].status != "succeeded":
            failed.append("original_stage_not_fixed")
        if proposal.category == "test":
            previous, current = before["tests"].get(key), after["tests"].get(key)
            if not previous or not current or not previous["failed"]:
                incomplete.append("test_result_missing")
            elif (current["failed"] or current["passed"] < previous["passed"] + previous["failed"]
                  or current["skipped"] > previous["skipped"]):
                failed.append("test_failure_or_coverage_regression")
    if proposal.finding_id:
        original = next((row for row in original_scans.values() if str(row.id) == proposal.issue["report_id"]), None)
        if not original or not equivalent(original, scans.get(next(
            (key for key, value in original_scans.items() if value.id == original.id), None,
        ))):
            incomplete.append("original_finding_scan_not_comparable")
        if proposal.finding_id in findings:
            failed.append("original_finding_still_present")
    dependency = patch.plan.get("dependency")
    if dependency:
        def versions(reports):
            return {component["version"] for report in reports.values()
                    if report.scanner == "syft" and report.status == "completed"
                    for component in report.components if component["name"] == dependency["package"]}

        old, new = versions(original_scans), versions(scans)
        if not old or not new:
            incomplete.append("dependency_inventory_missing")
        elif old != {dependency["installed"]} or new != {dependency["target"]}:
            failed.append("dependency_version_not_verified")
    state = "incomplete" if incomplete else "unresolved" if failed else "verified"
    return {"state": state, "before": before, "after": after, "changed_files": patch.files,
            "new_findings": new_findings, "failures": failed, "limitations": incomplete,
            **({"changed_dependencies": [{**dependency, "before_versions": sorted(old), "after_versions": sorted(new)}]}
               if dependency else {})}


def finish_verification(db, run):
    if run.trigger != "remediation" or run.status not in TERMINAL:
        return
    db.flush()
    attempt = db.scalar(records(db, Attempt, run).where(Attempt.validation_run_id == run.id).with_for_update())
    if not attempt or attempt.verification is not None:
        return
    approval = db.scalar(records(db, Approval, run).where(Approval.id == attempt.approval_id))
    patch = db.scalar(records(db, Patch, run).where(Patch.id == approval.patch_id))
    proposal = db.scalar(records(db, Proposal, run).where(Proposal.id == patch.proposal_id))
    original = db.scalar(records(db, Run, run).where(Run.id == proposal.original_run_id))
    output = compare(db, proposal, patch, attempt, original, run)
    attempt.verification = output
    attempt.state = proposal.state = output["state"]
    attempt.finished_at = now()
    scope = {"organization_id": run.organization_id, "project_id": run.project_id}
    db.add(Event(**scope, proposal_id=proposal.id, approval_id=approval.id, kind="verification.completed",
                 payload={"state": output["state"], "run_id": str(run.id), "failures": output["failures"],
                          "limitations": output["limitations"]}))
    if output["state"] != "verified":
        return
    proof = {"kind": "remediation_verification", "id": str(attempt.id), "run_id": str(run.id),
             "original_run_id": str(original.id), "proposal_id": str(proposal.id), "commit": run.source["commit_sha"]}
    if proposal.finding_id:
        db.add(FindingReview(**scope, finding_id=proposal.finding_id, attempt_id=attempt.id,
                             disposition="verified_resolution", evidence=proof))
    content = (f"Independently verified {proposal.category} remediation at {proof['commit']}. "
               f"Original execution {original.id}. Validation execution {run.id}. "
               f"Changed files {', '.join(patch.files)}. Patch checksum {patch.checksum}.")
    db.execute(insert(Document).values(**scope, id=uuid4(), created_at=now(), collection="verified_outcomes",
        origin=str(attempt.id), revision=canonical_digest(proof), chunk=0, content=content,
        source=proof, expires_at=now() + timedelta(days=30)))
