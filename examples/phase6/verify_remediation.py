"""Run genuine private remediation journeys and write scoped evidence without credentials."""

import argparse
import json
import sys
import time
from pathlib import Path
from secrets import token_urlsafe
from uuid import uuid4

EXAMPLES = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(EXAMPLES / "phase3"), str(EXAMPLES / "phase5")]

from verify_ai import mcp, record  # noqa: E402
from verify_execution import API  # noqa: E402


class PrivateAPI(API):
    def __init__(self):
        super().__init__("https://localhost:8443", "infra/nginx/certs/localhost.crt")

    def reviewer(self):
        import copy
        import http.cookiejar
        import ssl
        from urllib.request import HTTPCookieProcessor, HTTPSHandler, build_opener

        actor = copy.copy(self)
        actor.browser = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()),
                                     HTTPSHandler(context=ssl.create_default_context(cafile="infra/nginx/certs/localhost.crt")))
        password = token_urlsafe(24)
        email = f"phase6-review-{uuid4()}@example.com"
        actor.csrf = actor.request("/auth/register", {"name": "Private remediation reviewer", "email": email,
                                                     "password": password}, expected=201)["csrf_token"]
        invitation = self.request(self.root + "/invitations", {"email": email, "role": "administrator"}, expected=201)
        actor.request("/invitations/accept", {"code": invitation["code"]}, expected=201)
        return actor


def wait_for(api, path, states):
    deadline = time.monotonic() + 185
    while time.monotonic() < deadline:
        current = api.request(path)
        if current["state"] in states:
            return current
        time.sleep(.7)
    raise TimeoutError(f"Current remediation state: {current['state']}")


def run_case(api, reviewer, destination, key, reject=False):
    draft = api.request(api.root + "/execution-fixtures/" + key + "/import", {}, expected=201)
    project = api.root + "/projects/" + draft["project_id"]
    draft = api.request(project + "/onboarding/detect", {"revision": draft["revision"]})
    detected = draft["detection"]["services"][0]
    config = {"project_name": draft["project_name"], "framework": detected["framework"], "root": ".",
              "runtime_version": detected["runtime"], "output_directory": "dist",
              "build": "npm run build", "test": "node --test"}
    draft = api.request(project + "/onboarding/build", {"revision": draft["revision"], "configuration": config}, method="PUT")
    graph = api.request(project + "/pipeline/preview", {})["graph"]
    before_path = api.start(project, draft, [], graph)
    docker, dependency = key.endswith("docker"), key.endswith("dependency")
    original = api.wait(before_path, {"succeeded" if docker or dependency else "failed"})
    request = {"run_id": original["id"], "question": "Investigate the recorded " +
               ("Dockerfile security finding" if docker else "dependency finding" if dependency
                else "test failure" if key.endswith("test") else "build failure")}
    if docker or dependency:
        findings = api.request(api.root + "/security/findings?project_id=" + draft["project_id"])["items"]
        finding = next(row for row in findings if row["rule"] == "DL3000") if docker else next(
            row for row in findings if row["package"] == "lodash" and (
                row["rule"] == "CVE-2026-4800" or "CVE-2026-4800" in row["advisories"]))
        request["finding_id"] = finding["id"]
    investigation = record(api, project, request)
    print(key, "original", original["status"], "investigation", investigation["investigation"]["state"], flush=True)
    api_path = project + "/remediation"
    job_id = investigation["investigation"]["id"]
    for _ in range(3):
        proposal = api.request(api_path + "/proposals", {"investigation_id": job_id})
        proposal_path = api_path + "/proposals/" + proposal["id"]
        detail = wait_for(api, proposal_path, {"pending_review", "blocked"})
        if detail["state"] == "pending_review":
            break
    print(key, detail["state"], detail["reason"], flush=True)
    if not detail["patch"]:
        (destination / (key + "-blocked.json")).write_text(json.dumps({"proposal": detail, "investigation": investigation}, indent=2) + "\n")
    assert detail["state"] == "pending_review", detail
    approval = detail["approval"]["id"]
    approval_path = api_path + "/approvals/" + approval
    api.request(approval_path + "/decisions", {"action": "approve"}, expected=403)
    outsider = PrivateAPI()
    outsider.request(approval_path + "/decisions", {"action": "approve"}, expected=404)
    denial = mcp(api, project + "/ai/mcp?run_id=" + original["id"], "tools/call", 22,
                 {"name": "apply_patch", "arguments": {}})
    assert denial["result"]["isError"]
    reviewer.request(approval_path + "/decisions", {"action": "reject" if reject else "approve",
                     "comment": "Reviewed the exact fixture code and validation requirements."})
    if reject:
        reviewer.request(approval_path + "/apply", {}, expected=409)
        final = api.request(proposal_path)
        assert final["state"] == "rejected" and final["attempt"] is None
        after = None
    else:
        operation = reviewer.request(approval_path + "/apply", {})
        assert operation["validation_run_id"], operation
        assert reviewer.request(approval_path + "/apply", {})["id"] == operation["id"]
        final = wait_for(api, proposal_path, {"verified", "unresolved", "incomplete"})
        assert final["attempt"]["operation"]["adapter"] == "local_git"
        assert final["attempt"]["operation"]["remote_request"]["state"] == "blocked"
        after_path = project + "/executions/" + operation["validation_run_id"]
        after = {"run": api.request(after_path), "logs": api.request(after_path + "/logs"),
                 "results": api.request(after_path + "/results"), "events": api.request(after_path + "/events")}
        assert after["run"]["source"]["commit_sha"] == operation["operation"]["commit"]
    evidence = {
        "investigation": investigation, "proposal": final, "approval": api.request(approval_path),
        "comparison": api.request(proposal_path + "/comparison"), "after": after,
        "before": {"run": original, "logs": api.request(before_path + "/logs"),
                   "results": api.request(before_path + "/results"), "events": api.request(before_path + "/events")},
        "denials": {"self_approval": 403, "cross_tenant_approval": 404, "mcp_write": True},
    }
    (destination / (key + ("-rejected" if reject else "") + ".json")).write_text(json.dumps(evidence, indent=2) + "\n")
    print(key, final["state"], final.get("attempt", {}).get("operation") if final.get("attempt") else "", flush=True)


def main(destination, cases):
    destination.mkdir(parents=True, exist_ok=True)
    api = PrivateAPI()
    reviewer = api.reviewer()
    profile = api.request(api.root + "/ai/settings")
    api.request(api.root + "/ai/settings", {**profile["profile"], "revision": profile["revision"], "enabled": True,
                "agents": ["build", "test", "security"], "context_chars": 4800, "output_tokens": 256,
                "timeout_seconds": 100, "deadline_seconds": 215, "daily_tokens": 500000}, method="PUT")
    assert api.request(api.root + "/ai/settings/probe", {})["status"] == "available"
    failed = []
    for name in cases:
        try:
            run_case(api, reviewer, destination, "remediation-" + ("build" if name == "rejected" else name),
                     name == "rejected")
        except (AssertionError, RuntimeError, TimeoutError, StopIteration) as error:
            print(name, type(error).__name__, str(error)[:250], flush=True)
            failed.append(name)
    if failed:
        raise SystemExit("Incomplete scenarios: " + ", ".join(failed))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--cases", nargs="+", default=["build", "test", "dependency", "docker", "rejected"])
    args = parser.parse_args()
    main(args.destination, args.cases)
