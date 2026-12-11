"""Verify the actual fixture worker through the production-shaped HTTPS API."""

import argparse
import http.cookiejar
import json
import ssl
import time
import uuid
from pathlib import Path
from secrets import token_urlsafe
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, HTTPSHandler, Request, build_opener


class API:
    def __init__(self, origin, ca):
        self.origin = origin
        self.browser = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()),
                                    HTTPSHandler(context=ssl.create_default_context(cafile=ca)))
        self.csrf = ""
        self.csrf = self.request("/auth/register", {
            "name": "Phase 3 verification", "email": f"phase3-{uuid.uuid4()}@example.com", "password": token_urlsafe(24),
        }, expected=201)["csrf_token"]
        self.root = "/organizations/" + self.request("/organizations", {"name": "Phase 3 real execution"}, expected=201)["id"]

    def request(self, path, value=None, *, method=None, expected=200, timeout=15):
        body = json.dumps(value).encode() if value is not None else None
        request = Request(self.origin + "/api/v1" + path, data=body, method=method or ("POST" if body else "GET"),
                          headers={"Origin": self.origin, "Content-Type": "application/json", "X-CSRF-Token": self.csrf})
        try:
            response = self.browser.open(request, timeout=timeout)
        except HTTPError as exc:
            response = exc
        with response:
            raw = response.read()
            if response.status != expected:
                raise RuntimeError(f"{request.method} {path} returned {response.status} {json.loads(raw).get("code") if "problem+json" in response.headers.get("content-type", "") else ""}")
            return json.loads(raw) if "json" in response.headers.get("content-type", "") else raw

    def import_repository(self, key):
        value = self.request(self.root + "/execution-fixtures/" + key + "/import", {}, expected=201)
        project = self.root + "/projects/" + value["project_id"]
        value = self.request(project + "/onboarding/detect", {"revision": value["revision"]})
        configs = []
        for service in value["detection"]["services"]:
            configs.append({"project_name": value["project_name"], "framework": service["framework"],
                            "runtime_version": service["runtime"], "root": service["root"],
                            "output_directory": service["output_directory"], **service["commands"]})
        assert configs
        draft = self.request(project + "/onboarding/build", {"revision": value["revision"], "configuration": configs[0]},
                             method="PUT")
        graph = self.request(project + "/pipeline/preview", {"services": configs[1:]})["graph"]
        return project, draft, configs[1:], graph

    def start(self, project, draft, configs, graph, environment_revision=0, skip=True):
        version = self.request(project + "/pipeline/versions", {"revision": draft["revision"], "graph": graph,
                              "services": configs}, expected=201)
        body = {"revision": draft["revision"], "pipeline_version_id": version["id"], "environment": "testing",
                "environment_revision": environment_revision, "request_id": str(uuid.uuid4()), "skip_variables": skip}
        run = self.request(project + "/executions", body, expected=201)
        assert self.request(project + "/executions", body, expected=201)["id"] == run["id"]
        return project + "/executions/" + run["id"]

    def wait(self, path, expected):
        end = time.monotonic() + 185
        while time.monotonic() < end:
            run = self.request(path)
            if run["status"] in expected:
                return run
            if run["status"] in {"failed", "succeeded", "timed_out", "canceled", "blocked"}:
                raise RuntimeError(f"Unexpected terminal status: {run['status']}; {run['stages']}")
            time.sleep(.35)
        raise TimeoutError("Timed out waiting for actual worker execution")


