"""Reading openings for one user."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Literal
from uuid import UUID

from sqlalchemy import Select, and_, case, func, literal, not_, null, or_, select
from sqlalchemy.orm import Session, selectinload

from app import clock
from app import schemas as s
from app.enums import (
    EVENT_TYPES,
    ApplicationStatus,
    Eligibility,
    OpeningStatus,
    OpeningType,
    RoleCategory,
    SourceKind,
    WorkMode,
)
from app.models import Application, Opening, OpeningSource, Profile
from app.openings import eligibility, matching, places
from app.openings.saving import has_lapsed, lapsed, listing_of

CLOSING_SOON_DAYS = 7
# Adzuna's terms ask for this label and link wherever its listings are shown.
ADZUNA_ATTRIBUTION = ("Jobs by Adzuna", "https://www.adzuna.in")


@dataclass(slots=True)
class DigestOpenings:
    new: list[Opening] = field(default_factory=list)  # Eligible or unclear, first seen since
    closing_soon: list[Opening] = field(default_factory=list)  # Deadline within 7 days


@dataclass(slots=True)
class Filters:
    type: list[OpeningType] | None = None
    status: list[OpeningStatus] | None = None
    role_category: list[RoleCategory] | None = None
    work_mode: list[WorkMode] | None = None
    location: str | None = None
    q: str | None = None
    deadline_before: date | None = None


def _status_now(today: date):
    """The saved status can be a day old, so a deadline that passed since is counted here."""
    return case((lapsed(today), literal(OpeningStatus.closed.value)), else_=Opening.status)


def _deadline_now(today: date):
    """Last year's date says nothing about how soon this year's is."""
    return case(
        (and_(Opening.dates_expected, Opening.deadline < today), null()), else_=Opening.deadline
    )


def _filtered(query: Select, filters: Filters, today: date) -> Select:
    status = _status_now(today)
    if filters.status:
        query = query.where(status.in_(filters.status))
    else:
        query = query.where(status != OpeningStatus.closed)
    for column, wanted in (
        (Opening.type, filters.type),
        (Opening.role_category, filters.role_category),
        (Opening.work_mode, filters.work_mode),
    ):
        if wanted:
            query = query.where(column.in_(wanted))
    if place := (filters.location or "").strip():
        if place.casefold() == "india":
            # Most locations name only a city. This also keeps Indiana out.
            ways = [Opening.location.op("~*")(places.INDIA_PATTERN.replace(r"\b", r"\y"))]
        else:
            ways = [
                Opening.location.icontains(term, autoescape=True)
                for term in places.search_terms(place)
            ]
            if place.casefold() == "remote":
                ways.append(Opening.work_mode == WorkMode.remote)
        query = query.where(or_(*ways))
    for word in (filters.q or "").split():
        query = query.where(
            or_(
                Opening.organisation.icontains(word, autoescape=True),
                Opening.role.icontains(word, autoescape=True),
            )
        )
    if filters.deadline_before:
        query = query.where(_deadline_now(today) <= filters.deadline_before)
    return query


def _bare(column):
    """SQL: a link without its scheme, "www." and last slash."""
    return func.rtrim(func.regexp_replace(column, r"^https?://(www\.)?", ""), "/")


def shared_twins(session: Session, user_id: UUID) -> dict[UUID, UUID]:
    """The user's private openings that the shared list has too: private id to shared id."""
    private = session.scalars(select(Opening).where(Opening.owner_user_id == user_id)).all()
    if not private:
        return {}
    current = clock.now()
    # Alerts link to the alert site, never to the employer.
    listings = {p.id: listing_of(p, seen_at=current, is_official=False) for p in private}
    keys = {p.dedupe_key for p in private}
    links = {matching.clean_link(p.official_url) for p in private}
    bare = {_strip(link) for link in links}
    rows = session.scalars(
        select(Opening)
        .where(
            Opening.owner_user_id.is_(None),
            or_(
                Opening.dedupe_key.in_(keys),
                func.split_part(Opening.dedupe_key, "|", 2).in_(
                    {i.identity.organisation for i in listings.values()}
                ),
                func.split_part(Opening.dedupe_key, "|", 5).in_(
                    {i.identity.link for i in listings.values()}
                ),
                _bare(Opening.official_url).in_(bare),
                Opening.id.in_(
                    select(OpeningSource.opening_id).where(_bare(OpeningSource.url).in_(bare))
                ),
            ),
        )
        .order_by(Opening.first_seen_at, Opening.id)
        # The page may show these same rows, so load all it needs.
        .options(selectinload(Opening.sources).joinedload(OpeningSource.source))
    ).all()
    shared = [
        (
            row,
            listing_of(row, seen_at=current, is_official=any(o.is_official for o in row.sources)),
            {matching.link_id(u) for u in (row.official_url, *(o.url for o in row.sources))},
        )
        for row in rows
    ]
    twins = {}
    for mine in private:
        listing = listings[mine.id]
        link = listing.identity.link
        matches = []
        for row, other, its_links in shared:
            # A link to a site's front page says nothing about which opening it is.
            one_page = "/" in link or matching.names_one_job(link)
            if row.dedupe_key == mine.dedupe_key or (one_page and link in its_links):
                matches.append((matching.Match.same, row))
            else:
                matches.append((matching.compare(listing, other, same_source=False), row))
        if twin := matching.best(matches):
            twins[mine.id] = twin.id
    return twins


