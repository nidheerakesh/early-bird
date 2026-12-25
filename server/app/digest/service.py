"""The morning email."""

import logging
from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import clock, mailer
from app.config import get_settings
from app.db import system_session, user_session
from app.digest import content
from app.enums import ApplicationStatus
from app.models import Application, DigestLog, JobState, Opening, Profile, User
from app.openings.service import openings_for_digest, shared_twins

log = logging.getLogger(__name__)

DEADLINE_DAYS = 7
FIRST_LOOK_BACK = timedelta(hours=24)
# After a long pause, someone turning the email back on wants recent openings, not months of them.
LONGEST_LOOK_BACK = timedelta(days=7)

ADMIN_ALERTS = "admin_alerts"
ADMIN_ALERTS_PER_SUBJECT = 3


def send_daily_digests(day: date) -> int:
    """Send each opted-in user at most one digest for ``day``. Returns how many were sent."""
    with system_session() as session:
        people = session.execute(
            select(User.id, func.coalesce(User.personal_email, User.email))
            .where(User.digest_enabled, User.email_verified_at.is_not(None))
            .order_by(User.created_at)
        ).all()
    sent = failed = 0
    for user_id, address in people:
        try:
            sent += _send_one(user_id, address, day)
        except Exception as error:
            failed += 1
            # The type only: messages can hold addresses.
            log.error("A digest could not be sent: %s", type(error).__name__)
    log.info("Digests: %d sent, %d failed", sent, failed)
    return sent


def _send_one(user_id: UUID, address: str, day: date) -> bool:
    """Record first, then send.

    The day's row is committed before the email goes out. If the server stops in between, the
    row is there and nothing is sent again, so nobody ever gets two. The price is that a crash
    can cost one email. To keep that from losing openings, the row carries the old ``sent_at``
    until the email is really out: the next digest then starts from where the last one that
    arrived ended. No transaction is open while sending.
    """
    started = clock.now()
    with user_session(user_id) as session:
        since = _since(session, user_id, day, started)
        claimed = session.execute(
            insert(DigestLog)
            .values(user_id=user_id, digest_date=day, sent_at=since)
            .on_conflict_do_nothing()
            .returning(DigestLog.user_id)
        ).first()
        if claimed is None:
            return False
        groups = _gather(session, user_id, since, day)
        if not groups:
            _covered_until(session, user_id, day, started)
        session.commit()
    if not groups:
        return False

    name = get_settings().app_name
    mailer.send_email(
        address,
        f"{name}: {_summary(groups)}",
        content.as_text(name, groups),
        content.as_html(name, groups),
        {"Auto-Submitted": "auto-generated"},
    )
    with user_session(user_id) as session:
        _covered_until(session, user_id, day, started)
        session.commit()
    return True


def _since(session: Session, user_id: UUID, day: date, started: datetime) -> datetime:
    previous = session.scalar(
        select(DigestLog.sent_at)
        .where(DigestLog.user_id == user_id, DigestLog.digest_date < day)
        .order_by(DigestLog.digest_date.desc())
        .limit(1)
    )
    return max(previous or started - FIRST_LOOK_BACK, started - LONGEST_LOOK_BACK)


def _covered_until(session: Session, user_id: UUID, day: date, moment: datetime) -> None:
    session.execute(
        update(DigestLog)
        .where(DigestLog.user_id == user_id, DigestLog.digest_date == day)
        .values(sent_at=moment)
    )


def _gather(session: Session, user_id: UUID, since: datetime, day: date) -> list[content.Group]:
    """The groups that are not empty. Each opening appears once, where it is most urgent."""
    profile = session.get(Profile, user_id)
    deadline = func.coalesce(Application.deadline, Opening.deadline)
    saved = session.execute(
        select(Application, Opening, deadline)
        .outerjoin(Opening, Opening.id == Application.opening_id)
        .where(
            Application.user_id == user_id,
            Application.status == ApplicationStatus.saved,
            deadline.between(day, day + timedelta(days=DEADLINE_DAYS)),
        )
        .order_by(deadline, Application.organisation)
    ).all()
    saved_items = [
        content.Item(
            content.heading_of(application.organisation, application.role),
            content.web_link(application.link or (opening.official_url if opening else "")),
            [
                content.deadline_text(
                    due, bool(opening and opening.dates_expected and opening.deadline == due)
                )
            ]
            + (["Unpaid"] if opening and opening.is_unpaid else []),
        )
        for application, opening, due in saved
    ]
    # A saved alert opening and its copy on the shared list are the same opening to the reader.
    copies = shared_twins(session, user_id)
    listed = {application.opening_id for application, _, _ in saved}
    listed |= {copies[id_] for id_ in listed if id_ in copies}

    found = openings_for_digest(session, user_id, since)
    new_ids = {opening.id for opening in found.new}
    closing = [opening for opening in found.closing_soon if opening.id not in listed]
    listed |= {opening.id for opening in closing}
    new = [opening for opening in found.new if opening.id not in listed]
    groups = [
        content.Group(
            "New for you", [content.opening_item(o, profile) for o in new], content.NEW_SHOWN
        ),
        content.Group(
            "Closing soon",
            [content.opening_item(o, profile, is_new=o.id in new_ids) for o in closing],
            content.CLOSING_SHOWN,
        ),
        content.Group("Your saved deadlines", saved_items, content.SAVED_SHOWN),
    ]
    return [group for group in groups if group.items]


def _summary(groups: list[content.Group]) -> str:
    words = {
        "New for you": "new",
        "Closing soon": "closing soon",
        "Your saved deadlines": "saved with a deadline this week",
    }
    return ", ".join(f"{len(group.items)} {words[group.heading]}" for group in groups)


def alert_admin(subject: str, text: str) -> None:
    """Tell the admin address about a failed or missed scan. Does nothing if none is set."""
    settings = get_settings()
    if not settings.admin_alert_email:
        return
    subject = content.one_line(subject)
    if not _may_alert(subject):
        return
    try:
        mailer.send_email(settings.admin_alert_email, f"{settings.app_name}: {subject}", text)
    except Exception as error:
        # A failed message about a scan must not make the scan itself look failed.
        log.error("The admin could not be told: %s", type(error).__name__)


def _may_alert(subject: str) -> bool:
    """Count this alert, and say no after a few with the same subject on one day."""
    today = clock.today_ist().isoformat()
    with system_session() as session:
        session.execute(
            insert(JobState).values(key=ADMIN_ALERTS, value={}).on_conflict_do_nothing()
        )
        row = session.get(JobState, ADMIN_ALERTS, with_for_update=True)
        counts = dict(row.value.get("counts", {})) if row.value.get("date") == today else {}
        if counts.get(subject, 0) >= ADMIN_ALERTS_PER_SUBJECT:
            return False
        counts[subject] = counts.get(subject, 0) + 1
        row.value, row.updated_at = {"date": today, "counts": counts}, clock.now()
        session.commit()
        return True
