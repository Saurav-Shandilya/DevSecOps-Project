"""HTTPS API transport and secure local session storage."""

import hashlib
import json
import os
import re
import ssl
import stat
import tempfile
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

COOKIE = "__Host-devsecops-session"


class ClientError(Exception):
    def __init__(self, message, code=1):
        super().__init__(message)
        self.code = code


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Sessions:
    def __init__(self, origin):
        self.origin = origin
        folder = Path(os.getenv("XDG_STATE_HOME", Path.home() / ".local/state")) / "devsecops"
        self.file = folder / (hashlib.sha256(origin.encode()).hexdigest() + ".json")
        try:
            import keyring

            backend = keyring.get_keyring()
            candidates = getattr(backend, "backends", (backend,))
            self.backend = next((candidate for candidate in candidates if type(candidate).__module__.startswith(
                ("keyring.backends.SecretService", "keyring.backends.macOS", "keyring.backends.Windows",
                 "keyring.backends.kwallet", "keyring.backends.libsecret")
            )), None)
        except (ImportError, RuntimeError):
            self.backend = None

    def read(self):
        if self.backend:
            try:
                if stored := self.backend.get_password("devsecops", self.origin):
                    return json.loads(stored)
            except Exception as exc:
                if not exc.__class__.__module__.startswith(("keyring.", "secretstorage.", "dbus.")):
                    raise
        try:
            descriptor = os.open(self.file, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        except FileNotFoundError:
            return {}
        with os.fdopen(descriptor) as stored:
            metadata = os.fstat(stored.fileno())
            if not stat.S_ISREG(metadata.st_mode) or (os.name == "posix" and (
                metadata.st_uid != os.getuid() or stat.S_IMODE(metadata.st_mode) & 0o077
            )):
                raise ClientError("The stored session file must be owned by you and accessible only to you.")
            return json.loads(stored.read(4096))

    def save(self, values):
        if self.backend:
            try:
                self.backend.set_password("devsecops", self.origin, json.dumps(values))
                self.file.unlink(missing_ok=True)
                return
            except Exception as exc:
                if not exc.__class__.__module__.startswith(("keyring.", "secretstorage.", "dbus.")):
                    raise
        if os.name != "posix":
            raise ClientError("Install the OS keyring integration to store a session on this operating system.")
        self.file.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(dir=self.file.parent, prefix="session-")
        try:
            with os.fdopen(descriptor, "w") as output:
                json.dump(values, output)
            os.replace(temporary, self.file)
        finally:
            Path(temporary).unlink(missing_ok=True)

    def clear(self):
        if self.backend and self.backend.get_password("devsecops", self.origin):
            self.backend.delete_password("devsecops", self.origin)
        self.file.unlink(missing_ok=True)


class Client:
    def __init__(self, endpoint, ca=None):
        try:
            url = urlsplit(endpoint)
            if url.scheme != "https" or not url.hostname or url.username or url.password or url.query or url.fragment \
                    or url.path not in {"", "/"} or any(character.isspace() for character in endpoint):
                raise ValueError
            _ = url.port
        except ValueError as exc:
            raise ClientError("Use an HTTPS API origin such as https://localhost:8443.", 2) from exc
        self.origin = f"https://{url.netloc.lower()}"
        self.store = Sessions(self.origin)
        self.opener = build_opener(ProxyHandler({}), NoRedirect(),
                                   HTTPSHandler(context=ssl.create_default_context(cafile=ca)))
        self.session = self.store.read()

    def open(self, path, body=None, *, method=None, accept="application/json", authenticated=True, after=None):
        headers = {"Accept": accept, "Origin": self.origin}
        if authenticated:
            token = self.session.get("session", "")
            csrf = self.session.get("csrf", "")
            if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token) or not re.fullmatch(r"[0-9a-f]{64}", csrf):
                raise ClientError("Sign in with devsecops login.", 3)
            headers.update(Cookie=COOKIE + "=" + token, **{"X-CSRF-Token": csrf})
        if body is not None:
            headers["Content-Type"] = "application/json"
        if after is not None:
            headers["Last-Event-ID"] = str(after)
        request = Request(self.origin + "/api/v1" + path, json.dumps(body).encode() if body is not None else None,
                          headers, method=method)
        try:
            return self.opener.open(request, timeout=55)
        except HTTPError as exc:
            with exc:
                try:
                    problem = json.loads(exc.read(65536))
                except (ValueError, UnicodeError):
                    problem = {}
            code = {401: 3, 403: 4, 404: 4, 409: 5}.get(exc.code, 1)
            raise ClientError(f"HTTP {exc.code} {problem.get('code', 'request_failed')}. "
                              f"{problem.get('title', 'The platform could not complete this request.')}", code) from None
        except URLError as exc:
            raise ClientError(f"Cannot reach the API over HTTPS ({type(exc.reason).__name__}).") from None

    def request(self, path, body=None, **kwargs):
        with self.open(path, body, **kwargs) as response:
            return None if response.status == 204 else json.load(response)

    def login(self, email, password):
        with self.open("/auth/login", {"email": email, "password": password}, authenticated=False) as response:
            cookie = SimpleCookie()
            for value in response.headers.get_all("Set-Cookie", []):
                cookie.load(value)
            profile = json.load(response)
        if COOKIE not in cookie or not cookie[COOKIE]["secure"]:
            raise ClientError("The platform did not issue a secure session.")
        self.session = {"session": cookie[COOKIE].value, "csrf": profile.pop("csrf_token")}
        self.store.save(self.session)
        return profile

    def logout(self):
        if self.session:
            try:
                self.request("/auth/logout", {})
            except ClientError as exc:
                if exc.code != 3:
                    raise
        self.store.clear()
