"""Reads forwarded job alerts from the shared mailbox."""

import imaplib
import logging
import re
from email import message_from_bytes, policy
from email.message import Message
from enum import Enum, auto
from itertools import batched
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import clock
from app.alerts import mailbox
from app.alerts.address import mailbox_parts, token_in
from app.alerts.confirmation import is_confirmation, read_confirmation
from app.alerts.parser import Parsed, read_openings
from app.alerts.sender import from_address, in_domain, signed_by
from app.config import get_settings
from app.db import system_session, user_session
from app.digest.service import alert_admin
from app.enums import SourceKind
from app.models import AlertForwarding, JobState, Source
from app.openings.saving import save_openings

log = logging.getLogger(__name__)

BATCH = 20
MOST_PER_POLL = 400
MOST_TRIES = 4
FAILED_TRIES = "alert_mailbox_failures"
_DOMAIN = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+")


class Outcome(Enum):
    read = auto()  # An alert or a confirmation, for a known user
    ignored = auto()  # Not for anyone here, or not from a sender that can be trusted


def poll_mailbox() -> int:
    """Turn new alert emails into private openings, then delete the emails.

    Returns how many emails were handled. Does nothing when no mailbox is set.
    """
    if mailbox_parts() is None:
        return 0
    if not get_settings().alert_mailbox_password.get_secret_value():
        log.warning("ALERT_MAILBOX_PASSWORD is not set, so forwarded alerts are not read")
        return 0
    try:
        connection = mailbox.connect()
    except imaplib.IMAP4.abort:
        raise  # A dropped connection. The next poll tries again.
    except imaplib.IMAP4.error:
        alert_admin(
            "The alert mailbox refused the sign-in",
            "Forwarded job alerts are not being read. Check the mailbox's app password.",
        )
        raise
    box = mailbox.Mailbox(connection)
    counts = {"read": 0, "ignored": 0, "given up": 0, "left for later": 0}
    try:
        for folder in box.folders:
            _read_folder(box, folder, counts)
    finally:
        try:
            box.empty_trash()
        finally:
            box.close()
    if any(counts.values()):
        log.info("Alert mailbox: %s", ", ".join(f"{n} {name}" for name, n in counts.items()))
    if counts["given up"]:
        alert_admin(
            "Some forwarded job alerts could not be read",
            f"{counts['given up']} emails were deleted after {MOST_TRIES} failed tries. "
            "The worker's log says what kind of error it was.",
        )
    return counts["read"] + counts["ignored"] + counts["given up"]


def _read_folder(box: mailbox.Mailbox, folder: str, counts: dict[str, int]) -> None:
    version = box.open(folder)
    uids = box.message_ids()[:MOST_PER_POLL]
    tries = _Tries(folder, version, uids)
    for batch in batched(uids, BATCH, strict=False):
        done = []
        for uid in batch:
            try:
                outcome = _handle(box.read(uid))
            except (OSError, imaplib.IMAP4.abort):
                raise  # The connection, not the email
            except Exception as error:
                # The type only: messages can hold what the email said.
                log.error("An alert email could not be read: %s", type(error).__name__)
                if tries.failed(uid) < MOST_TRIES:
                    counts["left for later"] += 1
                    continue
                counts["given up"] += 1
            else:
                counts[outcome.name] += 1
            done.append(uid)
        # Only now, after their openings are saved. If this fails they are read again, and
        # saving the same opening twice changes nothing.
        box.delete(done)
        tries.forget(done)


class _Tries:
    """How often each email failed, kept in the database so a restart does not start over."""

    def __init__(self, folder: str, version: str, uids: list[str]) -> None:
        self._folder = folder
        self._prefix = f"{version}:"
        with system_session() as session:
            row = session.get(JobState, FAILED_TRIES)
            stored = row.value.get(folder, {}) if row else {}
        present = {self._prefix + uid for uid in uids}
        self._counts = {key: n for key, n in stored.items() if key in present}

    def failed(self, uid: str) -> int:
        key = self._prefix + uid
        self._counts[key] = self._counts.get(key, 0) + 1
        self._store()
        return self._counts[key]

    def forget(self, uids: list[str]) -> None:
        gone = [uid for uid in uids if self._counts.pop(self._prefix + uid, None)]
        if gone:
            self._store()

    def _store(self) -> None:
        with system_session() as session:
            row = session.get(JobState, FAILED_TRIES)
            if row is None:
                row = JobState(key=FAILED_TRIES, value={})
                session.add(row)
            row.value = {**row.value, self._folder: dict(self._counts)}
            row.updated_at = clock.now()
            session.commit()


