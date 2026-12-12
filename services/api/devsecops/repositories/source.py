"""Private, bounded source acquisition and static analysis service."""

import json
from typing import Literal

import httpx
from fastapi import Request
from pydantic import BaseModel, Field

from ..errors import Problem
from .github_actions import Actions, ActionsOperation
from .internal import call, require_service, service_app
from .providers import Provider
from .vault import OpenItem, encode

app = service_app("Repository source service")


class RepositoryOperation(BaseModel):
    operation: Literal["probe", "search", "repository", "branches", "branch", "commits", "detect", "hook", "remove_hook"]
    provider: Literal["github", "gitlab"]
    credential: OpenItem | None = None
    hook_secret: OpenItem | None = None
    hook_id: str = Field(default="", pattern=r"^\d*$", max_length=30)
    path: str = Field(default="", max_length=250)
    branch: str = Field(default="", max_length=250)
    sha: str = Field(default="", max_length=64)
    root: str = Field(default=".", max_length=250)
    query: str = Field(default="", max_length=100)
    page: int = Field(default=1, ge=1, le=35)
    callback_url: str = Field(default="", max_length=350)


@app.get("/health")
def health():
    return {"status": "available"}


@app.post("/v1/repository")
def source(body: RepositoryOperation, request: Request):
    require_service(request)
    credential = None
    if body.credential:
        result = call("vault", "/v1/source-credential", body.credential.model_dump(mode="json"),
                      identity="SOURCE_VAULT_TOKEN")
        credential = json.loads(result["value"])
        if credential.get("provider") != body.provider:
            raise Problem(422, "credential_provider_mismatch", "The integration does not match the provider.")
    with httpx.Client(timeout=httpx.Timeout(35, connect=8), follow_redirects=False) as transport:
        provider = Provider(body.provider, transport, credential)
        try:
            provider.authenticate()
            match body.operation:
                case "probe":
                    return provider.probe()
                case "search":
                    return provider.repos(body.query, body.page)
                case "repository":
                    return provider.repository(body.path)
                case "branches":
                    return provider.branches(body.path, body.query, body.page)
                case "branch":
                    return provider.branch(body.path, body.branch)
                case "commits":
                    return provider.commits(body.path, body.sha, body.page)
                case "detect":
                    return provider.snapshot(body.path, body.sha, body.root)
                case "remove_hook":
                    return provider.remove_webhook(body.path, body.hook_id)
                case "hook":
                    if body.hook_secret is None or body.hook_secret.binding.purpose != "webhook":
                        raise Problem(422, "webhook_secret_missing", "A scoped webhook secret is required.")
                    result = call("vault", "/v1/source-webhook-key", body.hook_secret.model_dump(mode="json"),
                                  identity="SOURCE_VAULT_TOKEN")
                    return provider.register_webhook(body.path, body.callback_url, result["value"])
        except (httpx.RequestError, ValueError, KeyError, TypeError) as exc:
            raise Problem(502, "provider_unavailable", "The repository provider is temporarily unavailable.") from exc
        finally:
            provider.close()


@app.post("/v1/archive")
def checkout(body: RepositoryOperation, request: Request):
    require_service(request, "EXECUTION_SOURCE_TOKEN")
    credential = None
    if body.credential:
        credential = json.loads(call("vault", "/v1/source-credential", body.credential.model_dump(mode="json"),
                                     identity="SOURCE_VAULT_TOKEN")["value"])
        if credential.get("provider") != body.provider:
            raise Problem(422, "credential_provider_mismatch", "The integration does not match the provider.")
    with httpx.Client(timeout=httpx.Timeout(35, connect=8), follow_redirects=False) as transport:
        provider = Provider(body.provider, transport, credential)
        try:
            provider.authenticate()
            return {"archive": encode(provider.archive(body.path, body.sha))}
        except (httpx.RequestError, ValueError, KeyError, TypeError) as exc:
            raise Problem(502, "provider_unavailable", "The pinned repository archive is unavailable.") from exc
        finally:
            provider.close()


@app.post("/v1/github-actions")
def github_actions(body: ActionsOperation, request: Request):
    if body.operation in {"inspect", "sync", "variable", "delete_variable", "environment_info",
                          "source_file", "remediation_pr", "remediation_pr_status"}:
        require_service(request)
    else:
        require_service(request, "EXECUTION_SOURCE_TOKEN")
    if body.credential.binding.purpose != "integration":
        raise Problem(422, "credential_provider_mismatch", "A GitHub integration is required.")
    result = call("vault", "/v1/source-credential", body.credential.model_dump(mode="json"),
                  identity="SOURCE_VAULT_TOKEN")
    credential = json.loads(result["value"])
    if credential.get("provider") != "github":
        raise Problem(422, "credential_provider_mismatch", "A GitHub integration is required.")
    permissions = {"contents": "read"}
    if body.operation == "sync":
        permissions.update(contents="write", workflows="write", pull_requests="write")
    elif body.operation == "remediation_pr":
        permissions.update(contents="write", pull_requests="write")
    elif body.operation == "remediation_pr_status":
        permissions.update(pull_requests="read")
    elif body.operation in {"variable", "delete_variable"}:
        if body.environment:
            permissions["environments"] = "write"
        else:
            permissions["secrets" if body.variable_kind == "secret" else "variables"] = "write"
    elif body.operation == "environment_info":
        permissions["environments"] = "read"
    elif body.operation in {"dispatch", "cancel", "retry", "rerun"}:
        permissions["actions"] = "write"
    elif body.operation not in {"inspect", "source_file"}:
        permissions["actions"] = "read"
    with httpx.Client(timeout=httpx.Timeout(15, connect=5), follow_redirects=False, trust_env=False) as transport:
        provider = Provider("github", transport, credential)
        try:
            provider.authenticate(repository_id=body.repository_id, permissions=permissions)
            return Actions(provider, body).execute()
        except (httpx.RequestError, ValueError, KeyError, TypeError) as exc:
            raise Problem(502, "provider_unavailable", "GitHub Actions could not complete the request.") from exc
        finally:
            provider.close()
