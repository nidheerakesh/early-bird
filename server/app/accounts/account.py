"""What signed-in people do with their own account, and what admins do with roles."""

from uuid import UUID

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import clock
from app import schemas as s
from app.accounts import codes, mailing, passwords, resumes
from app.accounts.signing import clean, lock_user
from app.config import get_settings
from app.db import system_session
from app.deps import Caller
from app.enums import CodePurpose, Role
from app.models import AuthSession, EmailCode, Resume, User

WRONG_PASSWORD = "The current password is not right"  # noqa: S105
_ROLES_LOCK = 7_301_001


def own_user(db: Session, caller: Caller) -> User:
    user = db.get(User, caller.user_id)
    if user is None:
        raise HTTPException(401, "Your sign-in has ended. Sign in again.")
    return user


def _own_user_locked(db: Session, caller: Caller) -> User:
    user = lock_user(db, caller.user_id)
    if user is None:
        raise HTTPException(401, "Your sign-in has ended. Sign in again.")
    return user


def _checked_password(db: Session, caller: Caller, password: str) -> str:
    """Raise unless the password is right. Returns the hash it matched, for a second look."""
    password_hash = own_user(db, caller).password_hash
    db.commit()
    if not passwords.matches(password, password_hash):
        raise HTTPException(400, WRONG_PASSWORD)
    return password_hash


def change_password(db: Session, caller: Caller, current: str, new: str) -> None:
    checked = _checked_password(db, caller, current)
    new_hash = passwords.hash_password(new)
    user = _own_user_locked(db, caller)
    if user.password_hash != checked:
        raise HTTPException(400, WRONG_PASSWORD)
    user.password_hash = new_hash
    codes.cancel(db, user.id, CodePurpose.reset_password)
    db.execute(
        delete(AuthSession).where(
            AuthSession.user_id == user.id, AuthSession.id != caller.session_id
        )
    )
    db.commit()


# --- Personal email ---------------------------------------------------------


def _in_use(email: str, by_other_than: UUID) -> bool:
    with system_session() as db:
        found = db.scalar(
            select(User.id).where(
                or_(User.email == email, User.personal_email == email), User.id != by_other_than
            )
        )
    return found is not None


def add_personal_email(db: Session, caller: Caller, email: str) -> None:
    """Send a code to the address. It is saved only once the code is entered."""
    email = clean(email)
    college = get_settings().allowed_email_domain.lower()
    domain = email.rpartition("@")[2]
    if domain == college or domain.endswith("." + college):
        raise HTTPException(
            400, "Use a personal address. The college one stops working when you graduate."
        )
    user = own_user(db, caller)
    if email in ((user.personal_email or "").lower(), user.email.lower()):
        raise HTTPException(400, "This address is already on your account")
    db.commit()

    if _in_use(email, caller.user_id):
        # Told by email only, so nobody can use this to find out who has an account.
        mailing.send(email, *mailing.personal_taken())
        return
    code = codes.make()
    _own_user_locked(db, caller)
    codes.store(db, caller.user_id, CodePurpose.verify_personal_email, email, code)
    db.commit()
    mailing.send(email, *mailing.confirm_personal(code.code))


def _forget_personal_email(db: Session, user: User) -> None:
    """A reset code sent to the old address must not outlive it."""
    if user.personal_email:
        db.execute(
            delete(EmailCode).where(
                EmailCode.user_id == user.id, EmailCode.email == user.personal_email
            )
        )
    user.personal_email = None


def verify_personal_email(
    db: Session, caller: Caller, code: str, background: BackgroundTasks
) -> User:
    taken = HTTPException(409, "This address is already linked to another account")
    code_id = codes.attempt(db, caller.user_id, CodePurpose.verify_personal_email, code)
    if code_id is None:
        raise HTTPException(400, codes.WRONG)
    user = _own_user_locked(db, caller)
    email = codes.use(db, code_id)
    if email is None:
        raise HTTPException(400, codes.WRONG)
    if _in_use(email, user.id):
        raise taken
    _forget_personal_email(db, user)
    user.personal_email = email
    try:
        db.commit()
    except IntegrityError:
        raise taken from None
    background.add_task(mailing.send_quietly, user.email, *mailing.personal_added())
    return user


def remove_personal_email(db: Session, caller: Caller) -> User:
    user = _own_user_locked(db, caller)
    _forget_personal_email(db, user)
    codes.cancel(db, user.id, CodePurpose.verify_personal_email)
    db.commit()
    return user


# --- Signed-in devices ------------------------------------------------------


def list_sessions(db: Session, caller: Caller) -> list[s.SessionOut]:
    rows = db.scalars(
        select(AuthSession)
        .where(AuthSession.user_id == caller.user_id, AuthSession.expires_at > clock.now())
        .order_by(AuthSession.last_used_at.desc(), AuthSession.id)
    )
    return [
        s.SessionOut(
            id=row.id,
            client=row.client,
            label=row.label,
            created_at=row.created_at,
            last_used_at=row.last_used_at,
            is_current=row.id == caller.session_id,
        )
        for row in rows
    ]


def end_session(db: Session, session_id: UUID) -> None:
    ended = db.execute(delete(AuthSession).where(AuthSession.id == session_id)).rowcount
    db.commit()
    if not ended:
        raise HTTPException(404, "This device is already signed out")


# --- Roles and deletion -----------------------------------------------------


def _hold_roles(db: Session) -> None:
    """One change at a time, so two admins leaving together cannot leave none."""
    db.execute(select(func.pg_advisory_xact_lock(_ROLES_LOCK)))


def _another_admin(db: Session, user_id: UUID) -> bool:
    return bool(
        db.scalar(
            select(func.count())
            .select_from(User)
            .where(User.role == Role.admin, User.id != user_id, User.email_verified_at.is_not(None))
        )
    )


def delete_account(db: Session, caller: Caller, password: str) -> None:
    checked = _checked_password(db, caller, password)
    _hold_roles(db)
    user = _own_user_locked(db, caller)
    if user.password_hash != checked:
        raise HTTPException(400, WRONG_PASSWORD)
    if user.role == Role.admin:
        with system_session() as system:
            if not _another_admin(system, user.id):
                raise HTTPException(
                    409,
                    "You are the only admin. Make someone else an admin before you delete "
                    "your account.",
                )
    files = db.scalars(select(Resume.storage_name)).all()
    # The database removes every row that belongs to the user along with this one.
    db.delete(user)
    db.commit()
    for storage_name in files:
        resumes.remove_file(storage_name)


def list_users(db: Session) -> list[User]:
    """Sign-ups that were never confirmed are left out: nobody has shown the address is theirs."""
    return list(
        db.scalars(select(User).where(User.email_verified_at.is_not(None)).order_by(User.email))
    )


def update_role(db: Session, user_id: UUID, role: Role) -> User:
    _hold_roles(db)
    user = lock_user(db, user_id)
    if user is None or user.email_verified_at is None:
        raise HTTPException(404, "This user no longer exists")
    if user.role == Role.admin and role != Role.admin and not _another_admin(db, user_id):
        raise HTTPException(
            409, "This is the only admin. Make someone else an admin before changing this role."
        )
    user.role = role
    db.commit()
    return user
