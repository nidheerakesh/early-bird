"""Who is calling, and which rows they may touch."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import clock, security
from app.config import get_settings
from app.db import system_session, user_session
from app.enums import ClientKind, Role
from app.models import AuthSession, User

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Caller:
    user_id: UUID
    session_id: UUID
    role: Role
    client: ClientKind


def get_caller(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Caller:
    if credentials is None:
        raise HTTPException(401, "Sign in to continue")
    with system_session() as session:
        row = session.execute(
            select(AuthSession, User)
            .join(User, User.id == AuthSession.user_id)
            .where(AuthSession.token_hash == security.digest(credentials.credentials))
        ).one_or_none()
        current = clock.now()
        if row is None or row.AuthSession.expires_at <= current:
            raise HTTPException(401, "Your sign-in has ended. Sign in again.")
        if row.AuthSession.last_used_at < current - timedelta(hours=1):
            row.AuthSession.last_used_at = current
            row.AuthSession.expires_at = current + timedelta(days=get_settings().session_days)
            session.commit()
        return Caller(
            user_id=row.User.id,
            session_id=row.AuthSession.id,
            role=Role(row.User.role),
            client=ClientKind(row.AuthSession.client),
        )


CallerDep = Annotated[Caller, Depends(get_caller)]


def get_user_db(caller: CallerDep) -> Iterator[Session]:
    with user_session(caller.user_id) as session:
        yield session


def get_desktop_caller(caller: CallerDep) -> Caller:
    """For account and admin actions, which the browser extension has no reason to do."""
    if caller.client != ClientKind.desktop:
        raise HTTPException(403, "Use the desktop app for this")
    return caller


def get_admin(caller: Annotated[Caller, Depends(get_desktop_caller)]) -> Caller:
    if caller.role != Role.admin:
        raise HTTPException(403, "Only admins can do this")
    return caller


def get_admin_db(_admin: Annotated[Caller, Depends(get_admin)]) -> Iterator[Session]:
    """Shared rows only. Row security keeps private rows out of this session."""
    with system_session() as session:
        yield session


DesktopCaller = Annotated[Caller, Depends(get_desktop_caller)]
AdminCaller = Annotated[Caller, Depends(get_admin)]
UserDb = Annotated[Session, Depends(get_user_db)]
AdminDb = Annotated[Session, Depends(get_admin_db)]
