"""Six-digit codes sent by email."""

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from app import clock, security
from app.accounts import passwords
from app.config import get_settings
from app.enums import CodePurpose
from app.models import EmailCode

MAX_ATTEMPTS = 5
WRONG = "That code is not right, or it has expired. Ask for a new one if you need it."


@dataclass(frozen=True)
class NewCode:
    code: str
    code_hash: str


def make() -> NewCode:
    """Call this before opening a transaction, because hashing is slow on purpose.

    There are only a million codes, so a fast hash would hide nothing from someone who
    reads the table.
    """
    code = security.new_code()
    return NewCode(code, passwords.hash_password(code))


def cancel(db: Session, user_id: UUID, purpose: CodePurpose) -> None:
    db.execute(delete(EmailCode).where(EmailCode.user_id == user_id, EmailCode.purpose == purpose))


def store(db: Session, user_id: UUID, purpose: CodePurpose, email: str, new: NewCode) -> None:
    """Replace earlier codes for the same purpose. The caller has locked the user's row."""
    cancel(db, user_id, purpose)
    db.add(
        EmailCode(
            user_id=user_id,
            purpose=purpose,
            email=email,
            code_hash=new.code_hash,
            expires_at=clock.now() + timedelta(minutes=get_settings().code_minutes),
        )
    )


def attempt(
    db: Session, user_id: UUID | None, purpose: CodePurpose, code: str, email: str | None = None
) -> UUID | None:
    """Count one try and return the code's id if it was right. ``use`` must follow.

    The try is committed before the code is compared, so tries made at the same moment, or
    followed by an error, still count.
    """
    found = None
    if user_id:
        live = [
            EmailCode.user_id == user_id,
            EmailCode.purpose == purpose,
            EmailCode.used_at.is_(None),
            EmailCode.expires_at > clock.now(),
            EmailCode.attempts < MAX_ATTEMPTS,
        ]
        if email:
            live.append(EmailCode.email == email)
        found = db.execute(
            update(EmailCode)
            .where(*live)
            .values(attempts=EmailCode.attempts + 1)
            .returning(EmailCode.id, EmailCode.code_hash)
        ).one_or_none()
    db.commit()
    right = passwords.matches(code, found.code_hash if found else None)
    return found.id if found and right else None


def use(db: Session, code_id: UUID) -> str | None:
    """Mark a code as used and return the address it was sent to. None if it no longer counts."""
    return db.scalar(
        update(EmailCode)
        .where(EmailCode.id == code_id, EmailCode.used_at.is_(None))
        .values(used_at=clock.now())
        .returning(EmailCode.email)
    )
