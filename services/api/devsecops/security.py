from datetime import UTC, datetime, timedelta
from functools import lru_cache
from hashlib import sha256
from hmac import compare_digest
from secrets import token_urlsafe
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, Request, Response
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .config import settings
from .db import context, database
from .errors import Problem
from .models import BrowserSession, User

SESSION_COOKIE = "__Host-devsecops-session"
DB = Annotated[Session, Depends(database, scope="function")]
hasher = PasswordHasher()


def digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def csrf_token(token: str) -> str:
    return digest(f"devsecops-csrf:{token}")


@lru_cache
def dummy_hash() -> str:
    return hasher.hash(token_urlsafe())


def verify_password(password: str, encoded: str) -> bool:
    try:
        return hasher.verify(encoded, password)
    except VerificationError:
        return False


@lru_cache
def cache() -> Redis:
    return Redis.from_url(str(settings().redis_url), socket_timeout=2, socket_connect_timeout=2)


def limit_auth(email: str) -> None:
    key = f"auth:identity:{digest(email)}"
    script = """
        local requests = redis.call('INCR', KEYS[1])
        if requests == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
        return requests
    """
    try:
        count = cache().eval(script, 1, key, settings().auth_window_seconds)
    except RedisError as exc:
        raise Problem(503, "authentication_unavailable", "Authentication is temporarily unavailable.") from exc
    if count > settings().auth_attempts:
        raise Problem(429, "rate_limited", "Too many authentication attempts. Try again later.")


def same_origin(request: Request) -> None:
    if request.headers.get("Origin") != settings().public_origin:
        raise Problem(403, "origin_denied", "This request must originate from the platform.")


def principal(request: Request, db: DB) -> User:
    token = request.cookies.get(SESSION_COOKIE, "")
    if len(token) != 43:
        raise Problem(401, "session_required", "Sign in to continue.")
    user = db.scalar(
        select(User).join(BrowserSession, BrowserSession.user_id == User.id)
        .where(BrowserSession.verifier == digest(token), BrowserSession.expires_at > datetime.now(UTC))
    )
    if user is None:
        raise Problem(401, "session_required", "Sign in to continue.")
    context(db, actor=user.id)
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        same_origin(request)
        submitted = request.headers.get("X-CSRF-Token", "")
        if not compare_digest(submitted.encode(), csrf_token(token).encode()):
            raise Problem(403, "csrf_invalid", "Refresh the page and try again.")
    return user


Principal = Annotated[User, Depends(principal)]


def create_session(db: Session, request: Request, response: Response, user: User) -> str:
    old = request.cookies.get(SESSION_COOKIE, "")
    if len(old) == 43:
        db.execute(delete(BrowserSession).where(BrowserSession.verifier == digest(old)))
    token = token_urlsafe(32)
    lifetime = timedelta(hours=settings().session_hours)
    db.add(BrowserSession(verifier=digest(token), user_id=user.id, expires_at=datetime.now(UTC) + lifetime))
    response.set_cookie(
        SESSION_COOKIE, token, max_age=int(lifetime.total_seconds()), secure=True,
        httponly=True, samesite="lax", path="/",
    )
    return csrf_token(token)


def clear_session(db: Session, request: Request, response: Response) -> None:
    db.execute(delete(BrowserSession).where(BrowserSession.verifier == digest(request.cookies[SESSION_COOKIE])))
    response.delete_cookie(SESSION_COOKIE, secure=True, httponly=True, samesite="lax", path="/")
