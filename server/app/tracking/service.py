"""Rules for application statuses and their history.

Functions that take a session need the user's own ``user_session``, and the caller commits.

Silence and "No response"
    An application's silence starts at ``last_activity_at``. Everything the user does to it (by
    hand, by CSV or through the extension) moves that time forward, so whatever they set stands
    for at least 30 days before the daily job may change it. That is how manual edits win. The
    job itself is not activity and leaves the time alone.

Deadlines
    ``Application.deadline`` holds only a deadline the user entered. An application tracked from
    an opening leaves it empty and shows the opening's current deadline instead, so a later
    correction reaches the list and the reminders. Clearing the user's own deadline goes back to
    the opening's. An opening's "expected" date is last year's, and an application has no label
    to say so, so it is not shown as a deadline here.
"""

import re
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Select, case, exists, or_, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app import clock
from app import schemas as s
from app.enums import (
    EVENT_STATUSES,
    EVENT_TYPES,
    JOB_STATUSES,
    ApplicationKind,
    ApplicationStatus,
    EventOrigin,
)
from app.models import Application, Opening, OpeningSource, Resume, StatusEvent, User
from app.tracking.links import link_hint, link_key

SILENT_AFTER = timedelta(days=30)
CAN_FALL_SILENT = (ApplicationStatus.applied, ApplicationStatus.assessment)

STATUSES = {ApplicationKind.job: JOB_STATUSES, ApplicationKind.event: EVENT_STATUSES}
LABELS = {status: status.value.replace("_", " ").capitalize() for status in ApplicationStatus}
_KIND_WORDS = {
    ApplicationKind.job: "a job or internship",
    ApplicationKind.event: "a hackathon or competition",
}

# The statuses that mean the form was sent. The first one sets the applied date.
SENT = (ApplicationStatus.applied, ApplicationStatus.registered, ApplicationStatus.submitted)
# How far along a status is, for buttons that may only move an application forward.
# "No response" counts as applied, so applying again takes an application out of it.
_PROGRESS = {
    ApplicationStatus.saved: 0,
    ApplicationStatus.applied: 1,
    ApplicationStatus.no_response: 1,
    ApplicationStatus.registered: 1,
    ApplicationStatus.submitted: 2,
}
_DECIDED = 3


def _progress(status: str) -> int:
    return _PROGRESS.get(ApplicationStatus(status), _DECIDED)


# --- Checks -----------------------------------------------------------------


def clean_line(value: str) -> str:
    """One line of text. Postgres cannot store NUL, and names never need line breaks."""
    return " ".join(value.replace("\x00", "").split())


def clean_text(value: str) -> str:
    return value.replace("\x00", "")


def _name(value: str | None, what: str) -> str:
    cleaned = clean_line(value or "")
    if not cleaned:
        raise HTTPException(422, f"Enter the {what}.")
    return cleaned


def kind_of(opening: Opening) -> ApplicationKind:
    return ApplicationKind.event if opening.type in EVENT_TYPES else ApplicationKind.job


def status_problem(kind: str, status: str) -> str | None:
    """A sentence when the status is not one of the stages of this kind."""
    kind, status = ApplicationKind(kind), ApplicationStatus(status)
    if status in STATUSES[kind]:
        return None
    choices = ", ".join(LABELS[choice] for choice in STATUSES[kind])
    return f'"{LABELS[status]}" is not a stage of {_KIND_WORDS[kind]}. Choose one of: {choices}.'


def _check_status(kind: str, status: str) -> None:
    if problem := status_problem(kind, status):
        raise HTTPException(422, problem)


def _check_resume(session: Session, resume_id: UUID | None) -> None:
    if resume_id is None:
        return
    # Row security hides other people's resumes. The lock keeps this one until the commit.
    found = session.scalar(
        select(Resume.id).where(Resume.id == resume_id).with_for_update(read=True, key_share=True)
    )
    if found is None:
        raise HTTPException(422, "That resume is not in your profile. Choose another one.")


# --- Changing ---------------------------------------------------------------


def lock_user(session: Session, user_id: UUID) -> None:
    """Make the user's imports and submissions wait for each other, so neither adds a copy."""
    session.execute(select(User.id).where(User.id == user_id).with_for_update(key_share=True))


