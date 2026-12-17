"""Private provider transport adapters. Activation requires a scoped writer integration."""

import base64
from datetime import datetime
from urllib.parse import quote
from uuid import UUID

import httpx
from pydantic import Field

from ..agents.contracts import Contract, redact
from ..errors import Problem
from ..pipelines.state import now
from .contracts import Digest, Sha


class FileChange(Contract):
    model_config = {"str_strip_whitespace": False}
    path: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*(/[A-Za-z0-9][A-Za-z0-9_.-]*){0,10}$")
    content: str = Field(min_length=1, max_length=8000)
    original_commit: Sha | None = None


class RemoteIntent(Contract):
    organization_id: UUID
    project_id: UUID
    proposal_id: UUID
    approval_id: UUID
    original_run_id: UUID
    repository: str = Field(pattern=r"^[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+){1,8}$")
    target_branch: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_./-]{0,150}$")
    base: Sha
    checksum: Digest
    expires_at: datetime
    issue: str = Field(min_length=1, max_length=250)
    solution: str = Field(min_length=1, max_length=250)
    risk: str = Field(pattern=r"^(low|medium|high)$")
    checks: list[str] = Field(min_length=1, max_length=12)
    evidence_ids: list[UUID] = Field(min_length=1, max_length=12)
    files: list[FileChange] = Field(min_length=1, max_length=5)

    @property
    def branch(self):
        return f"remediation-{self.organization_id.hex}-{self.project_id.hex}-{self.approval_id.hex}"

    @property
    def message(self):
        return f"Apply approved remediation {self.proposal_id}\n\nApproval patch SHA-256 {self.checksum}\n\n[skip ci]"

    @property
    def description(self):
        return ("## Original issue\n" + self.issue + "\n\n## Proposed changes\n" + self.solution +
                "\n\n## Affected files\n" + "\n".join(f"- `{item.path}`" for item in self.files) +
                "\n\n## Validation\n" + "\n".join(f"- {check}" for check in self.checks) +
                f"\n\nRisk: {self.risk}\n\nOriginal execution: {self.original_run_id}"
                f"\n\nProposal: {self.proposal_id}\n\nEvidence: " + ", ".join(map(str, self.evidence_ids)))


class RemoteWriter:
    origin: str

    def __init__(self, transport: httpx.Client, *, qualified_repository: str, intent: RemoteIntent):
        if (str(transport.base_url).rstrip("/") != self.origin or transport.follow_redirects or
                qualified_repository != intent.repository or intent.target_branch == intent.branch or
                any(part in {".", ".."} for part in intent.repository.split("/") + intent.target_branch.split("/"))
                or intent.target_branch.startswith("remediation-") or len({item.path for item in intent.files}) != len(intent.files)
                or redact(intent.description) != intent.description
                or any(redact(item.content) != item.content for item in intent.files)):
            raise Problem(403, "provider_write_scope_denied", "The provider request is outside the enrolled write scope.")
        self.transport, self.intent = transport, intent

    def request(self, method, path, *, missing=False, **options):
        if method != "GET" and (self.intent.expires_at.tzinfo is None or self.intent.expires_at <= now()):
            raise Problem(409, "execution_capability_expired", "The approval expired before the provider operation.")
        try:
            response = self.transport.request(method, path, follow_redirects=False, timeout=10, **options)
            if missing and response.status_code == 404:
                return None
            if response.status_code in {401, 403}:
                raise Problem(403, "provider_write_denied", "The provider credential cannot perform this operation.")
            if response.status_code in {409, 422}:
                raise Problem(409, "provider_write_conflict", "The provider rejected the repository operation.")
            if not response.is_success:
                raise Problem(502, "provider_write_unavailable", "The provider did not complete the operation.")
            return response.json()
        except (httpx.RequestError, ValueError):
            raise Problem(503, "provider_write_uncertain", "Reconcile the branch and review before retrying.") from None

    def verify_base(self, branch, *, field):
        if branch[field] != self.intent.base:
            raise Problem(409, "stale_base", "The provider target branch advanced after approval.")

    def verify_files(self, observed):
        expected = {item.path: item.content.encode() for item in self.intent.files}
        if observed != expected:
            raise Problem(409, "provider_branch_conflict", "The existing branch does not contain the exact approved changes.")


