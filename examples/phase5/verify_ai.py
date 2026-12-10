"""Exercise the private model over HTTPS with real synthetic pipeline evidence."""

import argparse
import concurrent.futures
import json
import sys
import time
from pathlib import Path
from urllib.request import Request
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "phase3"))
from verify_execution import API  # noqa: E402


def mcp(api, path, method, request_id, params=None):
    message = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if request_id is not None:
        message["id"] = request_id
    request = Request(api.origin + "/api/v1" + path, data=json.dumps(message).encode(), headers={
        "Origin": api.origin, "X-CSRF-Token": api.csrf, "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-11-25",
    })
    with api.browser.open(request, timeout=20) as response:
        return json.load(response) if response.status == 200 else {"status": response.status}


def record(api, project, body):
    base = project + "/ai"
    job = api.request(base + "/investigations", {"request_id": str(uuid4()), **body}, expected=201)
    path = base + "/investigations/" + job["id"]
    deadline = time.monotonic() + 320
    while time.monotonic() < deadline:
        detail = api.request(path)
        if detail["state"] in {"completed", "blocked", "failed", "cancelled"}:
            return {"investigation": detail, "events": api.request(path + "/events")["items"],
                    "evidence": api.request(path + "/evidence")["items"]}
        time.sleep(1)
    raise TimeoutError("Investigation did not reach a terminal state.")


def verify_automatic(destination):
    api = API("https://localhost:8443", "infra/nginx/certs/localhost.crt")
    api.request(api.root + "/ai/settings", {"revision": 0, "enabled": True, "automatic": True, "agents": ["planner"]},
                method="PUT")
    project, _, _, _ = api.import_repository("node")
    base = project + "/ai/investigations"
    deadline = time.monotonic() + 105
    while time.monotonic() < deadline:
        records = api.request(base)["items"]
        if records:
            assert len(records) == 1 and records[0]["trigger"] == "repository", records
            path = base + "/" + records[0]["id"]
            result = api.request(path)
            if result["state"] == "completed":
                evidence = {"investigation": result, "events": api.request(path + "/events")["items"]}
                time.sleep(7)
                assert [item["id"] for item in api.request(base)["items"]] == [result["id"]]
                (destination / "automatic-routing.json").write_text(json.dumps(evidence, indent=2) + "\n")
                print("Repository analysis triggered one persistent investigation.", flush=True)
                return
        time.sleep(1)
    raise TimeoutError("Automatic investigation did not finish.")


def main(destination):
    api = API("https://localhost:8443", "infra/nginx/certs/localhost.crt")
    initial = api.request(api.root + "/ai/settings")
    profile = {**initial["profile"], "revision": initial["revision"], "enabled": True,
               "timeout_seconds": 75, "deadline_seconds": 260, "daily_tokens": 500000}
    api.request(api.root + "/ai/settings", profile, method="PUT")
    health = api.request(api.root + "/ai/settings/probe", {}, method="POST")
    print("Provider status", health["status"], flush=True)
    assert health["status"] == "available", health
    subjects = {}
    for key in ("build-failure", "test-failure", "security"):
        if key == "security":
            draft = api.request(api.root + "/execution-fixtures/security/import", {}, expected=201)
            project = api.root + "/projects/" + draft["project_id"]
            draft = api.request(project + "/onboarding/detect", {"revision": draft["revision"]})
            configuration = {"project_name": "Synthetic security coverage", "framework": "Python", "root": ".",
                             "build": "python -m compileall -q .", "test": "python -m unittest -v"}
            draft = api.request(project + "/onboarding/build", {"revision": draft["revision"], "configuration": configuration},
                                method="PUT")
            graph = api.request(project + "/pipeline/preview", {})["graph"]
            configs = []
        else:
            project, draft, configs, graph = api.import_repository(key)
        run_path = api.start(project, draft, configs, graph)
        subjects[key] = (project, run_path)
    subjects = {key: (project, api.wait(path, {"succeeded" if key == "security" else "failed"}))
                for key, (project, path) in subjects.items()}
    build_project, build = subjects["build-failure"]
    api.request(build_project + "/ai/memory", {"collection": "tool_docs", "title": "Build triage",
                "text": "Build troubleshooting begins with the recorded compilation result and the approved runtime."}, expected=201)
    server = build_project + "/ai/mcp?run_id=" + build["id"]
    initialized = mcp(api, server, "initialize", 1, {"protocolVersion": "2025-11-25",
                    "capabilities": {}, "clientInfo": {"name": "Phase 5 verification", "version": "1"}})
    assert initialized["result"]["protocolVersion"] == "2025-11-25"
    assert mcp(api, server, "notifications/initialized", None)["status"] == 202
    tools = mcp(api, server, "tools/list", 2)["result"]["tools"]
    logs = mcp(api, server, "tools/call", 3, {"name": "pipeline_logs", "arguments": {}})["result"]
    assert logs["structuredContent"]["evidence"]
    unauthorized = mcp(api, server, "tools/call", 4, {"name": "get_credentials", "arguments": {}})["result"]
    assert unauthorized["isError"]
    findings = api.request(api.root + "/security/findings")["items"]
    dependency = next(row for row in findings if row["category"] == "dependency")
    inputs = {
        "build": (build_project, {"run_id": build["id"]}),
        "test": (subjects["test-failure"][0], {"run_id": subjects["test-failure"][1]["id"],
                                             "question": "Why did this test fail?"}),
        "security": (subjects["security"][0], {"run_id": subjects["security"][1]["id"],
                                              "finding_id": dependency["id"]}),
    }
    destination.mkdir(parents=True, exist_ok=True)
    qualified = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        pending = {pool.submit(record, api, project, body): name for name, (project, body) in inputs.items()}
        for operation in concurrent.futures.as_completed(pending):
            name = pending[operation]
            result = operation.result()
            print(name, result["investigation"]["state"], result["investigation"]["usage"], flush=True)
            (destination / f"{name}.json").write_text(json.dumps(result, indent=2) + "\n")
            analysis = result["investigation"].get("result") or {}
            qualified[name] = any(section["agent"] == name and section["status"] == "analyzed"
                                  and section["observations"] and section["recommendations"]
                                  for section in analysis.get("sections", []))
    retrieval_deadline = time.monotonic() + 40
    retrieval = None
    while time.monotonic() < retrieval_deadline:
        memory = api.request(build_project + "/ai/memory")["items"]
        if any(item["origin"] == "Build triage" and item["embedding_model"] for item in memory):
            retrieval = api.request(build_project + "/ai/memory/search?q=compilation")
            break
        time.sleep(3)
    memory = api.request(build_project + "/ai/memory")["items"]
    (destination / "services.json").write_text(json.dumps({
        "provider": health, "mcp_server": initialized["result"]["serverInfo"],
        "mcp_tool_count": len(tools), "mcp_log_evidence": logs["structuredContent"]["evidence"],
        "unauthorized_tool_rejected": unauthorized["isError"], "memory": memory, "retrieval": retrieval,
        "qualified": qualified,
    }, indent=2) + "\n")
    assert all(qualified.values()), qualified
    assert retrieval and retrieval["mode"] == "hybrid" and retrieval["evidence"], retrieval
    verify_automatic(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    main(parser.parse_args().destination)