def new_application(
    user_id: UUID,
    origin: EventOrigin,
    at: datetime,
    *,
    status: str,
    applied_on: date | None,
    default_applied_on: bool = True,
    **fields,
) -> Application:
    if default_applied_on and applied_on is None and status in SENT:
        applied_on = clock.today_ist()
    return Application(
        user_id=user_id,
        status=status,
        applied_on=applied_on,
        last_activity_at=at,
        created_at=at,
        updated_at=at,
        events=[
            StatusEvent(user_id=user_id, old_status=None, new_status=status, origin=origin, at=at)
        ],
        **fields,
    )


def _change(
    application: Application, origin: EventOrigin, *, status: str, note: str = "", **fields
) -> None:
    """Apply what differs. A repeated request changes nothing and adds no history."""
    at = clock.now()
    # Only leaving Saved is the first time. Later on, an empty date means the user cleared it or
    # never knew it, and today would be wrong.
    first_sent = status in SENT and application.status == ApplicationStatus.saved
    if first_sent and application.applied_on is None:
        fields.setdefault("applied_on", clock.today_ist())
    changed = False
    for name, value in fields.items():
        if getattr(application, name) != value:
            setattr(application, name, value)
            changed = True
    if status != application.status:
        application.events.append(
            StatusEvent(
                user_id=application.user_id,
                old_status=application.status,
                new_status=status,
                origin=origin,
                note=note,
                at=at,
            )
        )
        application.status = status
        changed = True
    if changed:
        application.last_activity_at = application.updated_at = at


def _forward(application: Application, status: str) -> str:
    """The wanted status, unless the application is already further along."""
    if _progress(status) < _progress(application.status):
        return application.status
    return status


def add(session: Session, user_id: UUID, body: s.AddApplication) -> UUID:
    _check_status(body.kind, body.status)
    _check_resume(session, body.resume_id)
    application = new_application(
        user_id,
        EventOrigin.manual,
        clock.now(),
        kind=body.kind,
        organisation=_name(body.organisation, "organisation"),
        role=_name(body.role, "role"),
        link=clean_text(body.link or ""),
        status=body.status,
        applied_on=body.applied_on,
        resume_id=body.resume_id,
        deadline=body.deadline,
        notes=clean_text(body.notes),
    )
    session.add(application)
    session.flush()
    return application.id


def track(session: Session, user_id: UUID, body: s.TrackOpening) -> UUID:
    _check_resume(session, body.resume_id)
    return _track(
        session,
        user_id,
        body.opening_id,
        EventOrigin.manual,
        status=body.status,
        applied_on=body.applied_on,
        resume_id=body.resume_id,
    ).id


def _tracked(session: Session, user_id: UUID, opening_id: UUID) -> Application | None:
    return session.scalar(
        select(Application)
        .where(Application.user_id == user_id, Application.opening_id == opening_id)
        .with_for_update()
    )


def _track(
    session: Session,
    user_id: UUID,
    opening_id: UUID,
    origin: EventOrigin,
    *,
    status: str,
    applied_on: date | None,
    resume_id: UUID | None,
) -> Application:
    application = _tracked(session, user_id, opening_id)
    if application is None:
        opening = _opening(session, opening_id)
        kind = kind_of(opening)
        _check_status(kind, status)
        application = new_application(
            user_id,
            origin,
            clock.now(),
            opening_id=opening.id,
            kind=kind,
            organisation=opening.organisation,
            role=opening.role,
            link=opening.official_url,
            status=status,
            applied_on=applied_on,
            resume_id=resume_id,
        )
        try:
            with session.begin_nested():
                session.add(application)
            return application
        except DBAPIError:
            # Either another request tracked it a moment ago, or the opening was just removed.
            application = _tracked(session, user_id, opening_id)
            if application is None:
                _opening(session, opening_id)
                raise
    _check_status(application.kind, status)
    given = {"applied_on": applied_on, "resume_id": resume_id}
    _change(
        application,
        origin,
        status=_forward(application, status),
        **{name: value for name, value in given.items() if value is not None},
    )
    session.flush()
    return application


def _opening(session: Session, opening_id: UUID) -> Opening:
    opening = session.scalar(
        select(Opening).where(Opening.id == opening_id).execution_options(populate_existing=True)
    )
    if opening is None:
        raise HTTPException(404, "This opening is no longer in the list.")
    return opening


