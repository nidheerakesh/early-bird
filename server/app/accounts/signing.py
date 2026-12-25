"""Sign-up, email confirmation, sign-in and password reset.

Nobody may learn from an answer whether an address has an account. So for a college address
every path sends exactly one email and gives the same answer, and passwords are always checked,
against a dummy if need be. Other addresses can only be someone's personal email. They get no
email when unknown, so theirs is sent after the answer, whatever happens to it.
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import delete, exists, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import clock, security
from app.accounts import codes, mailing, passwords, privacy
from app.config import get_settings
from app.db import system_session, user_session
from app.enums import ClientKind, CodePurpose
from app.models import AuthSession, EmailCode, Profile, User

ABANDONED_AFTER = timedelta(days=7)
VERIFIED_READY = "Your email is confirmed. You can sign in now."
VERIFIED_BUT_UNSET = (
    "Your email is confirmed. Sign-up was started more than once with different passwords, so "
    "none of them was kept. Choose “Forgot password” to set yours."
)


def clean(email: str) -> str:
    return email.strip().lower()


def is_college(email: str) -> bool:
    return email.rpartition("@")[2] == get_settings().allowed_email_domain.lower()


def find_user(db: Session, email: str) -> User | None:
    """By college email, or by personal email. That column only ever holds confirmed ones."""
    return db.scalar(
        select(User)
        .where(or_(User.email == email, User.personal_email == email))
        .order_by((User.email == email).desc())
        .limit(1)
    )


def lock_user(db: Session, user_id: UUID) -> User | None:
    """Everything that changes a password, a code or a resume takes this lock first."""
    return db.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


# --- Sign-up ----------------------------------------------------------------


def sign_up(email: str, password: str, consent: bool, consent_version: str) -> None:
    """Make an account that works once the code sent to ``email`` is entered.

    Anyone can type someone else's address here, so until the code is entered nobody has proved
    the password is theirs. If the same address signs up again with a different password, none
    of them is kept: the owner confirms the address, then sets a password with a code sent to
    it. Keeping the first or the last one would let a stranger pick the password and wait.
    """
    if not is_college(email):
        domain = get_settings().allowed_email_domain
        raise HTTPException(400, f"Use your college email address, ending in @{domain}")
    if not consent:
        raise HTTPException(400, "Accept the privacy policy to sign up")
    if consent_version != privacy.VERSION:
        raise HTTPException(400, "The privacy policy has changed. Read it again, then sign up.")

    _remove_abandoned()
    with system_session() as db:
        known = db.scalar(select(User).where(User.email == email))
    seen_hash = known.password_hash if known else None
    same_password = passwords.matches(password, seen_hash)
    password_hash = passwords.hash_password(password)
    code = codes.make()

    created = None
    if known is None:
        created = _create(email, password_hash, consent_version, code)
    if created is None and _update_unconfirmed(
        email, seen_hash if same_password else None, consent_version, code
    ):
        mailing.send(email, *mailing.already_have_account())
        return
    try:
        mailing.send(email, *mailing.confirm_address(code.code))
    except HTTPException:
        if created:
            # As if it never happened, so trying again starts clean.
            _remove_unconfirmed(created, password_hash)
        raise


def _create(
    email: str, password_hash: str, consent_version: str, code: codes.NewCode
) -> UUID | None:
    """The user, their profile and the code, or None if the address was taken meanwhile."""
    user_id = uuid4()
    with user_session(user_id) as db:
        db.add(
            User(
                id=user_id,
                email=email,
                password_hash=password_hash,
                consent_version=consent_version,
                consent_at=clock.now(),
            )
        )
        try:
            db.flush()
        except IntegrityError:
            return None
        db.add(Profile(user_id=user_id))
        codes.store(db, user_id, CodePurpose.verify_email, email, code)
        db.commit()
    return user_id


def _update_unconfirmed(
    email: str, proven_hash: str | None, consent_version: str, code: codes.NewCode
) -> bool:
    """Send a new code for a sign-up in progress. True if the address is already confirmed."""
    with system_session() as db:
        user = db.scalar(select(User).where(User.email == email).with_for_update())
        if user is None:
            raise HTTPException(503, "Something changed while signing up. Try again.")
        if user.email_verified_at:
            return True
        if proven_hash is None or user.password_hash != proven_hash:
            user.password_hash = passwords.UNSET
        user.consent_version, user.consent_at = consent_version, clock.now()
        codes.store(db, user.id, CodePurpose.verify_email, email, code)
        db.commit()
        return False


def _remove_unconfirmed(user_id: UUID, password_hash: str) -> None:
    with system_session() as db:
        db.execute(
            delete(User).where(
                User.id == user_id,
                User.email_verified_at.is_(None),
                User.password_hash == password_hash,
            )
        )
        db.commit()


def _remove_abandoned() -> None:
    """Forget addresses that were typed in but never confirmed."""
    current = clock.now()
    waiting = exists().where(EmailCode.user_id == User.id, EmailCode.expires_at > current)
    with system_session() as db:
        db.execute(
            delete(User).where(
                User.email_verified_at.is_(None),
                User.created_at < current - ABANDONED_AFTER,
                ~waiting,
            )
        )
        db.commit()


def resend_code(email: str, background: BackgroundTasks) -> None:
    def work(send: Callable[..., None]) -> None:
        code = codes.make()
        with system_session() as db:
            user = find_user(db, email)
            user = user and lock_user(db, user.id)
            waiting = user is not None and user.email_verified_at is None
            if waiting:
                codes.store(db, user.id, CodePurpose.verify_email, user.email, code)
                db.commit()
        if waiting:
            send(email, *mailing.confirm_address(code.code))
        elif user:
            send(email, *mailing.already_confirmed())
        elif is_college(email):
            send(email, *mailing.sign_up_first())

    _run(work, email, background)


def _run(work: Callable, email: str, background: BackgroundTasks) -> None:
    if is_college(email):
        work(mailing.send)
    else:
        background.add_task(work, mailing.send_quietly)


def verify_email(email: str, code: str) -> str:
    """Confirm a college email. Returns what to tell the person."""
    with system_session() as db:
        user_id = db.scalar(select(User.id).where(User.email == email))
        code_id = codes.attempt(db, user_id, CodePurpose.verify_email, code)
        user = lock_user(db, user_id) if code_id else None
        if user is None or codes.use(db, code_id) is None:
            raise HTTPException(400, codes.WRONG)
        user.email_verified_at = user.email_verified_at or clock.now()
        has_password = user.password_hash != passwords.UNSET
        db.commit()
    return VERIFIED_READY if has_password else VERIFIED_BUT_UNSET


# --- Signing in and out -----------------------------------------------------


def sign_in(
    email: str, password: str, client: ClientKind, label: str
) -> tuple[str, datetime, User]:
    with system_session() as db:
        known = find_user(db, email)
    if not passwords.matches(password, known.password_hash if known else None):
        raise HTTPException(401, "The email or password is not right")
    if known.email_verified_at is None:
        raise HTTPException(
            403, "Confirm your email first. Enter the code we sent you, or ask for a new one."
        )
    token, current = security.new_token(), clock.now()
    expires_at = current + timedelta(days=get_settings().session_days)
    with system_session() as db:
        user = lock_user(db, known.id)
        if user is None or user.password_hash != known.password_hash:
            # Changed in the last moment, so the password checked above no longer counts.
            raise HTTPException(401, "The email or password is not right")
        db.execute(
            delete(AuthSession).where(
                AuthSession.user_id == user.id, AuthSession.expires_at <= current
            )
        )
        db.add(
            AuthSession(
                user_id=user.id,
                token_hash=security.digest(token),
                client=client,
                label=label,
                expires_at=expires_at,
            )
        )
        db.commit()
    return token, expires_at, user


def sign_out(user_id: UUID, session_id: UUID) -> None:
    with user_session(user_id) as db:
        db.execute(delete(AuthSession).where(AuthSession.id == session_id))
        db.commit()


# --- Forgotten password -----------------------------------------------------


def forgot_password(email: str, background: BackgroundTasks) -> None:
    def work(send: Callable[..., None]) -> None:
        code = codes.make()
        with system_session() as db:
            user = find_user(db, email)
            user = user and lock_user(db, user.id)
            # An unconfirmed sign-up may be a stranger's, so its owner starts with sign-up,
            # where they accept the privacy policy themselves.
            ready = user is not None and user.email_verified_at is not None
            if ready:
                codes.store(db, user.id, CodePurpose.reset_password, email, code)
                db.commit()
        if ready:
            send(email, *mailing.reset_password(code.code))
        elif is_college(email):
            send(email, *mailing.sign_up_first())

    _run(work, email, background)


def reset_password(email: str, code: str, new_password: str) -> None:
    password_hash = passwords.hash_password(new_password)
    with system_session() as db:
        user = find_user(db, email)
        user_id = user.id if user else None
        code_id = codes.attempt(db, user_id, CodePurpose.reset_password, code, email)
        user = lock_user(db, user_id) if code_id else None
        if user is None or codes.use(db, code_id) is None:
            raise HTTPException(400, codes.WRONG)
        user.password_hash = password_hash
        db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
        db.commit()
