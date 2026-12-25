"""Everything a user owns, as one zip file."""

import io
import json
import zipfile
from collections.abc import Iterator
from datetime import date, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app import clock
from app.accounts import resumes
from app.models import (
    AlertForwarding,
    Application,
    AuthSession,
    Base,
    DigestLog,
    EmailCode,
    Opening,
    Profile,
    Resume,
    SourceSuggestion,
    StatusEvent,
    User,
)

# Every table with a column that points at a user, and the name its rows get in data.json.
# A test fails when a new table is missing here.
OWNED: dict[type[Base], str] = {
    User: "account",
    Profile: "profile",
    Resume: "resumes",
    Application: "applications",
    StatusEvent: "history",  # Listed inside its application
    Opening: "private_openings",
    SourceSuggestion: "suggested_sources",
    AlertForwarding: "alert_forwarding",
    AuthSession: "signed_in_devices",
    EmailCode: "email_codes",
    DigestLog: "morning_emails_sent",
}
_ONE_ROW = {User, Profile, AlertForwarding}
# Secrets the server checks against, and the name of a file on the server's disk.
_LEFT_OUT = {"password_hash", "token_hash", "code_hash", "storage_name"}


def _plain(value: Any) -> Any:
    if isinstance(value, datetime | date):
        return value.isoformat()
    return str(value) if isinstance(value, UUID) else value


def _row(item: Base) -> dict[str, Any]:
    return {
        column.key: _plain(getattr(item, column.key))
        for column in inspect(type(item)).columns
        if column.key not in _LEFT_OUT
    }


def _owned_rows(db: Session, model: type[Base], user_id: UUID) -> list[Any]:
    owner = {User: "id", Opening: "owner_user_id"}.get(model, "user_id")
    order = list(inspect(model).primary_key)
    if hasattr(model, "created_at"):
        order.insert(0, model.created_at)
    return list(db.scalars(select(model).where(getattr(model, owner) == user_id).order_by(*order)))


def collect(db: Session, user_id: UUID) -> dict[str, Any]:
    """The rows for data.json. The owner is named in each query too, not only by row security."""
    data: dict[str, Any] = {"exported_at": clock.now().isoformat()}
    for model, name in OWNED.items():
        if model is StatusEvent:
            continue
        rows = _owned_rows(db, model, user_id)
        entries = [_row(row) for row in rows]
        if model is Application:
            for row, entry in zip(rows, entries, strict=True):
                entry[OWNED[StatusEvent]] = [_row(event) for event in row.events]
        elif model is Opening:
            for row, entry in zip(rows, entries, strict=True):
                entry["found_at"] = [_row(source) for source in row.sources]
        data[name] = (entries[0] if entries else None) if model in _ONE_ROW else entries
    return data


class _Pieces(io.RawIOBase):
    """Where the zip is written. Hands over what has been written so far."""

    def __init__(self) -> None:
        self._waiting: list[bytes] = []

    def writable(self) -> bool:
        return True

    def write(self, data) -> int:
        self._waiting.append(bytes(data))
        return len(data)

    def take(self) -> bytes:
        taken, self._waiting = b"".join(self._waiting), []
        return taken


def stream(db: Session, user_id: UUID) -> Iterator[bytes]:
    """Read the rows now, then return the zip piece by piece.

    Ten resumes can add up to 50 MB, so only one is held in memory at a time.
    """
    data = collect(db, user_id)
    files = resumes.list_all(db)
    names = {
        resume.id: f"resumes/{number:02d} {resume.filename}"
        for number, resume in enumerate(files, start=1)
    }
    for entry in data["resumes"]:
        entry["file"] = names.get(UUID(entry["id"]))
    db.commit()
    return _zip(data, [(names[resume.id], resume) for resume in files])


def _zip(data: dict[str, Any], files: list[tuple[str, Resume]]) -> Iterator[bytes]:
    pieces, missing = _Pieces(), []
    with zipfile.ZipFile(pieces, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("data.json", json.dumps(data, indent=2, ensure_ascii=False))
        yield pieces.take()
        for name, resume in files:
            try:
                archive.writestr(name, resumes.read_file(resume))
            except (resumes.MissingFile, HTTPException):
                # The answer has started, so an error could only cut the zip short.
                missing.append(resume.filename)
            yield pieces.take()
        if missing:
            archive.writestr(
                "resumes/missing.txt",
                "These resumes could not be read from the server:\n" + "\n".join(missing) + "\n",
            )
    yield pieces.take()