class GitHubWriter(RemoteWriter):
    origin = "https://api.github.com"

    @property
    def root(self):
        return "/repos/" + self.intent.repository

    def review(self, number: int):
        pull = self.request("GET", f"{self.root}/pulls/{number}")
        reviews = self.request("GET", f"{self.root}/pulls/{number}/reviews", params={"per_page": 100})
        return {"number": pull["number"], "url": pull["html_url"], "state": pull["state"],
                "head": pull["head"]["sha"], "review_states": [item["state"] for item in reviews]}

    def execute(self):
        intent = self.intent
        if len(intent.repository.split("/")) != 2:
            raise Problem(403, "provider_write_scope_denied", "The repository must identify an enrolled GitHub project.")
        target = self.request("GET", self.root + "/branches/" + quote(intent.target_branch, safe=""))
        self.verify_base(target["commit"], field="sha")
        branch_api = self.root + "/git/ref/heads/" + intent.branch
        existing = self.request("GET", branch_api, missing=True)
        if existing:
            commit = existing["object"]["sha"]
            branch = self.request("GET", self.root + "/branches/" + intent.branch)
            current = self.request("GET", self.root + "/commits/" + commit)
            if (branch["protected"] or [row["sha"] for row in current["parents"]] != [intent.base]
                    or current["commit"]["message"] != intent.message
                    or {row["filename"] for row in current["files"]} != {item.path for item in intent.files}):
                raise Problem(409, "provider_branch_conflict", "The existing GitHub branch does not match the approved operation.")
            self.verify_files({item.path: base64.b64decode(self.request(
                "GET", self.root + "/contents/" + quote(item.path), params={"ref": commit},
            )["content"]) for item in intent.files})
        else:
            base = self.request("GET", self.root + "/git/commits/" + intent.base)
            tree = self.request("POST", self.root + "/git/trees", json={"base_tree": base["tree"]["sha"],
                "tree": [{"path": item.path, "mode": "100644", "type": "blob", "content": item.content}
                         for item in intent.files]})
            commit = self.request("POST", self.root + "/git/commits", json={
                "tree": tree["sha"], "message": intent.message, "parents": [intent.base],
            })["sha"]
            self.request("POST", self.root + "/git/refs", json={"ref": "refs/heads/" + intent.branch, "sha": commit})
        matches = self.request("GET", self.root + "/pulls", params={
            "state": "all", "head": intent.repository.split("/")[0] + ":" + intent.branch, "base": intent.target_branch,
        })
        if matches:
            request = matches[0]
            if request["head"]["sha"] != commit or request.get("body") != intent.description:
                raise Problem(409, "provider_review_conflict", "The existing GitHub pull request has different inputs.")
        else:
            request = self.request("POST", self.root + "/pulls", json={
                "head": intent.branch, "base": intent.target_branch, "draft": True,
                "title": f"Remediate {intent.issue[:100]}", "body": intent.description,
            })
        return {"branch": intent.branch, "commit": commit, "original_run_id": str(intent.original_run_id),
                "review": self.review(request["number"])}


class GitLabWriter(RemoteWriter):
    origin = "https://gitlab.com/api/v4"

    @property
    def root(self):
        return "/projects/" + quote(self.intent.repository, safe="")

    def review(self, number: int):
        resource = f"{self.root}/merge_requests/{number}"
        request = self.request("GET", resource)
        approvals = self.request("GET", resource + "/approvals")
        pipelines = self.request("GET", resource + "/pipelines", params={"per_page": 20})
        return {"number": request["iid"], "url": request["web_url"], "state": request["state"], "head": request["sha"],
                "approved": approvals.get("approved"), "pipeline_ids": [item["id"] for item in pipelines]}

    def execute(self):
        intent = self.intent
        branches = self.root + "/repository/branches/"
        target = self.request("GET", branches + quote(intent.target_branch, safe=""))
        self.verify_base(target["commit"], field="id")
        current = self.request("GET", branches + intent.branch, missing=True)
        commits = self.root + "/repository/commits"
        if current:
            branch = current["commit"]
            commit = branch["id"]
            changes = self.request("GET", commits + "/" + commit + "/diff", params={"per_page": 100})
            if (current["protected"] or branch["parent_ids"] != [intent.base]
                    or branch["message"].rstrip() != intent.message or
                    {row["new_path"] for row in changes} != {item.path for item in intent.files}):
                raise Problem(409, "provider_branch_conflict", "The existing GitLab branch does not match the approved operation.")
            self.verify_files({item.path: base64.b64decode(self.request(
                "GET", self.root + "/repository/files/" + quote(item.path, safe=""), params={"ref": commit},
            )["content"]) for item in intent.files})
        else:
            if any(not item.original_commit for item in intent.files):
                raise Problem(409, "file_provenance_required", "GitLab updates require last-commit evidence for every file.")
            commit = self.request("POST", commits, json={
                "branch": intent.branch, "start_sha": intent.base, "force": False, "commit_message": intent.message,
                "actions": [{"action": "update", "file_path": item.path, "content": item.content,
                             "last_commit_id": item.original_commit} for item in intent.files],
            })["id"]
        requests = self.root + "/merge_requests"
        matches = self.request("GET", requests, params={
            "state": "all", "source_branch": intent.branch, "target_branch": intent.target_branch,
        })
        if matches:
            request = matches[0]
            if request["sha"] != commit or request.get("description") != intent.description:
                raise Problem(409, "provider_review_conflict", "The existing GitLab merge request has different inputs.")
        else:
            request = self.request("POST", requests, json={
                "source_branch": intent.branch, "target_branch": intent.target_branch,
                "title": f"Draft: Remediate {intent.issue[:100]}", "description": intent.description,
            })
        return {"branch": intent.branch, "commit": commit, "original_run_id": str(intent.original_run_id),
                "review": self.review(request["iid"])}
