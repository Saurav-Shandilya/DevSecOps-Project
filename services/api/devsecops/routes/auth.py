from fastapi import APIRouter, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..db import context
from ..errors import Problem
from ..models import User, UserPreference
from ..schemas import Login, PreferencesUpdate, ProfileUpdate, Register, UserView
from ..security import (
    DB,
    SESSION_COOKIE,
    Principal,
    clear_session,
    create_session,
    csrf_token,
    dummy_hash,
    hasher,
    limit_auth,
    same_origin,
    verify_password,
)
from ..workspaces import workspaces

router = APIRouter(tags=["Identity"])


def profile(user: User, db: DB, csrf: str) -> UserView:
    theme = db.get(UserPreference, user.id)
    return UserView(
        id=user.id, name=user.name, email=user.email, theme=theme.theme if theme else "light",
        workspaces=workspaces(db, user), csrf_token=csrf,
    )


@router.post("/auth/register", status_code=201)
def register(body: Register, request: Request, response: Response, db: DB) -> UserView:
    same_origin(request)
    email = body.email.casefold()
    limit_auth(email)
    user = User(email=email, name=body.name, password_hash=hasher.hash(body.password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        raise Problem(409, "account_unavailable", "An account could not be created for this email.") from exc
    context(db, actor=user.id)
    db.add(UserPreference(user_id=user.id, theme="light"))
    return profile(user, db, create_session(db, request, response, user))


@router.post("/auth/login")
def login(body: Login, request: Request, response: Response, db: DB) -> UserView:
    same_origin(request)
    email = body.email.casefold()
    limit_auth(email)
    user = db.scalar(select(User).where(User.email == email))
    valid = verify_password(body.password, user.password_hash if user else dummy_hash())
    if not valid or user is None:
        raise Problem(401, "invalid_credentials", "The email or password is incorrect.")
    if hasher.check_needs_rehash(user.password_hash):
        user.password_hash = hasher.hash(body.password)
    context(db, actor=user.id)
    return profile(user, db, create_session(db, request, response, user))


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, db: DB, actor: Principal) -> None:
    clear_session(db, request, response)


@router.get("/me")
def me(request: Request, db: DB, actor: Principal) -> UserView:
    return profile(actor, db, csrf_token(request.cookies[SESSION_COOKIE]))


@router.patch("/me")
def update_profile(body: ProfileUpdate, request: Request, db: DB, actor: Principal) -> UserView:
    actor.name = body.name
    return profile(actor, db, csrf_token(request.cookies[SESSION_COOKIE]))


@router.patch("/me/preferences")
def preferences(body: PreferencesUpdate, request: Request, db: DB, actor: Principal) -> UserView:
    existing = db.get(UserPreference, actor.id)
    if existing:
        existing.theme = body.theme
    else:
        db.add(UserPreference(user_id=actor.id, theme=body.theme))
    db.flush()
    return profile(actor, db, csrf_token(request.cookies[SESSION_COOKIE]))
