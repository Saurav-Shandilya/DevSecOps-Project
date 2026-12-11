"""Phase 6 deterministic contracts and governance tests against real PostgreSQL."""

import json
import os
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_foundation import API, account, client, headers
from test_phase3 import prepared

from devsecops.db import context, engine
from devsecops.errors import Problem
from devsecops.pipelines.state import canonical_digest, now
from devsecops.remediation import writer
from devsecops.remediation.contracts import Binding, Draft
from devsecops.remediation.models import Approval, FindingReview
from devsecops.remediation.proposals import patch_for
from devsecops.scanning.models import Finding


def invite(api, auth, path):
    reviewer = client()
    identity, actor = account(reviewer, "Independent reviewer")
    invitation = api.post(path + "/invitations", headers=auth, json={
        "email": identity["email"], "role": "administrator",
    }).json()
    assert reviewer.post(API + "/invitations/accept", headers=headers(actor),
                         json={"code": invitation["code"]}).status_code == 201
    return reviewer, headers(actor)


def issue_and_scope():
    api, actor, auth, project, *_ = prepared()
    org = project.split("/projects/")[0]
    organization_id = UUID(org.rsplit("/", 1)[-1])
    project_id = UUID(project.rsplit("/", 1)[-1])
    finding_id = uuid4()
    qualified = os.getenv("TEST_EXECUTOR_DATABASE_URL")
    if not qualified:
        pytest.skip("No real PostgreSQL execution role is available.")
    broker = create_engine(qualified, hide_parameters=True)
    try:
        with Session(broker) as db, db.begin():
            db.add(Finding(id=finding_id, organization_id=organization_id, project_id=project_id,
                           fingerprint=uuid4().hex, category="dockerfile", last_seen_at=now(), max_severity=2,
                           triage_state="open", evidence={"rule": "DL3000"}))
    finally:
        broker.dispose()
    return api, actor, auth, org, project + "/remediation", finding_id


def test_patch_is_generated_from_one_pinned_line_and_rejects_credentials():
    original = '{\n  "entries": 2\n}\n'
    draft = Draft(line=2, replacement='  "entries": 3', hypothesis="Manifest count mismatch", expected="Build succeeds")
    diff = patch_for(draft, "settings.json", original)
    assert diff.startswith("--- a/settings.json\n+++ b/settings.json\n")
    assert diff.endswith("\n")
    assert '-  "entries": 2\n+  "entries": 3\n' in diff
    with pytest.raises(Problem, match="one existing line"):
        patch_for(draft.model_copy(update={"line": 4}), "settings.json", original)
    sensitive = draft.model_copy(update={"replacement": "  token = ghp_" + uuid4().hex})
    with pytest.raises(Problem, match="restricted material"):
        patch_for(sensitive, "settings.json", original)


def test_writer_denies_expired_changed_and_uncredentialed_requests(monkeypatch):
    token = uuid4().hex + uuid4().hex
    monkeypatch.setenv("REMEDIATION_TOKEN", token)
    payload = "--- a/settings.json\n+++ b/settings.json\n@@ -1 +1 @@\n-2\n+3\n"
    checksum = writer.sha256(payload.encode())
    base = "f" * 40
    binding = Binding(organization_id=uuid4(), project_id=uuid4(), proposal_id=uuid4(), patch_id=uuid4(),
                      original_run_id=uuid4(), configuration_id=uuid4(), pipeline_version_id=uuid4(),
                      policy_digest="a" * 64, reviewer_policy_revision=0, fixture="remediation-build",
                      base_sha=base, checksum=checksum).model_dump(mode="json")
    body = {"schema_version": "1", "fixture": "remediation-build", "base_sha": base, "diff": payload,
            "binding": binding, "binding_digest": canonical_digest(binding), "approval_id": str(uuid4()),
            "capability_id": str(uuid4()), "expires_at": (now() + timedelta(minutes=5)).isoformat()}
    api = TestClient(writer.app)
    assert api.post("/v1/apply", json=body).status_code == 403
    auth = {"X-Service-Token": token}
    assert api.post("/v1/apply", json={**body, "branch": "main"}, headers=auth).status_code == 422
    for altered in ({"diff": payload.replace("+3", "+4")}, {"base_sha": "e" * 40},
                    {"expires_at": (now() - timedelta(seconds=1)).isoformat()},
                    {"binding_digest": "b" * 64}):
        result = api.post("/v1/apply", json={**body, **altered}, headers=auth)
        assert result.status_code == 409
        assert result.json()["code"] == "execution_capability_invalid"


