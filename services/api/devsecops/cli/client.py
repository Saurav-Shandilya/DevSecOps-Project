"""Stdlib HTTPS/cookie/CSRF client for the DevSecOps Control Plane API."""

from __future__ import annotations

import http.cookiejar
import json
import os
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class CliError(Exception):
    """Structured API or client error."""

    def __init__(self, status: int, code: str, message: str, detail: Any = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.detail = detail


def default_session_path() -> Path:
    custom = os.environ.get("DEVSECOPS_CLI_SESSION")
    if custom:
        return Path(custom)
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return base / "devsecops-cli" / "session.json"
    return Path.home() / ".devsecops-cli" / "session.json"


def _find_local_cert() -> Path | None:
    candidates = [
        Path.cwd() / "infra" / "nginx" / "certs" / "localhost.crt",
        Path(__file__).resolve().parents[4] / "infra" / "nginx" / "certs" / "localhost.crt",
    ]
    for path in candidates:
        if path.is_file():
            return path
    return None


@dataclass
class SessionState:
    base_url: str = "https://localhost:8443"
    origin: str = "https://localhost:8443"
    insecure: bool = True
    csrf_token: str = ""
    workspace_id: str = ""
    project_id: str = ""
    email: str = ""
    cookies: list[dict[str, Any]] = field(default_factory=list)


class PlatformClient:
    """Stateful API client preserving browser-compatible session cookies and CSRF tokens."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        origin: str | None = None,
        insecure: bool | None = None,
        session_path: Path | None = None,
    ):
        self.session_path = session_path or default_session_path()
        self.state = self._load_state()
        if base_url:
            self.state.base_url = base_url.rstrip("/")
        elif os.environ.get("DEVSECOPS_URL"):
            self.state.base_url = os.environ["DEVSECOPS_URL"].rstrip("/")
        if origin:
            self.state.origin = origin.rstrip("/")
        elif os.environ.get("DEVSECOPS_ORIGIN"):
            self.state.origin = os.environ["DEVSECOPS_ORIGIN"].rstrip("/")
        elif base_url:
            self.state.origin = self.state.base_url
        if insecure is not None:
            self.state.insecure = insecure

        self.jar = http.cookiejar.CookieJar()
        for item in self.state.cookies:
            self.jar.set_cookie(http.cookiejar.Cookie(**item))
        self.ssl_context = self._build_ssl_context()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=self.ssl_context),
            urllib.request.HTTPCookieProcessor(self.jar),
        )

    def _build_ssl_context(self) -> ssl.SSLContext:
        if self.state.insecure:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            return ctx
        cert = _find_local_cert()
        if cert is not None:
            return ssl.create_default_context(cafile=str(cert))
        return ssl.create_default_context()

    def _load_state(self) -> SessionState:
        if not self.session_path.is_file():
            return SessionState()
        try:
            raw = json.loads(self.session_path.read_text(encoding="utf-8"))
            return SessionState(
                base_url=raw.get("base_url") or "https://localhost:8443",
                origin=raw.get("origin") or "https://localhost:8443",
                insecure=bool(raw.get("insecure", True)),
                csrf_token=raw.get("csrf_token") or "",
                workspace_id=raw.get("workspace_id") or "",
                project_id=raw.get("project_id") or "",
                email=raw.get("email") or "",
                cookies=list(raw.get("cookies") or []),
            )
        except Exception:
            return SessionState()

    def save_state(self) -> None:
        self.session_path.parent.mkdir(parents=True, exist_ok=True)
        serialized_cookies: list[dict[str, Any]] = []
        for c in self.jar:
            serialized_cookies.append({
                "version": c.version,
                "name": c.name,
                "value": c.value,
                "port": c.port,
                "port_specified": c.port_specified,
                "domain": c.domain,
                "domain_specified": c.domain_specified,
                "domain_initial_dot": c.domain_initial_dot,
                "path": c.path,
                "path_specified": c.path_specified,
                "secure": c.secure,
                "expires": c.expires,
                "discard": False,
                "comment": c.comment,
                "comment_url": c.comment_url,
                "rest": {},
                "rfc2109": c.rfc2109,
            })
        payload = {
            "base_url": self.state.base_url,
            "origin": self.state.origin,
            "insecure": self.state.insecure,
            "csrf_token": self.state.csrf_token,
            "workspace_id": self.state.workspace_id,
            "project_id": self.state.project_id,
            "email": self.state.email,
            "cookies": serialized_cookies,
        }
        self.session_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        try:
            os.chmod(self.session_path, 0o600)
        except OSError:
            pass

    def clear_session(self) -> None:
        self.jar.clear()
        self.state.csrf_token = ""
        self.state.email = ""
        self.save_state()

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        body: Any = None,
        raw_text: bool = False,
        timeout: int = 30,
    ) -> Any:
        url = f"{self.state.base_url}/api/v1{path}"
        if params:
            clean = {k: str(v) for k, v in params.items() if v is not None and v != ""}
            if clean:
                url += "?" + urllib.parse.urlencode(clean)
        headers: dict[str, str] = {
            "Accept": "text/plain" if raw_text else "application/json",
            "Origin": self.state.origin,
        }
        data: bytes | None = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode("utf-8")
        if method.upper() not in {"GET", "HEAD", "OPTIONS"} and self.state.csrf_token:
            headers["X-CSRF-Token"] = self.state.csrf_token

        req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                raw = resp.read()
                if resp.status == 204 or not raw:
                    return None
                text = raw.decode("utf-8", errors="replace")
                return text if raw_text else json.loads(text)
        except urllib.error.HTTPError as err:
            raw_err = err.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw_err) if raw_err else {}
            except ValueError:
                parsed = {}
            code = str(parsed.get("code") or parsed.get("type") or f"http_{err.code}")
            msg = str(parsed.get("detail") or parsed.get("title") or parsed.get("message") or raw_err or err.reason)
            raise CliError(err.code, code, msg, parsed) from None
        except urllib.error.URLError as err:
            raise CliError(0, "connection_error", f"Cannot reach {self.state.base_url}: {err.reason}") from None

    def get(self, path: str, **params: Any) -> Any:
        return self.request("GET", path, params=params)

    def post(self, path: str, body: Any = None, **params: Any) -> Any:
        return self.request("POST", path, params=params, body=body)

    def put(self, path: str, body: Any = None, **params: Any) -> Any:
        return self.request("PUT", path, params=params, body=body)

    def patch(self, path: str, body: Any = None, **params: Any) -> Any:
        return self.request("PATCH", path, params=params, body=body)

    def delete(self, path: str, **params: Any) -> Any:
        return self.request("DELETE", path, params=params)

    # --- High-level platform helpers ---
    def org_path(self, workspace_id: str | None = None) -> str:
        ws = workspace_id or self.state.workspace_id
        if not ws:
            raise CliError(400, "workspace_required", "No active workspace selected.")
        return f"/organizations/{ws}"

    def project_path(self, project_id: str | None = None, workspace_id: str | None = None) -> str:
        pid = project_id or self.state.project_id
        if not pid:
            raise CliError(400, "project_required", "No active project selected.")
        return f"{self.org_path(workspace_id)}/projects/{pid}"

    def login(self, email: str, password: str) -> dict[str, Any]:
        user = self.post("/auth/login", {"email": email, "password": password})
        self.state.csrf_token = user.get("csrf_token") or ""
        self.state.email = user.get("email") or email
        workspaces = user.get("workspaces") or []
        if workspaces and not any(w["id"] == self.state.workspace_id for w in workspaces):
            self.state.workspace_id = workspaces[0]["id"]
            self.state.project_id = ""
        self.save_state()
        return user

    def register(self, name: str, email: str, password: str) -> dict[str, Any]:
        user = self.post("/auth/register", {"name": name, "email": email, "password": password})
        self.state.csrf_token = user.get("csrf_token") or ""
        self.state.email = user.get("email") or email
        self.save_state()
        return user

    def ensure_user(self) -> dict[str, Any]:
        user = self.get("/me")
        self.state.csrf_token = user.get("csrf_token") or self.state.csrf_token
        self.state.email = user.get("email") or self.state.email
        workspaces = user.get("workspaces") or []
        if workspaces and not any(w["id"] == self.state.workspace_id for w in workspaces):
            self.state.workspace_id = workspaces[0]["id"]
            self.state.project_id = ""
        if self.state.workspace_id and not self.state.project_id:
            try:
                projects = self.get(f"{self.org_path()}/projects")
                if projects:
                    self.state.project_id = projects[0]["id"]
            except CliError:
                pass
        self.save_state()
        return user

