"""GitHub Actions operations performed only in the credential-bearing source service."""

import base64
import hashlib
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import Field

from ..errors import Problem
from ..pipelines.github_workflow import WORKFLOW_PATH
from ..pipelines.graph import Contract
from .internal import call
from .providers import SHA, Provider
from .vault import OpenItem

WORKFLOW_NAME = "devsecops.yml"
LIMIT = 8 * 1024 * 1024


class ActionsOperation(Contract):
    operation: Literal["inspect", "sync", "dispatch", "discover", "run", "cancel", "retry", "rerun", "job_log", "artifacts", "artifact", "variable"]
    credential: OpenItem
    repository_id: int = Field(gt=0)
    path: str = Field(min_length=3, max_length=250)
    branch: str = Field(default="", max_length=250)
    commit: str = Field(default="", pattern=r"^(?:[0-9a-f]{40})?$")
    blob: str | None = Field(default=None, pattern=r"^[0-9a-f]{40}$")
    workflow: str = Field(default="", max_length=96000)
    request_id: UUID | None = None
    run_id: int | None = Field(default=None, gt=0)
    object_id: int | None = Field(default=None, gt=0)
    variable: OpenItem | None = None
    name: str = Field(default="", pattern=r"^(?:[A-Z_][A-Z0-9_]{0,127})?$")
    environment: Literal["development", "preview", "testing", "staging"] | None = None
    variable_kind: Literal["secret", "variable"] = "secret"
    replace: bool = False


def blob_sha(raw: bytes) -> str:
    return hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()


