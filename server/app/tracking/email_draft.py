"""An email for the user to finish and send. It holds only what they saved, no written text."""

import re
from email.headerregistry import Address
from email.message import EmailMessage
from email.policy import SMTP
from pathlib import Path
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from email_validator import EmailNotValidError, validate_email
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Application, Profile, Resume, User
from app.tracking.service import clean_line


def build(session: Session, user_id: UUID, application_id: UUID, to: str) -> bytes:
    row = session.execute(
        select(Application, Resume)
        .outerjoin(Resume, Resume.id == Application.resume_id)
        .where(Application.id == application_id)
    ).one_or_none()
    if row is None:
        raise HTTPException(404, "This application is not in your list.")
    application, resume = row

    recipient = _address(to)
    if recipient is None:
        raise HTTPException(422, "This email address cannot be used in a draft. Check it.")

    contact = session.scalar(select(Profile.contact).where(Profile.user_id == user_id)) or {}
    saved = {key: clean_line(str(contact.get(key) or "")) for key in ("phone", "email")}
    name = clean_line(f"{contact.get('first_name') or ''} {contact.get('last_name') or ''}")
    sender = _address(saved["email"], name) or _address(
        session.scalar(select(User.email).where(User.id == user_id)) or "", name
    )

    # The policy refuses line breaks in headers and writes other scripts in a safe encoding.
    message = EmailMessage(policy=SMTP)
    message["X-Unsent"] = "1"  # Mail apps then open it as a draft
    message["To"] = recipient
    if sender:
        message["From"] = sender
    message["Subject"] = f"Application: {_header_text(application.role)}"
    details = [name, sender.addr_spec if sender else "", saved["phone"]]
    message.set_content("\n\n" + "".join(f"{line}\n" for line in details if line))
    if resume:
        maintype, subtype = _content_type(resume.content_type)
        message.add_attachment(
            _read_resume(resume),
            maintype=maintype,
            subtype=subtype,
            filename=_filename(resume.filename),
        )
    return message.as_bytes()


def _header_text(value: str) -> str:
    return clean_line(re.sub(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", " ", value))


def _address(value: str, name: str = "") -> Address | None:
    """None when it is not an address that every mail server can carry."""
    try:
        checked = validate_email(value, check_deliverability=False, allow_smtputf8=False)
        return Address(_header_text(name), addr_spec=checked.ascii_email)
    except (EmailNotValidError, ValueError):
        return None


def _content_type(value: str) -> tuple[str, str]:
    if re.fullmatch(r"[\w.+-]+/[\w.+-]+", value, re.ASCII) and not value.startswith(
        ("text/", "message/", "multipart/")
    ):
        maintype, subtype = value.split("/")
        return maintype, subtype
    return "application", "octet-stream"


def _filename(value: str) -> str:
    return _header_text(re.sub(r"[/\\]", " ", value)) or "resume"


def _read_resume(resume: Resume) -> bytes:
    settings = get_settings()
    try:
        encrypted = (settings.resume_dir / Path(resume.storage_name).name).read_bytes()
        return Fernet(settings.resume_key.get_secret_value()).decrypt(encrypted)
    except (OSError, ValueError, InvalidToken):
        raise HTTPException(
            409,
            "The resume file could not be opened. Upload it again in your profile, "
            "or remove it from this application.",
        ) from None