def _strip(link: str) -> str:
    return link.split("://", 1)[-1].removeprefix("www.").rstrip("/")


def sources_of(row: Opening) -> list[s.OpeningSourceOut]:
    """Employer's or organiser's own page first. Places that dropped it only if all did."""
    listed = [o for o in row.sources if o.gone_at is None] or row.sources
    found: dict[UUID, s.OpeningSourceOut] = {}
    for link in sorted(listed, key=lambda o: (not o.is_official, o.source.name, o.external_id)):
        label, url = link.source.attribution_label, link.source.attribution_url
        if link.source.kind == SourceKind.adzuna:
            label, url = label or ADZUNA_ATTRIBUTION[0], url or ADZUNA_ATTRIBUTION[1]
        found.setdefault(
            link.source_id,
            s.OpeningSourceOut(
                source_id=link.source_id,
                source_name=link.source.name,
                url=link.url,
                is_official=link.is_official,
                attribution_label=label,
                attribution_url=url,
            ),
        )
    return list(found.values())


_COPIED = tuple(
    name
    for name in s.OpeningOut.model_fields
    if name
    not in {
        "status",
        "eligibility",
        "eligibility_reason",
        "is_private",
        "application_id",
        "application_status",
        "sources",
    }
)


def _load(session: Session, ids: Iterable[UUID]) -> list[Opening]:
    """In the order given."""
    ids = list(ids)
    rows = {
        row.id: row
        for row in session.scalars(
            select(Opening)
            .where(Opening.id.in_(ids))
            .options(selectinload(Opening.sources).joinedload(OpeningSource.source))
        )
    }
    return [rows[i] for i in ids if i in rows]


def _render(
    session: Session, user_id: UUID, rows: list[Opening], twins: dict[UUID, UUID]
) -> list[s.OpeningOut]:
    today = clock.today_ist()
    profile = session.get(Profile, user_id)
    shown = {row.id for row in rows}
    # Someone who saved the private copy sees that on the shared opening that replaced it.
    copies = {private: shared for private, shared in twins.items() if shared in shown}
    applications = {}
    for id_, status, opening_id in session.execute(
        select(Application.id, Application.status, Application.opening_id).where(
            Application.user_id == user_id, Application.opening_id.in_(shown | copies.keys())
        )
    ):
        if opening_id in shown:
            applications[opening_id] = (id_, status)
        else:
            applications.setdefault(copies[opening_id], (id_, status))
    out = []
    for row in rows:
        answer, reason = eligibility.check(row, profile)
        application = applications.get(row.id, (None, None))
        out.append(
            s.OpeningOut(
                **{name: getattr(row, name) for name in _COPIED},
                status=OpeningStatus.closed if has_lapsed(row, today) else row.status,
                eligibility=answer,
                eligibility_reason=reason,
                is_private=row.owner_user_id is not None,
                application_id=application[0],
                application_status=application[1],
                sources=sources_of(row),
            )
        )
    return out


