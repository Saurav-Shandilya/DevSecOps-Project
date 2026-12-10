from collections.abc import Generator
from functools import lru_cache
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from .config import settings


@lru_cache
def engine() -> Engine:
    return create_engine(str(settings().database_url), pool_pre_ping=True, hide_parameters=True)


def database() -> Generator[Session, None, None]:
    with Session(engine(), expire_on_commit=False) as db, db.begin():
        yield db


def context(db: Session, *, actor: UUID | None = None, organization: UUID | None = None,
            invite: str | None = None) -> None:
    for name, value in (("actor_id", actor), ("organization_id", organization), ("invite_digest", invite)):
        if value is not None:
            db.execute(text("SELECT set_config(:key, :value, true)"), {
                "key": f"devsecops.{name}", "value": str(value),
            })
