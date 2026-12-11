"""Controlled negative patch with real approval, Git writes and execution.

Run this in the private API container with the trusted fixture worker active.
The investigation uses the real local provider. Two deterministic model drafts
exercise the failure and revision paths. All other application services are real.
"""

import json
import time
from secrets import token_urlsafe
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from devsecops.config import settings
from devsecops.main import app
from devsecops.remediation import api as remediation

ORIGIN = settings().public_origin


class Client:
    def __init__(self):
        self.client = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN},
                                 client=(f"control-{uuid4()}", 1234))
        self.email = f"phase6-control-{uuid4()}@example.com"
        actor = self.call("/auth/register", {"name": "Controlled failure verification", "email": self.email,
                                             "password": token_urlsafe(20)}, expected=201)
        self.client.headers["X-CSRF-Token"] = actor["csrf_token"]

    def call(self, path, value=None, *, method=None, expected=200):
        response = self.client.request(method or ("POST" if value is not None else "GET"), "/api/v1" + path, json=value)
        if response.status_code != expected:
            raise RuntimeError(f"{path} returned {response.status_code}: {response.json().get('code')}")
        return response.json()

    def wait(self, path, field, values):
        deadline = time.monotonic() + 170
        while time.monotonic() < deadline:
            result = self.call(path)
            if result[field] in values:
                return result
            time.sleep(.8)
        raise TimeoutError(f"{path}: {result[field]}")


def generation(client, project, investigation, count):
    generate = remediation.generate_patch

    async def reply(*args, **kwargs):
        return {"content": json.dumps({"line": 2, "replacement": f'  "entries": {count}',
                                       "hypothesis": "Controlled fixture validation candidate"})}

    async def model_contract(*args, **kwargs):
        with patch("devsecops.remediation.proposals.call_gateway", reply):
            fixture, result = await generate(*args, **kwargs)
        result["model"] = {"provider": "deterministic_fixture", "model": "configured_negative_control", "usage": {}}
        return fixture, result

    with patch.object(remediation, "generate_patch", model_contract):
        proposal = client.call(project + "/remediation/proposals", {"investigation_id": investigation})
    path = project + "/remediation/proposals/" + proposal["id"]
    result = client.wait(path, "state", {"pending_review", "blocked"})
    assert result["state"] == "pending_review", result.get("reason")
    return path, result


def main():
    owner, reviewer = Client(), Client()
    root = "/organizations/" + owner.call("/organizations", {"name": "Private failed remediation control"},
                                         expected=201)["id"]
    invite = owner.call(root + "/invitations", {"email": reviewer.email, "role": "administrator"}, expected=201)
    reviewer.call("/invitations/accept", {"code": invite["code"]}, expected=201)
    owner.call(root + "/ai/settings", {"revision": 0, "enabled": True, "agents": ["build"], "timeout_seconds": 80,
                                      "deadline_seconds": 200}, method="PUT")
    imported = owner.call(root + "/execution-fixtures/remediation-build/import", {}, expected=201)
    project = root + "/projects/" + imported["project_id"]
    detected = owner.call(project + "/onboarding/detect", {"revision": imported["revision"]})
    configured = owner.call(project + "/onboarding/build", {"revision": detected["revision"], "configuration": {
        "project_name": "Failed remediation control", "framework": "Node.js", "root": ".",
        "build": "npm run build", "test": "node --test", "output_directory": "dist",
    }}, method="PUT")
    graph = owner.call(project + "/pipeline/preview", {})["graph"]
    version = owner.call(project + "/pipeline/versions", {"revision": configured["revision"], "graph": graph},
                         expected=201)
    execution = owner.call(project + "/executions", {"revision": configured["revision"], "pipeline_version_id": version["id"],
                           "environment": "testing", "environment_revision": 0, "skip_variables": True,
                           "request_id": str(uuid4())}, expected=201)
    original_path = project + "/executions/" + execution["id"]
    original = owner.wait(original_path, "status", {"failed"})
    job = owner.call(project + "/ai/investigations", {"request_id": str(uuid4()), "run_id": original["id"],
                    "question": "Investigate the actual build failure."}, expected=201)
    job_path = project + "/ai/investigations/" + job["id"]
    completed = owner.wait(job_path, "state", {"completed", "failed", "blocked"})
    assert completed["state"] == "completed", completed.get("error")

    path, first = generation(owner, project, job["id"], 4)
    approval_path = project + "/remediation/approvals/" + first["approval"]["id"]
    reviewer.call(approval_path + "/decisions", {"action": "approve", "comment": "Approved the private negative control."})
    attempt = reviewer.call(approval_path + "/apply", {})
    assert attempt["validation_run_id"], attempt["operation"]
    failed = owner.wait(path, "state", {"verified", "incomplete", "unresolved"})
    assert failed["state"] == "unresolved"
    assert "original_stage_not_fixed" in failed["attempt"]["verification"]["failures"]
    assert reviewer.call(approval_path + "/apply", {})["id"] == attempt["id"]

    _, revised = generation(owner, project, job["id"], 3)
    assert revised["patch"]["checksum"] != first["patch"]["checksum"]
    assert revised["approval"]["id"] != first["approval"]["id"] and revised["approval"]["state"] == "pending"
    new_approval = project + "/remediation/approvals/" + revised["approval"]["id"]
    reviewer.call(new_approval + "/apply", {}, expected=409)
    print(json.dumps({"mode": "deterministic_fixture_drafts", "investigation": completed,
                      "original": original, "original_logs": owner.call(original_path + "/logs"),
                      "failed": failed,
                      "failed_logs": owner.call(project + "/executions/" + attempt["validation_run_id"] + "/logs"),
                      "first_approval": owner.call(approval_path),
                      "revised": revised, "new_approval_required": True}, indent=2))


if __name__ == "__main__":
    main()
