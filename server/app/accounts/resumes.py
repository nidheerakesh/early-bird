"""Resume files: checked, encrypted, and kept under names that say nothing."""

import hashlib
import io
import logging
import os
import re
import secrets
import struct
import threading
import unicodedata
import zipfile
from pathlib import Path
from typing import BinaryIO
from urllib.parse import quote
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.accounts.signing import lock_user
from app.config import get_settings
from app.models import Resume

log = logging.getLogger(__name__)

MAX_RESUMES = 10
TYPES = {
    ".pdf": "application/pdf",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
_WRONG_TYPE = "Upload a PDF, DOC or DOCX file"
_OLE_START = bytes.fromhex("d0cf11e0a1b11ae1")
_MAX_ZIP_DIRECTORY = 256 * 1024
_MAX_UNPACKED = 100 * 1024 * 1024


# A file takes several times its size in memory while it is checked, encrypted or decrypted, and
# the server has little. Nothing inside may use the database, or the two could wait on each other.
_two_at_a_time = threading.BoundedSemaphore(2)


class MissingFile(Exception):
    """The stored file is gone, or cannot be decrypted with the current key."""


# --- Checking what was sent -------------------------------------------------


def too_large_message() -> str:
    return f"The file is too large. The limit is {_size_text(get_settings().resume_max_bytes)}."


def _size_text(size: int) -> str:
    return f"{size / 1024 / 1024:.3g} MB" if size >= 1024 * 1024 else f"{size // 1024} KB"


def read_bounded(file: BinaryIO) -> bytes:
    limit = get_settings().resume_max_bytes
    data = file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, too_large_message())
    if not data:
        raise HTTPException(400, "The file is empty")
    return data


def safe_filename(name: str) -> str:
    """The last part of the name, without anything that could mislead a reader or a system."""
    name = re.split(r"[/\\]", unicodedata.normalize("NFC", name))[-1]
    # Category C covers control characters and the ones that reverse text direction.
    name = "".join(c for c in name if unicodedata.category(c)[0] != "C" and c not in '<>:"|?*')
    stem, dot, extension = name.strip().rpartition(".")
    stem = stem.strip(" .")[:100].strip(" .") or "resume"
    return f"{stem}{dot}{extension.strip().lower()}"


def check_type(filename: str, data: bytes) -> str:
    """The content type, from both the extension and the content. The caller's own is ignored."""
    extension = Path(filename).suffix
    fits = {
        ".pdf": lambda: data.startswith(b"%PDF-"),
        ".doc": lambda: data.startswith(_OLE_START) and "WordDocument".encode("utf-16-le") in data,
        ".docx": lambda: _is_docx(data),
    }.get(extension)
    if fits is None:
        raise HTTPException(400, _WRONG_TYPE)
    if not fits():
        raise HTTPException(
            400, f"This file is not a real {extension[1:].upper()} file. {_WRONG_TYPE}."
        )
    return TYPES[extension]


def _is_docx(data: bytes) -> bool:
    """Looks only at the list of files in the zip. Nothing is ever unpacked."""
    end = data.rfind(b"PK\x05\x06")
    # A small file can list a huge number of entries, so the list's size is checked before
    # reading it. Zip64 is only for files far larger than a resume, and hides that size.
    if not data.startswith(b"PK\x03\x04") or end < 0 or len(data) < end + 22:
        return False
    directory_size = struct.unpack_from("<L", data, end + 12)[0]
    if directory_size > _MAX_ZIP_DIRECTORY or b"PK\x06\x07" in data[max(0, end - 20) : end]:
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
    except (zipfile.BadZipFile, ValueError, NotImplementedError, OSError, struct.error):
        return False
    names = {entry.filename for entry in entries}
    return {"[Content_Types].xml", "word/document.xml"} <= names and sum(
        entry.file_size for entry in entries
    ) <= _MAX_UNPACKED


# --- Files ------------------------------------------------------------------


def _cipher() -> Fernet:
    try:
        return Fernet(get_settings().resume_key.get_secret_value())
    except ValueError:
        log.error("RESUME_KEY is missing or not a Fernet key")
        raise HTTPException(
            503, "The server is not set up to keep resumes yet. Tell your admin."
        ) from None