def update(session: Session, application_id: UUID, body: s.UpdateApplication) -> UUID:
    application = _own(session, application_id, lock=True)
    sent = body.model_fields_set
    fields = {}
    if "organisation" in sent:
        fields["organisation"] = _name(body.organisation, "organisation")
    if "role" in sent:
        fields["role"] = _name(body.role, "role")
    if "link" in sent:
        fields["link"] = clean_text(body.link or "")
    if "notes" in sent:
        fields["notes"] = clean_text(body.notes or "")
    if "applied_on" in sent:
        fields["applied_on"] = body.applied_on
    if "resume_id" in sent:
        _check_resume(session, body.resume_id)
        fields["resume_id"] = body.resume_id
    if "deadline" in sent:
        # A form that sends back the opening's own deadline has not changed it, so the
        # application keeps following the opening.
        followed = application.deadline is None and body.deadline == _opening_deadline(
            session, application
        )
        if not followed:
            fields["deadline"] = body.deadline
    status = application.status
    if "status" in sent:
        if body.status is None:
            raise HTTPException(422, "Choose a status.")
        _check_status(application.kind, body.status)
        status = body.status
    _change(
        application,
        EventOrigin.manual,
        status=status,
        note=clean_text(body.status_note),
        **fields,
    )
    session.flush()
    return application.id


def _opening_deadline(session: Session, application: Application) -> date | None:
    return session.scalar(
        select(Opening.deadline).where(
            Opening.id == application.opening_id, Opening.dates_expected.is_(False)
        )
    )


def delete(session: Session, application_id: UUID) -> None:
    session.delete(_own(session, application_id, lock=True))
    session.flush()


