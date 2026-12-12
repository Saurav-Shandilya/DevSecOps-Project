"""Run the private Docker delivery acceptance scenarios through the HTTPS API."""

import argparse
import copy
import hashlib
import http.cookiejar
import json
import os
import ssl
import subprocess
import sys
import tarfile
import time
from io import BytesIO
from pathlib import Path
from secrets import token_urlsafe
from urllib.request import HTTPCookieProcessor, HTTPSHandler, build_opener
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
CA = ROOT / "infra/nginx/certs/localhost.crt"
ORIGIN = "https://localhost:8443"
sys.path.insert(0, str(ROOT / "examples/phase3"))
from verify_execution import API  # noqa: E402


def reviewer(owner):
    actor = copy.copy(owner)
    actor.browser = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()),
                                 HTTPSHandler(context=ssl.create_default_context(cafile=CA)))
    email = f"phase7-review-{uuid4()}@example.com"
    actor.csrf = actor.request("/auth/register", {"name": "Private delivery reviewer", "email": email,
                               "password": token_urlsafe(24)}, expected=201)["csrf_token"]
    invitation = owner.request(owner.root + "/invitations", {"email": email, "role": "administrator"}, expected=201)
    actor.request("/invitations/accept", {"code": invitation["code"]}, expected=201)
    return actor


def write(directory, name, evidence):
    (directory / (name + ".json")).write_text(json.dumps(evidence, indent=2) + "\n")
    print(name, flush=True)


def config(owner, project, environment, revision):
    draft = owner.request(project + "/onboarding")
    return owner.request(project + "/onboarding/publish", {
        "environment": environment, "environment_revision": revision, "revision": draft["revision"],
        "skip_variables": not revision,
    }, expected=201)["id"]


def set_variable(owner, project, environment, name, value, revision, sensitive=False):
    return owner.request(project + f"/environments/{environment}/variables/{name}", {
        "revision": revision, "name": name, "value": value, "sensitive": sensitive, "required": False,
        "availability": "runtime",
    }, method="PUT")


def admit(owner, root, catalog, project, pipeline, run):
    result = owner.request(pipeline + "/results")
    output = next(item for item in result["artifacts"] if item["kind"] == "build_output")
    archive = owner.request(pipeline + "/artifacts/" + output["id"])
    assert hashlib.sha256(archive).hexdigest() == output["sha256"]
    with tarfile.open(fileobj=BytesIO(archive), mode="r:gz") as tar:
        binary = tar.extractfile("dist/server").read()
    commit = run["source"]["commit_sha"]
    build = root / "image-context"
    build.mkdir(exist_ok=True)
    (build / "server").write_bytes(binary)
    (build / "server").chmod(0o555)
    (build / "Dockerfile").write_bytes((ROOT / "examples/phase3/delivery/Dockerfile").read_bytes())
    name = "devsecops-delivery-fixture:" + commit
    subprocess.run(["docker", "build", "--network", "none", "--build-arg", "SOURCE_REVISION=" + commit,
                    "--tag", name, str(build)], check=True, stdout=subprocess.DEVNULL)
    data = subprocess.check_output(["docker", "image", "save", name])
    digest = hashlib.sha256(data).hexdigest()
    blobs = catalog / "blobs"
    blobs.mkdir(exist_ok=True)
    (blobs / (digest + ".tar")).write_bytes(data)
    binding = catalog / owner.root.rsplit("/", 1)[1] / project.rsplit("/", 1)[1]
    binding.mkdir(parents=True, exist_ok=True)
    (binding / (commit + ".json")).write_text(json.dumps({
        "commit_sha": commit, "format": "docker-archive", "sha256": digest,
    }))
    return "sha256:" + digest


def make_target(owner, project, provider, environment, services):
    return owner.request(project + "/deployment-targets", {
        "name": "Private " + provider, "environment": environment, "provider": provider, "require_approval": True,
        "health_timeout": 8, "health_interval": 1, "services": services,
    }, expected=201)["id"]


def collect(owner, project, identity, status, deadline=100):
    path = project + "/deployments/" + identity
    stop = time.monotonic() + deadline
    while time.monotonic() < stop:
        row = owner.request(path)
        if row["state"] in {"healthy", "failed", "blocked", "cancelled", "rolled_back"}:
            evidence = {"deployment": row, "events": owner.request(path + "/events")["items"]}
            if row["state"] != status:
                print(json.dumps(evidence), flush=True)
                raise AssertionError(f'{identity} finished {row["state"]} ({row["reason"]})')
            return evidence
        time.sleep(.5)
    raise TimeoutError(f"Deployment {identity} never reached {status}.")


def approve(owner, admin, path, pending):
    body = {"decision": "approve", "binding_digest": pending["binding_digest"]}
    assert owner.request(path + "/review", body, expected=403)["code"] == "self_approval_denied"
    assert admin.request(path + "/review", {**body, "binding_digest": "0" * 64},
                         expected=409)["code"] == "approval_stale"
    assert admin.request(path + "/review", body)["state"] == "queued"