def main(origin, ca, destination, only):
    api = API(origin, ca)
    evidence = destination / "fixture-executions.json"
    result = json.loads(evidence.read_bytes()) if evidence.exists() else {}
    for key, final in (("node", "succeeded"), ("build-failure", "failed"), ("test-failure", "failed"),
                       ("python", "succeeded"), ("go", "succeeded"), ("multi", "succeeded"),
                       ("timeout", "timed_out"), ("cancel", "canceled")):
        if only and key not in only:
            continue
        if key == "cancel" and "timeout" in result:
            api = API(origin, ca)
        project, draft, services, graph = api.import_repository("timeout" if key == "cancel" else key)
        env_rev, skip = 0, True
        if key == "node":
            for provider, filename in (("github", "github-actions.yml"), ("gitlab", "gitlab-ci.yml")):
                workflow = api.request(project + "/pipeline/export", {"graph": graph, "provider": provider})
                (destination / filename).write_text(workflow["text"])
        if key == "python":
            api.request(project + "/environments/testing/variables/PHASE3_TEST_MARKER", {
                "name": "PHASE3_TEST_MARKER", "revision": 0, "value": "fixture-marker",
                "required": True, "sensitive": True, "availability": "runtime",
            }, method="PUT")
            stage = next(item for item in graph["stages"] if item["adapter"] == "test")
            stage["variables"] = ["PHASE3_TEST_MARKER"]
            env_rev, skip = 1, False
        if key in {"timeout", "cancel"}:
            next(item for item in graph["stages"] if item["adapter"] == "build")["timeout_seconds"] = 6 if key == "timeout" else 40
        path = api.start(project, draft, services, graph, env_rev, skip)
        if key == "cancel":
            end = time.monotonic() + 35
            while time.monotonic() < end:
                if any(item["status"] == "running" and item["key"] == "build-1" for item in api.request(path)["stages"]):
                    break
                time.sleep(.2)
            else:
                raise TimeoutError("Worker did not start cancellation fixture")
            api.request(path + "/cancel", {"request_id": str(uuid.uuid4())})
        run = api.wait(path, {final})
        if key == "build-failure":
            api.request(path + "/retry", {"request_id": str(uuid.uuid4())})
            run = api.wait(path, {"failed"})
            assert next(item for item in run["stages"] if item["key"] == "build-1")["attempt_count"] == 2
        findings = api.request(path + "/results")
        logs = api.request(path + "/logs")
        events = api.request(path + "/events")
        for item in findings["artifacts"]:
            import hashlib
            data = api.request(path + "/artifacts/" + item["id"])
            assert hashlib.sha256(data).hexdigest() == item["sha256"]
        if key == "python":
            assert findings["tests"][0]["passed"] == 2
            assert findings["tests"][0]["skipped"] == 0
            assert "fixture-marker" not in json.dumps({"events": events, "logs": logs, "results": findings})
            assert len([item for item in events["items"] if item["kind"] == "stage.variables_redeemed"]) == 1
        if key == "multi":
            build_and_test = [item for item in run["stages"] if item["key"].startswith(("build-", "test-"))]
            assert len(build_and_test) == 4
            assert min(item["completed_at"] for item in build_and_test) > sorted(
                item["started_at"] for item in build_and_test
            )[1]
        if key == "node":
            request = {"request_id": str(uuid.uuid4())}
            first = api.request(path + "/rerun", request)
            repeated = api.request(path + "/rerun", request)
            assert first["id"] == repeated["id"] and first["id"] != run["id"]
            rerun = api.wait(project + "/executions/" + first["id"], {"succeeded"})
            assert rerun["configuration_id"] == run["configuration_id"]
            assert rerun["pipeline_version_id"] == run["pipeline_version_id"]
            assert rerun["source"]["commit_sha"] == run["source"]["commit_sha"]
            result["node_rerun"] = {"execution_id": rerun["id"], "original_execution": run["id"],
                                    "snapshot": rerun["configuration_id"], "version": rerun["pipeline_version_id"],
                                    "commit": rerun["source"]["commit_sha"], "status": rerun["status"]}
        result[key] = {"execution_id": run["id"], "snapshot": run["configuration_id"], "version": run["pipeline_version_id"],
                       "commit": run["source"]["commit_sha"], "status": run["status"], "stages": run["stages"],
                       "results": findings, "logs": logs["items"], "events": events["items"]}
        evidence.write_text(json.dumps(result, indent=2) + "\n")
        print(f"{key}: {run['status']} ({len(logs['items'])} log records)", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="https://localhost:8443")
    parser.add_argument("--ca", default="infra/nginx/certs/localhost.crt")
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--only", action="append", default=[])
    args = parser.parse_args()
    args.destination.mkdir(parents=True, exist_ok=True)
    main(args.url, args.ca, args.destination, args.only)