def mark_no_response(session: Session, user_id: UUID, at: datetime) -> int:
    """Move applications silent for 30 days to "No response". Needs the user's user_session.

    Hackathons and competitions are left alone. Returns how many changed. The caller commits.
    """
    silent_since = at - SILENT_AFTER
    # last_activity_at already covers this. It is checked against the history as well, so a status
    # the user set can never be undone early.
    set_by_user = exists().where(
        StatusEvent.application_id == Application.id,
        StatusEvent.origin != EventOrigin.auto,
        StatusEvent.at > silent_since,
    )
    # The lock makes an edit arriving at the same moment either finish first and be seen, or wait.
    silent = session.scalars(
        select(Application)
        .where(
            Application.user_id == user_id,
            Application.kind == ApplicationKind.job,
            Application.status.in_(CAN_FALL_SILENT),
            Application.last_activity_at <= silent_since,
            ~set_by_user,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    for application in silent:
        session.add(
            StatusEvent(
                user_id=user_id,
                application_id=application.id,
                old_status=application.status,
                new_status=ApplicationStatus.no_response,
                origin=EventOrigin.auto,
                at=at,
            )
        )
        application.status = ApplicationStatus.no_response
        application.updated_at = at
    session.flush()
    return len(silent)


# --- Submissions from the extension ------------------------------------------


def record_submission(session: Session, user_id: UUID, body: s.RecordSubmission) -> UUID:
    """Mark the form's application as sent. The user has confirmed they submitted it."""
    lock_user(session, user_id)
    _check_resume(session, body.resume_id)
    organisation, role = _name(body.organisation, "organisation"), _name(body.role, "role")
    url = clean_text(body.url)
    if not link_key(url):
        raise HTTPException(422, "The link to the form is not complete.")

    application = _application_by_link(session, user_id, url, role)
    opening = _opening_by_link(session, url, role)
    if application is not None and opening is not None and application.opening_id != opening.id:
        # Two roles can share a page. Prefer the opening when only it has the submitted role.
        if _same_role(opening, role) and not _same_role(application, role):
            application = None
    if application is not None:
        fields = {} if body.resume_id is None else {"resume_id": body.resume_id}
        if application.applied_on is None:
            fields["applied_on"] = clock.today_ist()
        _change(
            application,
            EventOrigin.extension,
            status=_forward(application, _sent_status(application.kind)),
            **fields,
        )
        session.flush()
        return application.id

    if opening is not None:
        return _track(
            session,
            user_id,
            opening.id,
            EventOrigin.extension,
            status=_sent_status(kind_of(opening)),
            applied_on=None,
            resume_id=body.resume_id,
        ).id

    application = new_application(
        user_id,
        EventOrigin.extension,
        clock.now(),
        kind=ApplicationKind.job,
        organisation=organisation,
        role=role,
        link=url,
        status=ApplicationStatus.applied,
        applied_on=None,
        resume_id=body.resume_id,
    )
    session.add(application)
    session.flush()
    return application.id


def _sent_status(kind: str) -> ApplicationStatus:
    if kind == ApplicationKind.event:
        return ApplicationStatus.registered
    return ApplicationStatus.applied


def _same_role(row: Application | Opening, role: str) -> bool:
    return re.findall(r"\w+", row.role.casefold()) == re.findall(r"\w+", role.casefold())


def _pick[T: (Application, Opening)](found: Iterable[T], role: str) -> T | None:
    """The one meant by the link. Some links are shared by several roles, so then the role
    decides, and when it cannot, nothing is picked rather than changing the wrong record."""
    unique = list({row.id: row for row in found}.values())
    if len(unique) > 1:
        unique = [row for row in unique if _same_role(row, role)]
    return unique[0] if unique else None


def _application_by_link(
    session: Session, user_id: UUID, url: str, role: str
) -> Application | None:
    key, hint = link_key(url), link_hint(url)
    rows = session.execute(
        select(Application, Opening.official_url, OpeningSource.url)
        .outerjoin(Opening, Opening.id == Application.opening_id)
        .outerjoin(OpeningSource, OpeningSource.opening_id == Opening.id)
        .where(
            Application.user_id == user_id,
            or_(
                column.icontains(hint, autoescape=True)
                for column in (Application.link, Opening.official_url, OpeningSource.url)
            ),
        )
        .order_by(Application.updated_at.desc(), Application.id)
    ).all()
    # The application's own link and the official one say more than where it was listed.
    direct = [app for app, official, _ in rows if key in (link_key(app.link), _key(official))]
    listed = [app for app, _, source in rows if _key(source) == key]
    picked = _pick(direct, role) or _pick(listed, role)
    return _own(session, picked.id, lock=True) if picked else None


def _opening_by_link(session: Session, url: str, role: str) -> Opening | None:
    key, hint = link_key(url), link_hint(url)
    rows = session.execute(
        select(Opening, OpeningSource.url)
        .outerjoin(OpeningSource, OpeningSource.opening_id == Opening.id)
        .where(
            or_(
                column.icontains(hint, autoescape=True)
                for column in (Opening.official_url, OpeningSource.url)
            )
        )
        # The shared list before the user's own alerts, then the newest.
        .order_by(Opening.owner_user_id.is_not(None), Opening.first_seen_at.desc(), Opening.id)
    ).all()
    official = [opening for opening, _ in rows if link_key(opening.official_url) == key]
    listed = [opening for opening, source in rows if _key(source) == key]
    return _pick(official, role) or _pick(listed, role)


def _key(url: str | None) -> str:
    return link_key(url or "")


# --- Reading ----------------------------------------------------------------


def _own(session: Session, application_id: UUID, *, lock: bool = False) -> Application:
    query = select(Application).where(Application.id == application_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    application = session.scalar(query)
    if application is None:
        raise HTTPException(404, "This application is not in your list.")
    return application


def _with_details() -> Select:
    # Everything one row shows, in a single query.
    deadline = case(
        (Application.deadline.is_not(None), Application.deadline),
        (Opening.dates_expected.is_(False), Opening.deadline),
    )
    return (
        select(Application, Resume.label, deadline)
        .outerjoin(Resume, Resume.id == Application.resume_id)
        .outerjoin(Opening, Opening.id == Application.opening_id)
    )


def _out(application: Application, resume_label: str | None, deadline: date | None) -> dict:
    fields = {name: getattr(application, name) for name in Application.__table__.columns.keys()}
    return fields | {"resume_label": resume_label, "deadline": deadline}


def list_all(session: Session, user_id: UUID) -> list[s.ApplicationOut]:
    rows = session.execute(
        _with_details()
        .where(Application.user_id == user_id)
        .order_by(Application.updated_at.desc(), Application.id)
    )
    return [s.ApplicationOut.model_validate(_out(*row)) for row in rows]


def detail(session: Session, application_id: UUID) -> s.ApplicationDetail:
    row = session.execute(_with_details().where(Application.id == application_id)).one_or_none()
    if row is None:
        raise HTTPException(404, "This application is not in your list.")
    return s.ApplicationDetail.model_validate(_out(*row) | {"events": row[0].events})
