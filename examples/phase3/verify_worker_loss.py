"""Exercise an actual fixture worker crash and verify fencing and sandbox cleanup."""

import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import suppress
from pathlib import Path

from build_catalog import main as build_catalog
from verify_execution import API

ROOT = Path(__file__).resolve().parents[2]


def matches(attempt_id: str) -> bool:
    output = subprocess.check_output(["docker", "ps", "-q", "--filter", f"label=io.devsecops.attempt={attempt_id}"])
    return bool(output.strip())


def wait_for(predicate, timeout=55):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        result = predicate()
        if result:
            return result
        time.sleep(.4)
    raise TimeoutError("The expected worker recovery condition did not occur.")


def verify():
    origin = "https://localhost:8443"
    certificate = ROOT / "infra/nginx/certs/localhost.crt"
    setup = (ROOT / ".env").read_text().splitlines()
    key = next(line.partition("=")[2] for line in setup if line.startswith("FIXTURE_WORKER_TOKEN="))
    api = API(origin, str(certificate))
    path = None
    child = None
    with tempfile.TemporaryDirectory(prefix="phase3-recovery-") as directory:
        catalog = Path(directory)
        build_catalog(catalog)

        def start_worker():
            return subprocess.Popen([sys.executable, str(ROOT / "services/worker/runner.py"), "--profile", "trusted-fixture",
                                     "--url", origin, "--ca", str(certificate), "--catalog", str(catalog / "catalog.json")],
                                    env={**os.environ, "DEVSECOPS_WORKER_ENROLLMENT": key})

        def attempt(number: int, status: str):
            results = api.request(path + "/results")
            stage = next(item["id"] for item in api.request(path)["stages"] if item["key"] == "build-1")
            return next((row for row in results["attempts"] if row["number"] == number and row["status"] == status
                         and row["stage_id"] == stage), None)

        try:
            child = start_worker()
            project, draft, services, graph = api.import_repository("timeout")
            build = next(item for item in graph["stages"] if item["adapter"] == "build")
            build.update(timeout_seconds=90, retries=1)
            path = api.start(project, draft, services, graph)
            first = wait_for(lambda: attempt(1, "running"))
            wait_for(lambda: matches(first["id"]), 12)
            wait_for(lambda: any("Waiting inside fixture build" in item["text"] for item in api.request(path + "/logs")["items"]), 12)
            crash_at = time.monotonic()
            child.kill()
            child.wait(timeout=8)
            wait_for(lambda: not matches(first["id"]), 12)
            cleanup_seconds = round(time.monotonic() - crash_at, 2)
            child = start_worker()
            recovered = wait_for(lambda: attempt(1, "failed"), 62)
            resumed = wait_for(lambda: attempt(2, "running"), 25)
            api.request(path + "/cancel", {"request_id": str(uuid.uuid4())})
            wait_for(lambda: not matches(resumed["id"]), 18)
            evidence = {"execution_id": path.rsplit("/", 1)[1], "fixture_only": True,
                        "watchdog_cleanup_seconds": cleanup_seconds, "expired_attempt": recovered,
                        "reattempt_id": resumed["id"], "after_cancel": api.request(path)["status"]}
            target = ROOT / "docs/evidence/phase3/worker-recovery.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(evidence, indent=2) + "\n")
            print("Worker crash removed its sandbox, expired the previous attempt, and scheduled a new attempt.")
        finally:
            if path:
                with suppress(RuntimeError, OSError):
                    if api.request(path)["status"] in {"running", "queued", "preparing"}:
                        api.request(path + "/cancel", {"request_id": str(uuid.uuid4())})
            if child and child.poll() is None:
                child.terminate()
                child.wait(timeout=12)


if __name__ == "__main__":
    verify()