def main(args):
    os.umask(0o077)
    owner = API(ORIGIN, str(CA))
    admin = reviewer(owner)
    args.work.mkdir(parents=True, exist_ok=True)
    args.evidence.mkdir(parents=True, exist_ok=True)
    draft = owner.request(owner.root + "/execution-fixtures/delivery/import", {}, expected=201)
    project = owner.root + "/projects/" + draft["project_id"]
    draft = owner.request(project + "/onboarding/detect", {"revision": draft["revision"]})
    build = {
        "project_name": "Private delivery application", "framework": "Go", "root": ".",
        "runtime_version": "1.24", "output_directory": "dist", "dockerfile": "Dockerfile",
        "build": "CGO_ENABLED=0 go build -trimpath -ldflags='-s -w' -o dist/server .",
        "test": "go test -json ./...",
    }
    draft = owner.request(project + "/onboarding/build", {"revision": draft["revision"], "configuration": build}, method="PUT")
    graph = owner.request(project + "/pipeline/preview", {})["graph"]
    for stage in graph["stages"]:
        if stage["adapter"] in {"build", "test"}:
            stage["resources"].update(storage_mb=512, memory_mb=1024)
    print("Building the pinned application", project, flush=True)
    first = owner.start(project, draft, [], graph)
    original = owner.wait(first, {"succeeded"})
    digest = admit(owner, args.work, args.catalog, project, first, original)
    print("Admitted application archive", digest, flush=True)
    rerun = owner.request(first + "/rerun", {"request_id": str(uuid4())})
    verified = owner.wait(project + "/executions/" + rerun["id"], {"succeeded"})
    release = owner.request(project + "/releases", {"run_id": verified["id"], "application_version": "1.0.0"}, expected=201)
    write(args.evidence, "release", release)
    assert release["state"] == "ready", release["policy"]
    assert release["provenance"]["image_archive_digest"] == digest
    single = make_target(owner, project, "docker", "testing", [{"name": "app", "port": 8080, "variables": ["FIXTURE_MODE"]}])
    compose = make_target(owner, project, "compose", "preview", [
        {"name": "frontend", "port": 8080, "variables": ["FIXTURE_BACKEND", "FIXTURE_MODE"]},
        {"name": "backend", "port": 8080},
    ])
    token = token_urlsafe(36)
    runner_env = dict(os.environ, DELIVERY_WORKER_TOKEN=token, DELIVERY_WORKER_TARGETS=f"{single},{compose}")
    subprocess.run(["docker", "compose", "--profile", "local-delivery", "up", "-d", "--no-deps", "delivery-broker"],
                   check=True, env=runner_env)
    worker = subprocess.Popen([sys.executable, str(ROOT / "services/delivery/worker.py"), "--ca", str(CA),
                               "--target", single, "--target", compose, "--catalog", str(args.catalog)], env=runner_env)
    try:
        canary = "synthetic-" + token_urlsafe(18)
        set_variable(owner, project, "testing", "FIXTURE_MODE", canary, 0, sensitive=True)
        initial_config = config(owner, project, "testing", 1)

        def request(target, config_id):
            body = {"target_id": target, "configuration_id": config_id, "release_id": release["id"],
                    "request_id": str(uuid4())}
            row = owner.request(project + "/deployments", body, expected=201)
            assert row["state"] == "awaiting_approval", row
            assert owner.request(project + "/deployments", body, expected=201)["id"] == row["id"]
            assert owner.request(project + "/deployments", {**body, "request_id": str(uuid4())}, expected=409)["code"] == (
                "environment_deployment_active"
            )
            return row, project + "/deployments/" + row["id"]

        pending, path = request(single, initial_config)
        assert len(owner.request(path + "/events")["items"]) == 1
        outsider = API(ORIGIN, str(CA))
        assert outsider.request(path, expected=404)["code"] == "workspace_not_found"
        approve(owner, admin, path, pending)
        healthy = collect(owner, project, pending["id"], "healthy")
        assert canary not in json.dumps(healthy)
        write(args.evidence, "docker", healthy)

        set_variable(owner, project, "preview", "FIXTURE_BACKEND", "backend:8080", 0)
        set_variable(owner, project, "preview", "FIXTURE_MODE", canary, 1, sensitive=True)
        composed, path = request(compose, config(owner, project, "preview", 2))
        approve(owner, admin, path, composed)
        evidence = collect(owner, project, composed["id"], "healthy")
        assert {event["data"]["service"] for event in evidence["events"] if event["kind"] == "deployment.health"} == {
            "frontend", "backend"
        }
        assert canary not in json.dumps(evidence)
        write(args.evidence, "compose", evidence)

        set_variable(owner, project, "testing", "FIXTURE_MODE", "unhealthy", 1)
        broken, path = request(single, config(owner, project, "testing", 2))
        approve(owner, admin, path, broken)
        write(args.evidence, "failed-health", collect(owner, project, broken["id"], "failed"))
        rollback = owner.request(path + "/rollback", {"request_id": str(uuid4()),
                                 "restore_deployment_id": pending["id"], "database_compatibility_reviewed": True}, expected=201)
        approve(owner, admin, project + "/deployments/" + rollback["id"], rollback)
        write(args.evidence, "rollback", collect(owner, project, rollback["id"], "rolled_back"))

        cancelled, path = request(single, config(owner, project, "testing", 2))
        assert owner.request(path + "/cancel", {})["state"] == "cancelled"
        write(args.evidence, "cancelled", collect(owner, project, cancelled["id"], "cancelled"))
        web_session = next(cookie for handler in owner.browser.handlers if isinstance(handler, HTTPCookieProcessor)
                           for cookie in handler.cookiejar if cookie.name == "__Host-devsecops-session")
        (args.work / "browser-session.json").write_text(json.dumps({"cookie": web_session.value,
            "workspace": owner.root.rsplit("/", 1)[1], "project": draft["project_id"], "deployment": rollback["id"]}))
    finally:
        worker.terminate()
        worker.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--catalog", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    main(parser.parse_args())
