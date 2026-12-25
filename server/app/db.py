"""Database sessions.

Row-level security decides what a session can see. Open one of two kinds:

- ``user_session(user_id)``: sees that user's private rows plus shared rows.
- ``system_session()``: for sign-in, the scan and admin work on shared rows. It can never see
  profiles, resumes, applications or their history, whoever asks.

The setting is applied at the start of every transaction, so it survives ``commit()``.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from uuid import UUID

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session

from app.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(
        get_settings().database_url,
        pool_size=5,
        max_overflow=5,
        pool_pre_ping=True,
        hide_parameters=True,  # Errors would otherwise quote what people typed
    )


class AppSession(Session):
    pass


@event.listens_for(AppSession, "after_begin")
def _apply_scope(session: Session, _transaction, connection) -> None:
    connection.execute(
        text("SELECT set_config('app.user_id', :u, true), set_config('app.system', :s, true)"),
        {"u": session.info.get("user_id", ""), "s": session.info.get("system", "off")},
    )


@contextmanager
def user_session(user_id: UUID) -> Iterator[Session]:
    with AppSession(
        get_engine(), expire_on_commit=False, info={"user_id": str(user_id)}
    ) as session:
        yield session


@contextmanager
def system_session() -> Iterator[Session]:
    with AppSession(get_engine(), expire_on_commit=False, info={"system": "on"}) as session:
        yield session