def test_finding_review_is_scoped_immutable_and_requires_independent_approval():
    api, actor, auth, org, base, finding_id = issue_and_scope()
    reviewer, reviewer_auth = invite(api, auth, org)
    extra, extra_auth = invite(api, auth, org)
    path = base + f"/findings/{finding_id}/reviews"
    proposal = api.post(path, headers=auth, json={
        "kind": "risk_acceptance", "justification": "Reviewed comparable scanner evidence for this test fixture.", "days": 1,
    })
    assert proposal.status_code == 201, proposal.text
    approval = proposal.json()["id"]
    decision = base + "/approvals/" + approval + "/decisions"
    assert api.post(decision, headers=auth, json={"action": "approve"}).status_code == 403
    outsider = client()
    account(outsider, "Cross tenant reviewer")
    assert outsider.get(base + "/approvals/" + approval).status_code == 404
    assert reviewer.post(decision, headers=reviewer_auth, json={"action": "approve"}).json()["state"] == "pending"
    assert reviewer.post(decision, headers=reviewer_auth, json={"action": "approve"}).json()["state"] == "pending"
    assert extra.post(decision, headers=extra_auth, json={"action": "approve"}).json()["state"] == "completed"
    assert api.get(path).json()["current"] == "risk_acceptance"
    details = api.get(base + "/approvals/" + approval).json()
    assert [item["action"] for item in details["decisions"]] == ["approve", "approve"]
    with Session(engine()) as db, db.begin():
        context(db, actor=UUID(actor["id"]), organization=UUID(org.rsplit("/", 1)[-1]))
        row = db.scalar(select(FindingReview).where(FindingReview.finding_id == finding_id))
        assert now() < row.expires_at < now() + timedelta(days=2)
        with pytest.raises(DBAPIError), db.begin_nested():
            db.execute(text("UPDATE remediation_approvals SET digest = :digest WHERE id = :id"),
                       {"digest": "f" * 64, "id": UUID(approval)})
        assert db.get(Approval, UUID(approval)).digest == details["digest"]
    reopened = api.post(path, headers=auth, json={
        "kind": "reopen", "justification": "Review evidence indicates this finding must be reopened.",
    }).json()
    assert reviewer.post(base + "/approvals/" + reopened["id"] + "/decisions",
                         headers=reviewer_auth, json={"action": "approve"}).json()["state"] == "completed"
    assert api.get(path).json()["current"] == "reopen"
    false_positive = api.post(path, headers=auth, json={
        "kind": "false_positive", "justification": "The synthetic scanner result requires a separate review.",
    }).json()
    reviewer_id = reviewer.get(API + "/me").json()["id"]
    assignment = api.put(base + "/approvals/" + false_positive["id"] + "/reviewer",
                         headers=auth, json={"reviewer_id": reviewer_id})
    assert assignment.status_code == 200 and assignment.json()["assigned_reviewer"] == reviewer_id
    assert reviewer.post(base + "/approvals/" + false_positive["id"] + "/decisions",
                         headers=reviewer_auth, json={"action": "approve"}).json()["state"] == "completed"
    assert api.get(path).json()["current"] == "false_positive"
    scoped_findings = api.get(org + "/security/findings", params={"disposition": "false_positive"}).json()["items"]
    assert [item["id"] for item in scoped_findings] == [str(finding_id)]
    dashboard = api.get(org + "/remediation/overview")
    assert dashboard.status_code == 200 and dashboard.json()["findings_awaiting"] == 0


