"""GitHub and GitLab provider adapters for the isolated source service."""

import base64
import json
import re
import time
from urllib.parse import quote, urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from ..errors import Problem
from .detection import MAX_ARCHIVE_BYTES, analyze

HOSTS = {"github": "https://api.github.com", "gitlab": "https://gitlab.com/api/v4"}
PATH = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+")
SHA = re.compile(r"(?:[a-fA-F0-9]{40}|[a-fA-F0-9]{64})")


def namespace_path(value: str) -> str:
    if len(value) > 250 or not PATH.fullmatch(value) or any(part in {".", ".."} for part in value.split("/")):
        raise Problem(422, "invalid_repository", "Enter the provider namespace and repository name.")
    return value


def _base64url(data: bytes) -> bytes:
    return base64.urlsafe_b64encode(data).rstrip(b"=")


def github_app_jwt(app_id: str, pem: str) -> str:
    try:
        key = serialization.load_pem_private_key(pem.encode(), password=None)
    except (ValueError, TypeError) as exc:
        raise Problem(422, "invalid_app_key", "GitHub App private key could not be parsed.") from exc
    if not isinstance(key, rsa.RSAPrivateKey) or key.key_size < 2048:
        raise Problem(422, "invalid_app_key", "Use the RSA private key generated for the GitHub App.")
    now = int(time.time())
    claims = _base64url(json.dumps({"iss": app_id, "iat": now - 60, "exp": now + 480}).encode())
    header = _base64url(b'{"alg":"RS256","typ":"JWT"}')
    body = header + b"." + claims
    signature = key.sign(body, padding.PKCS1v15(), hashes.SHA256())
    return (body + b"." + _base64url(signature)).decode()


def _provider_error(response: httpx.Response) -> None:
    if response.status_code == 429 or response.status_code == 403 and (
        response.headers.get("x-ratelimit-remaining") == "0" or response.headers.get("retry-after")
    ):
        retry_after = response.headers.get("retry-after")
        reset = response.headers.get("x-ratelimit-reset")
        wait = None
        if retry_after and retry_after.isdigit():
            wait = min(3600, max(5, int(retry_after)))
        elif reset and reset.isdigit():
            wait = min(3600, max(5, int(reset) - int(time.time())))
        issues = [{"field": "rate_limit", "code": "retry_after", "message": str(wait)}] if wait else []
        raise Problem(429, "provider_rate_limited", "The provider rate limit has been reached. Try again later.",
                      issues=issues)
    if response.status_code in {401, 403}:
        raise Problem(403, "provider_access_denied", "The provider refused this credential or operation.")
    if response.status_code == 404:
        raise Problem(404, "provider_not_found", "The repository, branch or integration is unavailable.")
    if response.status_code >= 400:
        raise Problem(502, "provider_error", "The provider could not complete the request.")


def repo_view(provider: str, repo: dict, language: str | None = None) -> dict:
    if provider == "github":
        path = repo["full_name"]
        visibility = repo.get("visibility") or ("private" if repo.get("private") else "public")
        updated = repo.get("pushed_at") or repo.get("updated_at")
        language = repo.get("language") or language
        clone_url = f"https://github.com/{namespace_path(path)}"
    else:
        path = repo["path_with_namespace"]
        namespace_path(path)
        visibility = repo.get("visibility", "private")
        updated = repo.get("last_activity_at")
        clone_url = f"https://gitlab.com/{path}"
    return {
        "provider": provider, "external_id": str(repo["id"]), "full_name": path, "url": clone_url,
        "visibility": visibility, "language": language, "updated_at": updated,
        "default_branch": repo.get("default_branch") or "",
    }


def commit_view(provider: str, commit: dict) -> dict:
    source = commit["commit"] if provider == "github" else commit
    author = (source.get("author") or {}).get("name") if provider == "github" else source.get("author_name")
    date = (source.get("committer") or {}).get("date") if provider == "github" else source.get("committed_date")
    # Commit messages are untrusted and can contain secret material. Titles are excluded.
    return {"sha": commit["sha"] if provider == "github" else commit["id"], "author": author, "date": date}


