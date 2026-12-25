"""Background work: the daily scan, the digest, "No response" and the alert mailbox.

Run with ``python -m app.worker``. State lives in the database, so a scan missed while the
server was down runs once it is back.
"""

import logging
import signal
import threading
from collections.abc import Callable
from datetime import date, datetime

from sqlalchemy import select

from app import clock
from app.alerts.service import poll_mailbox
from app.config import get_settings
from app.db import system_session, user_session
from app.digest.service import alert_admin, send_daily_digests
from app.enums import ScanTrigger, SourceOutcome
from app.models import JobState, ScanResult, User
from app.openings.saving import close_forgotten
from app.scanner.runner import run_scan
from app.tracking.service import mark_no_response

log = logging.getLogger("app.worker")

DAILY = "last_daily_run"
SCAN_REQUEST = "scan_requested"  # Written by POST /admin/scan-runs
MAILBOX_EVERY_SECONDS = 15 * 60
LATE_AFTER_MINUTES = 30
# A run cut short, by a restart or by running out of memory, is started again. The last start
# leaves the scan out, so the emails still go when the scan itself is what keeps failing.
MOST_STARTS = 3


def get_state(key: str) -> dict | None:
    with system_session() as session:
        row = session.get(JobState, key)
        return row.value if row else None


def set_state(key: str, value: dict | None) -> None:
    with system_session() as session:
        row = session.get(JobState, key)
        if value is None:
            if row:
                session.delete(row)
        elif row:
            row.value, row.updated_at = value, clock.now()
        else:
            session.add(JobState(key=key, value=value))
        session.commit()


def attempt(name: str, job: Callable[[], object]) -> bool:
    try:
        job()
        return True
    except Exception as error:
        # The type only: messages can hold email or form content.
        log.error("%s failed: %s", name, type(error).__name__)
        return False


def daily_due(current: datetime) -> date | None:
    """The day whose run is due and has not been done, if any."""
    settings = get_settings()
    local = current.astimezone(clock.IST)
    due_at = local.replace(
        hour=settings.scan_hour_ist, minute=settings.scan_minute_ist, second=0, microsecond=0
    )
    if local < due_at:
        return None
    state = get_state(DAILY)
    if state and state["date"] == local.date().isoformat():
        if state.get("finished") or state.get("starts", 0) >= MOST_STARTS:
            return None
    return local.date()


def _report_failures(run_id) -> None:
    with system_session() as session:
        failed = session.scalars(
            select(ScanResult).where(
                ScanResult.run_id == run_id,
                ScanResult.outcome.in_([SourceOutcome.failed, SourceOutcome.blocked]),
            )
        ).all()
        lines = [f"- {r.source.name}: {r.outcome}. {r.message}" for r in failed]
    if lines:
        alert_admin(f"{len(lines)} sources could not be read today", "\n".join(lines))


def run_daily(day: date, current: datetime) -> None:
    settings = get_settings()
    local = current.astimezone(clock.IST)
    late = (local.hour * 60 + local.minute) - (
        settings.scan_hour_ist * 60 + settings.scan_minute_ist
    )
    trigger = ScanTrigger.catch_up if late > LATE_AFTER_MINUTES else ScanTrigger.scheduled

    def scan() -> None:
        _report_failures(run_scan(trigger))

    before = get_state(DAILY) or {}
    starts = before.get("starts", 0) + 1 if before.get("date") == day.isoformat() else 1
    # Counted first, so a crash halfway cannot make the scan run in a loop.
    set_state(DAILY, {"date": day.isoformat(), "starts": starts})
    if starts == MOST_STARTS or not attempt("Daily scan", scan):
        attempt(
            "Scan alert",
            lambda: alert_admin("The daily scan did not finish", "Check the worker's log."),
        )
    with system_session() as session:
        user_ids = session.scalars(select(User.id)).all()
    for user_id in user_ids:
        attempt("Daily check of one account", lambda user_id=user_id: _sweep(user_id))
    attempt("Digest", lambda: send_daily_digests(day))
    set_state(DAILY, {"date": day.isoformat(), "starts": starts, "finished": True})


def _sweep(user_id) -> None:
    with user_session(user_id) as session:
        mark_no_response(session, user_id, clock.now())
        close_forgotten(session, user_id, clock.now())
        session.commit()


def tick() -> None:
    """One pass of everything that might be due, except the mailbox."""
    current = clock.now()
    day = daily_due(current)
    if day:
        run_daily(day, current)
    if get_state(SCAN_REQUEST):
        set_state(SCAN_REQUEST, None)
        attempt("Requested scan", lambda: run_scan(ScanTrigger.manual))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # Its lines hold keys in URLs
    stop = threading.Event()
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: stop.set())
    log.info("Worker started")
    since_mailbox = MAILBOX_EVERY_SECONDS
    while not stop.is_set():
        attempt("Scheduled work", tick)
        if since_mailbox >= MAILBOX_EVERY_SECONDS:
            attempt("Alert mailbox", poll_mailbox)
            since_mailbox = 0
        stop.wait(30)
        since_mailbox += 30


if __name__ == "__main__":
    main()