def list_for_user(
    session: Session,
    user_id: UUID,
    filters: Filters,
    *,
    show_all: bool,
    sort: Literal["deadline", "newest"],
    limit: int,
    offset: int,
) -> s.OpeningPage:
    today = clock.today_ist()
    twins = shared_twins(session, user_id)
    # Eligibility is worked out in Python, so only what it needs is read for every row.
    query = select(
        Opening.id,
        Opening.eligible_batches,
        Opening.eligible_branches,
        Opening.eligible_semesters,
        Opening.min_cpi,
        literal("").label("eligibility_text"),
    )
    if twins:
        query = query.where(Opening.id.not_in(list(twins)))
    query = _filtered(query, filters, today)
    newest = (Opening.first_seen_at.desc(), Opening.id)
    if sort == "newest":
        query = query.order_by(*newest)
    else:
        query = query.order_by(_deadline_now(today).asc().nulls_last(), *newest)

    profile = session.get(Profile, user_id)
    rows = session.execute(query).all()
    allowed = [
        row.id for row in rows if eligibility.check(row, profile)[0] != Eligibility.ineligible
    ]
    ids = [row.id for row in rows] if show_all else allowed
    page = _load(session, ids[offset : offset + limit])
    return s.OpeningPage(
        items=_render(session, user_id, page, twins),
        total=len(ids),
        hidden_ineligible=len(rows) - len(ids),
    )


def one_for_user(session: Session, user_id: UUID, opening_id: UUID) -> s.OpeningOut | None:
    rows = _load(session, [opening_id])
    if not rows:
        return None
    return _render(session, user_id, rows, shared_twins(session, user_id))[0]


def openings_for_digest(session: Session, user_id: UUID, since: datetime) -> DigestOpenings:
    """Openings matched to the user's batch, branch and interests. Needs their user_session.

    An opening that is new and also closes soon is in both lists. Openings the user already
    applied to are in neither. One they saved is in ``closing_soon`` whatever their interests.
    """
    today = clock.today_ist()
    twins = shared_twins(session, user_id)
    profile = session.get(Profile, user_id)
    interests = set(profile.interests) if profile else set()

    tracked: dict[UUID, str] = {}
    for opening_id, status in session.execute(
        select(Application.opening_id, Application.status).where(
            Application.user_id == user_id, Application.opening_id.is_not(None)
        )
    ):
        shown = twins.get(opening_id, opening_id)
        if tracked.get(shown, ApplicationStatus.saved) == ApplicationStatus.saved:
            tracked[shown] = status

    closes_soon = and_(
        not_(Opening.dates_expected),
        Opening.deadline.between(today, today + timedelta(days=CLOSING_SOON_DAYS)),
    )
    query = (
        select(Opening)
        .where(
            _status_now(today) != OpeningStatus.closed,
            or_(Opening.first_seen_at >= since, closes_soon),
        )
        .order_by(_deadline_now(today).asc().nulls_last(), Opening.first_seen_at.desc(), Opening.id)
        .options(selectinload(Opening.sources).joinedload(OpeningSource.source))
    )
    if twins:
        query = query.where(Opening.id.not_in(list(twins)))

    result = DigestOpenings()
    for row in session.scalars(query):
        status = tracked.get(row.id)
        if status not in (None, ApplicationStatus.saved):
            continue
        matched = (
            _interesting(row, interests)
            and eligibility.check(row, profile)[0] != Eligibility.ineligible
        )
        if matched and row.first_seen_at >= since:
            result.new.append(row)
        if (
            (matched or status == ApplicationStatus.saved)
            and row.deadline is not None
            and not row.dates_expected
            and today <= row.deadline <= today + timedelta(days=CLOSING_SOON_DAYS)
        ):
            result.closing_soon.append(row)
    return result


def _interesting(row: Opening, interests: set[str]) -> bool:
    if not interests or row.type in EVENT_TYPES or row.role_category in interests:
        return True
    # A program such as an open-source summer often names no field, which is not a mismatch.
    program = row.type in (OpeningType.research, OpeningType.fellowship)
    return program and row.role_category == RoleCategory.other