class Provider:
    def __init__(self, name: str, transport: httpx.Client, credential: dict | None):
        self.name = name
        self.transport = transport
        self.credential = credential
        self.headers = {"Accept": "application/json", "User-Agent": "DevSecOps-Source/0.2"}
        if name == "github":
            self.headers.update({"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2026-03-10"})
        self.token: str | None = None

    def _request(self, method: str, path: str, **kwargs):
        response = self.transport.request(method, HOSTS[self.name] + path, headers=self.headers, **kwargs)
        _provider_error(response)
        return response

    def authenticate(self, *, repository_id: int | None = None, permissions: dict | None = None) -> None:
        if self.credential is None:
            return
        if self.name == "gitlab":
            self.headers["PRIVATE-TOKEN"] = self.credential["token"]
            return
        jwt = github_app_jwt(self.credential["app_id"], self.credential["private_key"])
        self.headers["Authorization"] = f"Bearer {jwt}"
        identity = self.credential.get("installation_id")
        if not identity:
            path = namespace_path(self.credential.get("installation_repository") or "")
            if path.count("/") != 1:
                raise Problem(422, "invalid_repository", "Use owner/repository to detect this installation.")
            identity = str(self._request("GET", f"/repos/{path}/installation").json()["id"])
            if not re.fullmatch(r"[0-9]{1,20}", identity):
                raise Problem(502, "invalid_installation", "GitHub did not return an installation ID.")
            self.credential["installation_id"] = identity
        path = f"/app/installations/{identity}/access_tokens"
        scope = {} if repository_id is None else {"repository_ids": [repository_id], "permissions": permissions}
        self.token = self._request("POST", path, json=scope).json()["token"]
        self.headers["Authorization"] = f"Bearer {self.token}"

    def close(self) -> None:
        if self.token:
            try:
                self._request("DELETE", "/installation/token")
            except (Problem, httpx.RequestError):
                # A minted token expires at the provider even if cleanup is unavailable.
                pass

    def probe(self) -> dict:
        if self.credential is None:
            raise Problem(422, "credential_required", "An integration credential is required.")
        if self.name == "github":
            result = self._request("GET", "/installation/repositories", params={"per_page": 1}).json()
            return {"access_verified": True, "repository_count": result.get("total_count", 0),
                    **({"installation_id": self.credential["installation_id"]}
                       if self.credential.get("installation_repository") else {})}
        self._request("GET", "/user")
        self._request("GET", "/projects", params={"membership": True, "per_page": 1})
        return {"access_verified": True}

    def repos(self, query: str, page: int) -> dict:
        if self.name == "github" and self.credential:
            # Installed repositories are the complete authorization boundary for this connection.
            response = self._request("GET", "/installation/repositories", params={"per_page": 30, "page": page})
            rows = response.json()["repositories"]
            found = [item for item in rows if query.casefold() in item["full_name"].casefold()]
        elif self.name == "github":
            response = self._request("GET", "/search/repositories", params={
                "q": query + " is:public", "per_page": 15, "page": page, "sort": "updated",
            })
            found = response.json()["items"]
        else:
            params = {"search": query, "simple": False, "per_page": 15, "page": page,
                      "order_by": "last_activity_at"}
            if self.credential:
                params["membership"] = True
            else:
                params["visibility"] = "public"
            response = self._request("GET", "/projects", params=params)
            found = response.json()
        return {"items": [repo_view(self.name, item) for item in found],
                "next_page": page + 1 if ('rel="next"' in response.headers.get("Link", "")
                                         or response.headers.get("x-next-page")) and page < 35 else None}

    def base(self, path: str) -> str:
        path = namespace_path(path)
        return f"/repos/{path}" if self.name == "github" else "/projects/" + quote(path, safe="")

    def repository(self, path: str) -> dict:
        base = self.base(path)
        repo = self._request("GET", base).json()
        language = None
        if self.name == "gitlab":
            languages = self._request("GET", base + "/languages").json()
            if languages:
                language = max(languages, key=languages.__getitem__)
        view = repo_view(self.name, repo, language)
        if self.credential is None and view["visibility"] != "public":
            raise Problem(404, "provider_not_found", "The repository is unavailable.")
        return view

    def branches(self, path: str, search: str, page: int) -> dict:
        base = self.base(path)
        endpoint = base + ("/branches" if self.name == "github" else "/repository/branches")
        params = {"per_page": 30, "page": page}
        if search and self.name == "gitlab":
            params["search"] = search
        response = self._request("GET", endpoint, params=params)
        rows = response.json()
        return {"items": [{"name": item["name"], "sha": item["commit"].get("sha") or item["commit"].get("id"),
                           "protected": bool(item.get("protected"))}
                          for item in rows if search.casefold() in item["name"].casefold()],
                "next_page": page + 1 if ('rel="next"' in response.headers.get("link", "")
                                         or response.headers.get("x-next-page")) and page < 35 else None}

    def branch(self, path: str, branch: str) -> dict:
        base = self.base(path)
        endpoint = base + ("/branches/" if self.name == "github" else "/repository/branches/")
        result = self._request("GET", endpoint + quote(branch, safe="")).json()
        sha = result["commit"].get("sha") or result["commit"].get("id")
        if not isinstance(sha, str) or not SHA.fullmatch(sha):
            raise Problem(502, "invalid_commit", "The provider did not return an exact commit identifier.")
        return {"name": result["name"], "sha": sha, "protected": bool(result.get("protected"))}

    def commits(self, path: str, sha: str, page: int) -> dict:
        base = self.base(path)
        suffix = "/commits" if self.name == "github" else "/repository/commits"
        params = {"sha" if self.name == "github" else "ref_name": sha, "per_page": 15, "page": page}
        response = self._request("GET", base + suffix, params=params)
        return {"items": [commit_view(self.name, item) for item in response.json()],
                "next_page": page + 1 if ('rel="next"' in response.headers.get("link", "")
                                         or response.headers.get("x-next-page")) and page < 35 else None}

    def snapshot(self, path: str, sha: str, root: str) -> dict:
        return analyze(self.archive(path, sha), root)

    def archive(self, path: str, sha: str) -> bytes:
        if not SHA.fullmatch(sha):
            raise Problem(422, "invalid_commit", "Analysis requires a pinned commit.")
        base = self.base(path)
        if self.name == "github":
            endpoint, params = base + f"/tarball/{sha}", None
        else:
            endpoint, params = base + "/repository/archive.tar.gz", {"sha": sha}
        with self.transport.stream("GET", HOSTS[self.name] + endpoint, params=params,
                                   headers=self.headers) as response:
            _provider_error(response)
            if not response.is_redirect:
                return self._read_archive(response)
            location = response.headers.get("location", "")
        redirect = urlsplit(location)
        allowed = self.name == "github" and redirect.hostname == "codeload.github.com"
        if not allowed or redirect.scheme != "https" or redirect.port not in {None, 443} or (
            redirect.username or redirect.password
        ):
            raise Problem(502, "invalid_snapshot_redirect", "The provider returned an unapproved archive host.")
        with self.transport.stream("GET", location, headers={"User-Agent": "DevSecOps-Source/0.2"}) as response:
            _provider_error(response)
            return self._read_archive(response)

    @staticmethod
    def _read_archive(response: httpx.Response) -> bytes:
        data = bytearray()
        for chunk in response.iter_raw():
            if len(data) + len(chunk) > MAX_ARCHIVE_BYTES:
                raise Problem(422, "snapshot_too_large", "The repository snapshot exceeds the analysis limit.")
            data.extend(chunk)
        return bytes(data)

    def register_webhook(self, path: str, url: str, secret: str) -> dict:
        base = self.base(path)
        endpoint = base + "/hooks"
        if self.credential is None:
            raise Problem(422, "credential_required", "An authorized integration is required to register webhooks.")
        # Reconcile an earlier registration whose response was lost. The callback URL is unique per receiver.
        github_events = ["push", "pull_request", "workflow_run", "workflow_job"]
        for page in range(1, 5):
            response = self._request("GET", endpoint, params={"per_page": 50, "page": page})
            for hook in response.json():
                configured_url = hook.get("config", {}).get("url") if self.name == "github" else hook.get("url")
                if configured_url == url:
                    if self.name == "github":
                        missing = [event for event in github_events if event not in hook.get("events", [])]
                        if missing:
                            self._request("PATCH", f"{endpoint}/{hook['id']}", json={"add_events": missing})
                    return {"provider_hook_id": str(hook["id"])}
            if ('rel="next"' not in response.headers.get("link", "")
                    and not response.headers.get("x-next-page")):
                break
        if self.name == "github":
            payload = {"name": "web", "active": True, "events": github_events, "config": {
                "url": url, "content_type": "json", "secret": secret, "insecure_ssl": "0",
            }}
        else:
            payload = {"url": url, "signing_token": secret, "enable_ssl_verification": True,
                       "push_events": True, "merge_requests_events": True}
        row = self._request("POST", endpoint, json=payload).json()
        return {"provider_hook_id": str(row["id"])}

    def remove_webhook(self, path: str, hook_id: str) -> dict:
        try:
            self._request("DELETE", self.base(path) + "/hooks/" + hook_id)
        except Problem as error:
            if error.status != 404:
                raise
        return {"removed": True}