class Actions:
    def __init__(self, provider: Provider, body: ActionsOperation):
        self.provider = provider
        self.body = body
        self.base = provider.base(body.path)

    def request(self, method, suffix, **kwargs):
        return self.provider._request(method, self.base + suffix, **kwargs)

    def get(self, suffix, *, missing=False, **kwargs):
        try:
            return self.request("GET", suffix, **kwargs).json()
        except Problem as error:
            if missing and error.status == 404:
                return None
            raise

    def workflow_blob(self, commit):
        if not SHA.fullmatch(commit):
            raise Problem(422, "github_commit_required", "An exact GitHub commit is required.")
        item = self.get("/contents/" + WORKFLOW_PATH, params={"ref": commit}, missing=True)
        if item is None:
            return None
        if item.get("type") != "file" or not SHA.fullmatch(item.get("sha", "")):
            raise Problem(409, "github_workflow_file_unsupported", "The workflow path must be a regular file.")
        return item["sha"]

    def inspect(self):
        repository = self.provider.repository(self.body.path)
        if repository["external_id"] != str(self.body.repository_id):
            raise Problem(409, "github_repository_changed", "The GitHub repository identity changed.")
        if not self.body.branch:
            raise Problem(422, "github_branch_required", "Select a GitHub branch.")
        branch = self.provider.branch(self.body.path, self.body.branch)
        return {"commit": branch["sha"], "blob": self.workflow_blob(branch["sha"]),
                "default_branch": repository["default_branch"]}

    def sync(self):
        body = self.body
        if not body.request_id or not body.workflow or not body.commit:
            raise Problem(422, "github_review_required", "Review a generated workflow revision before synchronization.")
        generated = blob_sha(body.workflow.encode())
        isolated = f"devsecops/workflow/{body.request_id}"
        ref_suffix = "/git/ref/heads/" + isolated
        current = self.inspect()
        if current["blob"] == generated:
            return {"status": "installed", "commit": current["commit"]}
        if current["commit"] != body.commit or current["blob"] != body.blob:
            raise Problem(409, "github_workflow_review_stale", "The GitHub target changed. Review a new workflow revision.")
        if body.branch.startswith("devsecops/workflow/"):
            raise Problem(422, "github_reserved_branch", "Choose a target branch outside the workflow review namespace.")
        ref = self.get(ref_suffix, missing=True)
        if ref is None:
            parent = self.get("/git/commits/" + body.commit)
            tree = self.request("POST", "/git/trees", json={"base_tree": parent["tree"]["sha"], "tree": [
                {"path": WORKFLOW_PATH, "mode": "100644", "type": "blob", "content": body.workflow},
            ]}).json()["sha"]
            commit = self.request("POST", "/git/commits", json={"message": "Synchronize DevSecOps workflow",
                                 "tree": tree, "parents": [body.commit]}).json()["sha"]
            self.request("POST", "/git/refs", json={"ref": "refs/heads/" + isolated, "sha": commit})
        else:
            commit = ref["object"]["sha"]
        item = self.get("/commits/" + commit)
        changed = [file["filename"] for file in item["files"]]
        if ([p["sha"] for p in item["parents"]] != [body.commit] or changed != [WORKFLOW_PATH]
                or self.workflow_blob(commit) != generated):
            raise Problem(409, "github_workflow_branch_conflict", "The isolated workflow branch has unexpected changes.")
        owner = body.path.split("/", 1)[0]
        pulls = self.get("/pulls", params={"head": f"{owner}:{isolated}", "base": body.branch, "state": "all"})
        if pulls:
            pull = pulls[0]
            if pull["state"] != "open" or pull["head"]["sha"] != commit:
                raise Problem(409, "github_workflow_pr_closed", "The previous review is closed or changed. Create a new revision.")
        else:
            pull = self.request("POST", "/pulls", json={"title": "Synchronize DevSecOps workflow", "head": isolated,
                                "base": body.branch, "body": "Review the generated workflow before merging."}).json()
        return {"status": "merge_required", "commit": commit, "branch": isolated,
                "pull_request": int(pull["number"])}

    def dispatch(self):
        body = self.body
        if not body.request_id or not body.commit or not body.blob:
            raise Problem(422, "github_dispatch_binding_required", "Select a reviewed workflow and commit.")
        current = self.inspect()
        if current["commit"] != body.commit or current["blob"] != body.blob:
            raise Problem(409, "github_workflow_not_installed", "Merge the GitHub workflow and refresh project detection at the branch head.")
        head = self.provider.branch(body.path, current["default_branch"])["sha"]
        if self.workflow_blob(head) is None:
            raise Problem(409, "github_default_workflow_required", "GitHub requires the workflow on its default branch for manual dispatch.")
        reply = self.request("POST", f"/actions/workflows/{WORKFLOW_NAME}/dispatches", json={
            "ref": body.branch, "inputs": {"request_id": str(body.request_id), "run_environment": body.environment or "testing"},
        })
        return {"run_id": reply.json().get("workflow_run_id") if reply.content else None}

    def discover(self):
        params = {"per_page": 20}
        if self.body.request_id:
            params.update(event="workflow_dispatch", branch=self.body.branch, head_sha=self.body.commit)
        result = self.get(f"/actions/workflows/{WORKFLOW_NAME}/runs", params=params)
        items = result["workflow_runs"]
        if self.body.request_id:
            items = [item for item in items if item.get("display_title") == "DevSecOps " + str(self.body.request_id)]
        return {"items": [self.run_view(item) for item in items]}

    def run_view(self, run):
        fields = ("id", "head_sha", "head_branch", "event", "status", "conclusion", "run_attempt", "run_started_at",
                  "created_at", "updated_at")
        if (run.get("repository", {}).get("id") != self.body.repository_id
                or run.get("path", "").split("@", 1)[0] != WORKFLOW_PATH):
            raise Problem(409, "github_run_scope_mismatch", "The run does not match the connected workflow.")
        return {key: run.get(key) for key in fields}

    def detail(self, run):
        attempt = int(run["run_attempt"])
        rows = self.get(f"/actions/runs/{run['id']}/attempts/{attempt}/jobs", params={"per_page": 100})
        fields = ("id", "name", "status", "conclusion", "started_at", "completed_at", "runner_name", "runner_group_name")
        step_fields = ("number", "name", "status", "conclusion", "started_at", "completed_at")
        return {**self.run_view(run), "blob": self.workflow_blob(run["head_sha"]), "jobs": [
            {**{key: job.get(key) for key in fields}, "steps": [
                {key: step.get(key) for key in step_fields} for step in (job.get("steps") or [])[:100]]}
            for job in rows["jobs"][:100]
        ]}

    def download(self, suffix):
        with self.provider.transport.stream("GET", "https://api.github.com" + self.base + suffix,
                                            headers=self.provider.headers) as reply:
            redirect = urlsplit(reply.headers.get("Location", ""))
            hostname = redirect.hostname or ""
            if (reply.status_code != 302 or redirect.scheme != "https" or redirect.username or redirect.password
                    or redirect.port not in {None, 443} or not hostname.endswith((".blob.core.windows.net",
                    ".actions.githubusercontent.com"))):
                raise Problem(502, "github_download_unavailable", "GitHub did not provide an approved download URL.")
            location = reply.headers["Location"]
        with self.provider.transport.stream("GET", location) as response:
            if response.status_code != 200:
                raise Problem(502, "github_download_unavailable", "GitHub evidence could not be downloaded.")
            content = bytearray()
            for chunk in response.iter_bytes(chunk_size=65536):
                if len(content) + len(chunk) > LIMIT:
                    raise Problem(422, "github_download_too_large", "GitHub evidence exceeded the download limit.")
                content.extend(chunk)
        return {"content": base64.b64encode(content).decode()}

    def variable(self):
        body = self.body
        if not body.variable or not body.name or body.name.startswith("GITHUB_"):
            raise Problem(422, "github_variable_invalid", "Select a supported GitHub variable name and version.")
        repo = self.provider.repository(body.path)
        if repo["external_id"] != str(body.repository_id):
            raise Problem(409, "github_repository_changed", "The GitHub repository identity changed.")
        if body.environment:
            self.get(f"/environments/{body.environment}")
        namespace = f"/environments/{body.environment}" if body.environment else "/actions"
        location = f"{namespace}/{body.variable_kind}s"
        target = f"{location}/{body.name}"
        has_value = self.get(target, missing=True) is not None
        if has_value and not body.replace:
            raise Problem(409, "github_variable_exists", "Approve replacing the existing GitHub value explicitly.")
        envelope = body.variable.model_dump(mode="json")
        if body.variable_kind == "secret":
            key = self.get(location + "/public-key")
            encrypted = call("vault", "/v1/github-variable", {**envelope, "public_key": key["key"]},
                             identity="SOURCE_VAULT_TOKEN")
            self.request("PUT", target, json={"key_id": key["key_id"], **encrypted})
        else:
            value = call("vault", "/v1/github-variable", envelope, identity="SOURCE_VAULT_TOKEN")
            self.request("PATCH" if has_value else "POST", target if has_value else location,
                         json={"name": body.name, "value": value["value"]})
        return {"status": "synchronized"}

    def execute(self):
        body = self.body
        if body.operation in {"inspect", "sync", "dispatch", "discover", "variable"}:
            return getattr(self, body.operation)()
        if not body.run_id:
            raise Problem(422, "github_run_required", "A GitHub run identifier is required.")
        suffix = f"/actions/runs/{body.run_id}"
        run = self.get(suffix)
        self.run_view(run)
        if body.operation == "run":
            return self.detail(run)
        if body.operation in {"artifacts", "artifact"}:
            result = self.get(suffix + "/artifacts", params={"per_page": 100})
            rows = [item for item in result["artifacts"] if not item["expired"] and item["workflow_run"]["id"] == body.run_id]
            if body.operation == "artifacts":
                fields = ("id", "name", "size_in_bytes", "digest", "created_at", "expires_at")
                return {"items": [{key: item.get(key) for key in fields} for item in rows]}
            if any(item["id"] == body.object_id for item in rows):
                return self.download(f"/actions/artifacts/{body.object_id}/zip")
        if body.operation == "job_log":
            detail = self.detail(run)
            if run["status"] != "completed":
                raise Problem(409, "github_logs_delayed", "Job logs are collected after GitHub completes the attempt.")
            if any(job["id"] == body.object_id for job in detail["jobs"]):
                return self.download(f"/actions/jobs/{body.object_id}/logs")
        if body.operation in {"cancel", "retry", "rerun"}:
            if run["head_sha"] != body.commit or self.workflow_blob(run["head_sha"]) != body.blob:
                raise Problem(409, "github_run_binding_mismatch", "The run no longer matches the approved workflow binding.")
            endpoint = {"cancel": "cancel", "retry": "rerun-failed-jobs", "rerun": "rerun"}[body.operation]
            self.request("POST", suffix + "/" + endpoint)
            return {"status": "submitted"}
        raise Problem(404, "github_evidence_not_found", "The requested evidence is unavailable in this run.")