def _handle(raw: bytes | None) -> Outcome:
    if raw is None:
        return Outcome.ignored
    message = message_from_bytes(raw, policy=policy.compat32)
    token = token_in(message)
    user_id = _owner_of(token) if token else None
    if user_id is None:
        return Outcome.ignored
    if is_confirmation(message):
        _keep_confirmation(user_id, token, message)
        return Outcome.read
    sender = _known_sender(message)
    if sender is None:
        return Outcome.ignored
    source_id, domain = sender
    parsed = read_openings(message, domain)
    if not _save(user_id, token, source_id, parsed):
        return Outcome.ignored
    _note_result(source_id, parsed)
    return Outcome.read


def _owner_of(token: str) -> UUID | None:
    with system_session() as session:
        return session.scalar(select(AlertForwarding.user_id).where(AlertForwarding.token == token))


def senders(session: Session) -> list[tuple[Source, list[str]]]:
    """The enabled alert senders with the domains they write from."""
    rows = session.scalars(
        select(Source)
        .where(Source.kind == SourceKind.alert_email, Source.enabled)
        .order_by(Source.name)
    ).all()
    return [(row, _domains(row.config)) for row in rows]


def _domains(config: dict) -> list[str]:
    listed = config.get("sender_domains")
    names = [d.strip().lower().lstrip("@.") for d in listed or [] if isinstance(d, str)]
    return [name for name in names if _DOMAIN.fullmatch(name)]


def _known_sender(message: Message) -> tuple[UUID, str] | None:
    """The source whose domain is both in the From line and behind a signature that passed."""
    address = from_address(message)
    if address is None:
        return None
    with system_session() as session:
        known = [(source.id, domain) for source, names in senders(session) for domain in names]
    # The most exact domain first, should one sender's domain lie inside another's.
    for source_id, domain in sorted(known, key=lambda pair: -len(pair[1])):
        if in_domain(address[1], domain):
            return (source_id, domain) if signed_by(message, domain) else None
    return None


def _forwarding(session: Session, user_id: UUID, token: str) -> AlertForwarding | None:
    """Locked, and only while the address is still the one the email was sent to."""
    return session.scalar(
        select(AlertForwarding)
        .where(AlertForwarding.user_id == user_id, AlertForwarding.token == token)
        .with_for_update()
    )


def _keep_confirmation(user_id: UUID, token: str, message: Message) -> None:
    code, link = read_confirmation(message)
    if code is None and link is None:
        return
    with user_session(user_id) as session:
        row = _forwarding(session, user_id, token)
        if row:
            row.confirmation_code, row.confirmation_url = code, link
            session.commit()


def _save(user_id: UUID, token: str, source_id: UUID, parsed: Parsed) -> bool:
    current = clock.now()
    with user_session(user_id) as session:
        row = _forwarding(session, user_id, token)
        source = session.get(Source, source_id)
        if row is None or source is None:
            return False
        # Forwarding works, so the confirmation has done its job.
        row.confirmation_code = row.confirmation_url = None
        row.last_received_at = current
        if parsed.drafts:
            save_openings(
                session,
                source,
                parsed.drafts,
                seen_at=current,
                complete=False,
                owner_user_id=user_id,
            )
        session.commit()
        return True


def _note_result(source_id: UUID, parsed: Parsed) -> None:
    """Show admins when a site's emails stop making sense. Says nothing about whose they were."""
    with system_session() as session:
        source = session.get(Source, source_id)
        if source is None:
            return
        if parsed.drafts:
            source.last_success_at = clock.now()
        if parsed.unclear or not parsed.drafts:
            source.last_error = "Some openings in an alert email could not be read."
            source.last_error_at = clock.now()
        else:
            source.last_error = source.last_error_at = None
        session.commit()