@pytest.mark.parametrize("provider", ["github", "gitlab"])
def test_remote_adapter_contract_uses_new_draft_branch_and_exact_parent(provider):
    import httpx

    from devsecops.remediation.providers import GitHubWriter, GitLabWriter, RemoteIntent

    base, commit = "a" * 40, "b" * 40
    intent = RemoteIntent(organization_id=uuid4(), project_id=uuid4(), proposal_id=uuid4(), approval_id=uuid4(),
                          original_run_id=uuid4(), repository="sandbox/private-fixture", target_branch="main",
                          base=base, checksum="c" * 64, expires_at=now() + timedelta(minutes=5),
                          issue="Synthetic build failure", solution="Align fixture settings with the build requirements.",
                          risk="low", checks=["fixture build"], evidence_ids=[uuid4()],
                          files=[{"path": "settings.json", "content": '{"entries":3}\n', "original_commit": base}])
    calls = []

    def fake(request):
        path = request.url.path
        data = json.loads(request.content) if request.content else None
        calls.append((request.method, path, data))
        if path.endswith("/branches/main"):
            return httpx.Response(200, json={"commit": {"sha": base, "id": base}})
        if path.endswith("/" + intent.branch):
            return httpx.Response(404)
        if provider == "github":
            if path.endswith("/git/commits/" + base):
                return httpx.Response(200, json={"tree": {"sha": "d" * 40}})
            if path.endswith("/git/trees"):
                return httpx.Response(201, json={"sha": "e" * 40})
            if path.endswith("/git/commits"):
                assert data["parents"] == [base]
                return httpx.Response(201, json={"sha": commit})
            if path.endswith("/git/refs"):
                assert data == {"ref": "refs/heads/" + intent.branch, "sha": commit}
                return httpx.Response(201, json={})
            if path.endswith("/pulls") and request.method == "POST":
                assert data["draft"] and data["base"] == "main" and data["head"] == intent.branch
                return httpx.Response(201, json={"number": 3})
            if path.endswith("/pulls/3"):
                return httpx.Response(200, json={"number": 3, "html_url": "https://github.com/sandbox/private-fixture/pull/3",
                                                 "state": "open", "head": {"sha": commit}})
            if path.endswith("/reviews"):
                return httpx.Response(200, json=[])
        else:
            if path.endswith("/repository/commits"):
                assert data["start_sha"] == base and data["branch"] == intent.branch and not data["force"]
                return httpx.Response(201, json={"id": commit})
            if path.endswith("/merge_requests") and request.method == "POST":
                assert data["title"].startswith("Draft:") and data["target_branch"] == "main"
                assert data["source_branch"] == intent.branch
                return httpx.Response(201, json={"iid": 3})
            if path.endswith("/merge_requests/3"):
                return httpx.Response(200, json={"iid": 3, "web_url": "https://gitlab.com/sandbox/private-fixture/-/merge_requests/3",
                                                 "state": "opened", "sha": commit})
            if path.endswith("/approvals"):
                return httpx.Response(200, json={"approved": False})
            if path.endswith("/pipelines"):
                return httpx.Response(200, json=[{"id": 52}])
        if path.endswith(("/pulls", "/merge_requests")):
            return httpx.Response(200, json=[])
        pytest.fail(f"Unexpected provider operation {request.method} {path}")

    adapter = GitHubWriter if provider == "github" else GitLabWriter
    with httpx.Client(base_url=adapter.origin, transport=httpx.MockTransport(fake)) as transport:
        with pytest.raises(Problem, match="enrolled write scope"):
            adapter(transport, qualified_repository="other/private-fixture", intent=intent)
        result = adapter(transport, qualified_repository=intent.repository, intent=intent).execute()
    assert result["commit"] == commit and result["review"]["number"] == 3
    assert all(method in {"GET", "POST"} and not path.endswith("/merge") for method, path, _ in calls)