def _path(storage_name: str) -> Path:
    return get_settings().resume_dir / storage_name


def _write_file(data: bytes) -> str:
    encrypted = _cipher().encrypt(data)
    folder = get_settings().resume_dir
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    storage_name = secrets.token_hex(16)
    try:
        descriptor = os.open(folder / storage_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as file:
            file.write(encrypted)
            file.flush()
            os.fsync(file.fileno())
    except OSError as error:
        remove_file(storage_name)
        log.error("A resume could not be written: %s", type(error).__name__)
        raise HTTPException(503, "The server could not save the file. Try again later.") from None
    return storage_name


def read_file(resume: Resume) -> bytes:
    """The decrypted file. Raises MissingFile."""
    try:
        with _two_at_a_time:
            return _cipher().decrypt(_path(resume.storage_name).read_bytes())
    except (OSError, InvalidToken) as error:
        log.error("A stored resume could not be read: %s", type(error).__name__)
        raise MissingFile from None


def remove_file(storage_name: str) -> None:
    try:
        _path(storage_name).unlink(missing_ok=True)
    except OSError as error:
        # The row is already gone, so only whoever runs the server can finish this.
        log.error("Resume file %s could not be deleted: %s", storage_name, type(error).__name__)


def disposition(filename: str) -> str:
    plain = re.sub(r"[^A-Za-z0-9 ._()-]", "_", filename)
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(filename, safe='')}"


# --- Rows -------------------------------------------------------------------


def list_all(db: Session) -> list[Resume]:
    return list(
        db.scalars(
            select(Resume).order_by(Resume.is_default.desc(), Resume.created_at.desc(), Resume.id)
        )
    )


def get(db: Session, resume_id: UUID) -> Resume:
    resume = db.get(Resume, resume_id)
    if resume is None:
        raise HTTPException(404, "This resume no longer exists")
    return resume


def add(db: Session, user_id: UUID, file: BinaryIO, filename: str, label: str) -> Resume:
    filename = safe_filename(filename)
    with _two_at_a_time:
        data = read_bounded(file)
        content_type = check_type(filename, data)
        storage_name = _write_file(data)
        size, sha256 = len(data), hashlib.sha256(data).hexdigest()
        del data
    try:
        # The lock makes uploads take turns, for the limit and for the single default.
        if lock_user(db, user_id) is None:
            raise HTTPException(401, "Your sign-in has ended. Sign in again.")
        count = db.scalar(select(func.count()).select_from(Resume))
        if count >= MAX_RESUMES:
            raise HTTPException(
                409, f"You can keep {MAX_RESUMES} resumes. Delete one to add another."
            )
        resume = Resume(
            user_id=user_id,
            label=label.strip() or Path(filename).stem,
            filename=filename,
            content_type=content_type,
            size=size,
            sha256=sha256,
            storage_name=storage_name,
            is_default=count == 0,
        )
        db.add(resume)
        db.commit()
    except BaseException:
        remove_file(storage_name)
        raise
    db.refresh(resume)
    return resume


def change(
    db: Session, user_id: UUID, resume_id: UUID, label: str | None, is_default: bool | None
) -> Resume:
    lock_user(db, user_id)
    resume = get(db, resume_id)
    if label is not None:
        resume.label = label
    if is_default:
        db.execute(update(Resume).where(Resume.id != resume_id).values(is_default=False))
        resume.is_default = True
    elif is_default is False and resume.is_default:
        raise HTTPException(400, "Choose another resume as the default instead")
    db.commit()
    return resume


def remove(db: Session, user_id: UUID, resume_id: UUID) -> None:
    lock_user(db, user_id)
    resume = get(db, resume_id)
    was_default, storage_name = resume.is_default, resume.storage_name
    db.delete(resume)
    db.flush()
    if was_default:
        newest = db.scalar(select(Resume).order_by(Resume.created_at.desc(), Resume.id).limit(1))
        if newest:
            newest.is_default = True
    db.commit()
    remove_file(storage_name)
