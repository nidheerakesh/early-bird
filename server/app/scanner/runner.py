"""Reads every enabled source, one at a time, and saves what it finds."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app import clock
from app.config import get_settings
from app.db import get_engine, system_session
from app.enums import ScanTrigger, SourceKind, SourceOutcome
from app.models import ScanResult, ScanRun, Source
from app.openings.drafts import SaveResult
from app.openings.saving import SuspiciouslyEmpty, close_forgotten, save_openings
from app.scanner.client import PoliteClient, SourceClient
from app.scanner.errors import NotAllowed, NotDue, ReadFailed
from app.scanner.readers import READERS
from app.scanner.readers.base import Found, Reading
from app.scanner.seeds import STARTING_SOURCES, identity

log = logging.getLogger("app.scanner")

# Postgres advisory lock held for the whole scan. The database frees it if the scan crashes.
SCAN_LOCK = 717_001


def make_client() -> PoliteClient:
    """The scan's way out. Tests replace it with one that answers from samples."""
    return PoliteClient(get_settings().scan_user_agent)


@contextmanager
def _only_scan() -> Iterator[bool]:
    # Autocommit, so the connection does not sit in an open transaction for the whole scan.
    engine = get_engine().execution_options(isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        mine = connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": SCAN_LOCK})
        try:
            yield mine
        finally:
            if mine:
                try:
                    connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": SCAN_LOCK})
                except DBAPIError:
                    # A lost connection has already given up the lock.
                    connection.invalidate()


def is_scanning(session) -> bool:
    """Whether a scan holds the lock now. Only looks, so it can never get in a scan's way."""
    found = session.scalar(
        text(
            "SELECT 1 FROM pg_locks WHERE locktype = 'advisory' AND granted AND classid = 0 "
            "AND objid = :key AND objsubid = 1 "
            "AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"
        ),
        {"key": SCAN_LOCK},
    )
    return found is not None


def run_scan(trigger: ScanTrigger) -> UUID:
    """Run one scan to the end and return its ScanRun id.

    One source failing never stops the others, and a failed source keeps its old openings.
    If a scan is already running, no other is started and the running one's id is returned.
    """
    with _only_scan() as mine:
        if not mine:
            return _running_scan()
        with system_session() as session:
            run = ScanRun(trigger=trigger, run_date=clock.today_ist(), started_at=clock.now())
            session.add(run)
            session.flush()
            run_id = run.id
            source_ids = session.scalars(
                select(Source.id)
                .where(Source.enabled, Source.kind != SourceKind.alert_email)
                .order_by(Source.name)
            ).all()
            session.commit()
        with make_client() as client:
            for source_id in source_ids:
                try:
                    _scan_source(run_id, source_id, client)
                except Exception as error:
                    # Recording the result failed. The next source still gets its turn.
                    log.error("A source's result was lost: %s", type(error).__name__)
        with system_session() as session:
            close_forgotten(session, None, clock.now())
            session.get(ScanRun, run_id).finished_at = clock.now()
            session.commit()
        return run_id


def _running_scan() -> UUID:
    with system_session() as session:
        run_id = session.scalar(
            select(ScanRun.id)
            .where(ScanRun.finished_at.is_(None))
            .order_by(ScanRun.started_at.desc())
            .limit(1)
        )
    if run_id is None:
        raise RuntimeError("Another scan is just starting or ending")
    return run_id


def _scan_source(run_id: UUID, source_id: UUID, client: PoliteClient) -> None:
    with system_session() as session:
        source = session.get(Source, source_id)
        if source is None or not source.enabled:
            return  # Changed by an admin while the scan was running
        sharing = session.scalars(
            select(Source.id).where(Source.kind == source.kind, Source.enabled)
        ).all()
    now = clock.now()
    web = client.for_source(source.min_seconds_between_requests)
    reading = Reading(
        source_id=source.id,
        url=source.url,
        config=source.config,
        client=web,
        settings=get_settings(),
        now=now,
        today=now.astimezone(clock.IST).date(),
        sharing=list(sharing),
    )
    # No transaction is open while the site is being read.
    try:
        found = READERS[SourceKind(source.kind)](reading)
        _save(run_id, source_id, found, web, now)
    except NotDue as reason:
        _record(run_id, source_id, SourceOutcome.skipped, str(reason), web)
    except NotAllowed as reason:
        _record(run_id, source_id, SourceOutcome.blocked, str(reason), web)
    except (ReadFailed, SuspiciouslyEmpty) as reason:
        _record(run_id, source_id, SourceOutcome.failed, str(reason), web)
    except Exception as error:
        # The type only: a message can hold page text, an address or a key.
        log.error("Reading a %s source failed: %s", source.kind, type(error).__name__)
        message = f"Something unexpected went wrong ({type(error).__name__})"
        _record(run_id, source_id, SourceOutcome.failed, message, web)


def _note_robots(source: Source, web: SourceClient) -> None:
    if web.robots_checked_at:
        source.robots_checked_at = web.robots_checked_at
        source.robots_allowed = web.robots_allowed


def _save(
    run_id: UUID, source_id: UUID, found: Found, web: SourceClient, seen_at: datetime
) -> None:
    with system_session() as session:
        source = session.get_one(Source, source_id)
        saved = save_openings(
            session, source, found.drafts, seen_at=seen_at, complete=found.complete
        )
        _note_robots(source, web)
        source.last_success_at = clock.now()
        source.last_error = source.last_error_at = source.paused_reason = None
        session.add(
            ScanResult(
                run_id=run_id,
                source_id=source_id,
                outcome=SourceOutcome.ok,
                message=_summary(found, saved),
                added=saved.added,
                updated=saved.updated,
                closed=saved.closed,
                unchanged=saved.unchanged,
            )
        )
        session.commit()


def _summary(found: Found, saved: SaveResult) -> str:
    parts = [found.note] if found.note else []
    if saved.skipped:
        parts.append(f"{saved.skipped} left out as abroad, senior or in another field")
    return ". ".join(parts)


def _record(
    run_id: UUID, source_id: UUID, outcome: SourceOutcome, message: str, web: SourceClient
) -> None:
    """Note a source that gave nothing. Its openings are not touched."""
    with system_session() as session:
        source = session.get_one(Source, source_id)
        _note_robots(source, web)
        if outcome in (SourceOutcome.failed, SourceOutcome.blocked):
            source.last_error, source.last_error_at = message, clock.now()
        if outcome == SourceOutcome.blocked:
            source.enabled = False
            source.paused_reason = message
        session.add(
            ScanResult(run_id=run_id, source_id=source_id, outcome=outcome, message=message)
        )
        session.commit()


def seed_sources() -> int:
    """Add the starting sources that are missing. Returns how many were added."""
    with system_session() as session:
        names: set[str] = set()
        known: set[tuple[str, str]] = set()
        for source in session.scalars(select(Source)):
            names.add(source.name)
            known |= identity(source.kind, source.config)
        added = 0
        for values in STARTING_SOURCES:
            if values["name"] in names or identity(values["kind"], values["config"]) & known:
                continue
            session.add(Source(**values))
            added += 1
        session.commit()
    return added
