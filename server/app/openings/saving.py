"""Saves openings: matches duplicates, updates changed rows and closes ones that are gone."""

import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import and_, any_, false, func, literal, not_, or_, select
from sqlalchemy.orm import Session, selectinload

from app import clock
from app.enums import (
    EVENT_TYPES,
    OpeningStatus,
    OpeningType,
    RoleCategory,
    SourceKind,
    WorkMode,
)
from app.models import Opening, OpeningSource, Source
from app.openings import classify, matching, places
from app.openings.drafts import OpeningDraft, SaveResult
from app.openings.matching import Identity, Listing

# From this many open openings to none at once is more likely a broken page than the truth.
SUDDENLY_EMPTY = 5
# If it stays empty this long, it is the truth.
BELIEVE_EMPTY_AFTER = timedelta(days=7)
# Searches never return a whole list, so a listing they have not shown for this long is gone.
SEARCH_STILL_LISTS = timedelta(days=7)
# An opening closed this recently may still be the one another source lists.
RECENTLY_CLOSED = timedelta(days=30)
# An opening without a deadline that nobody has shown for this long is taken as closed.
FORGOTTEN_AFTER = timedelta(days=30)

_TITLE_RULES_APPLY = (OpeningType.job, OpeningType.internship)
# These repeat what other sites publish, so a company's or organiser's own feed outranks them.
_SECOND_HAND = (SourceKind.jsearch, SourceKind.adzuna, SourceKind.alert_email)

# Fields that only make sense together, so they always come from the same source.
_GROUPS = (
    ("opening_date", "deadline", "dates_source_url", "dates_expected"),
    ("eligible_batches", "eligible_branches", "eligible_semesters", "min_cpi"),
    ("stipend", "is_unpaid"),
    ("team_size_min", "team_size_max"),
    ("event_start", "event_end"),
    ("organisation",),
    ("role",),
    ("type",),
    ("role_category",),
    ("location",),
    ("work_mode",),
    ("eligibility_text",),
    ("prize",),
    ("official_url",),
)
_NOT_STATED = (None, "", False, RoleCategory.other, WorkMode.unknown)


class SuspiciouslyEmpty(Exception):
    """A source that had many openings suddenly lists none. The message can be shown to admins."""


def lapsed(today: date):
    """SQL: the deadline or the event itself has passed.

    Last year's dates and an admin's own status do not count.
    """
    ends = func.coalesce(Opening.event_end, Opening.event_start)
    return and_(
        func.coalesce(or_(Opening.deadline < today, ends < today), false()),
        not_(Opening.dates_expected),
        not_(literal("status") == any_(Opening.corrected_fields)),
    )


def has_lapsed(row: Opening, today: date) -> bool:
    ends = row.event_end or row.event_start
    return (
        ((row.deadline is not None and row.deadline < today) or (ends is not None and ends < today))
        and not row.dates_expected
        and "status" not in (row.corrected_fields or ())
    )


def close_forgotten(session: Session, owner_user_id: UUID | None, now: datetime) -> int:
    """Close openings without a deadline that no source has shown for 30 days.

    Searches and alert emails never say that a job is gone, so this is the only way theirs
    close. A source that has failed since proves nothing, so it keeps its openings. The session
    is as for ``save_openings``. The caller commits.
    """
    may_still_list = (
        select(OpeningSource.id)
        .join(Source, Source.id == OpeningSource.source_id)
        .where(
            OpeningSource.opening_id == Opening.id,
            OpeningSource.gone_at.is_(None),
            Source.enabled,
            or_(
                Source.last_success_at.is_(None),
                Source.last_success_at <= OpeningSource.last_seen_at,
            ),
        )
    )
    rows = session.scalars(
        select(Opening).where(
            Opening.owner_user_id.is_(None)
            if owner_user_id is None
            else Opening.owner_user_id == owner_user_id,
            Opening.status == OpeningStatus.open,
            Opening.deadline.is_(None),
            Opening.last_seen_at < now - FORGOTTEN_AFTER,
            not_(literal("status") == any_(Opening.corrected_fields)),
            ~may_still_list.exists(),
        )
    ).all()
    for row in rows:
        row.status, row.changed_at = OpeningStatus.closed.value, now
    return len(rows)


@dataclass(slots=True)
class _Incoming:
    external_id: str
    status: OpeningStatus
    fields: dict[str, Any]
    listing: Listing
    source_url: str


def _text(value: str | None, limit: int) -> str:
    # Postgres refuses NUL, and other control characters have no place in a list.
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", value or "").strip()[:limit].strip()


def _line(value: str | None, limit: int = 300) -> str:
    return " ".join(_text(value, limit * 2).split())[:limit].strip()


def _count(value: int | None) -> int | None:
    return value if value is not None and 0 < value < 10_000 else None


def _short_id(value: str) -> str:
    return value if len(value) <= 500 else hashlib.sha256(value.encode()).hexdigest()


def _prepare(draft: OpeningDraft) -> _Incoming | None:
    """Tidy one draft. None when it does not belong in the list."""
    organisation, role = _line(draft.organisation), _line(draft.role)
    links = [u for u in (draft.official_url, draft.source_url) if matching.is_web_link(u or "")]
    # Contest alerts often leave the organiser out.
    if not (role and links and (organisation or draft.type in EVENT_TYPES)):
        return None
    official_url = matching.clean_link(links[0])
    source_url = matching.clean_link(links[-1])
    location = _line(draft.location)
    rules = _text(draft.eligibility_text, 5000)

    kind = OpeningType(draft.type)
    if kind == OpeningType.job and classify.job_type(role) == OpeningType.internship:
        kind = OpeningType.internship
    category = RoleCategory(draft.role_category)
    if category == RoleCategory.other:
        category = classify.role_category(role)
        if category == RoleCategory.other and kind == OpeningType.research:
            category = RoleCategory.research
    mode = WorkMode(draft.work_mode)
    if mode == WorkMode.unknown:
        mode = classify.work_mode(location, role)

    remote = mode == WorkMode.remote
    if not places.open_to_india(location, remote=remote, title=role, rules=rules):
        return None
    if kind in _TITLE_RULES_APPLY and (
        category == RoleCategory.other or not classify.is_early_career(role)
    ):
        return None

    dates_url = draft.dates_source_url or ""
    dated = matching.is_web_link(dates_url)
    opening_date = draft.opening_date if dated else None
    deadline = draft.deadline if dated else None
    expected = draft.dates_expected and dated
    cpi = draft.min_cpi if draft.min_cpi is not None and 0 < draft.min_cpi <= 10 else None

    fields = {
        "type": kind.value,
        "organisation": organisation,
        "role": role,
        "role_category": category.value,
        "location": location,
        "work_mode": mode.value,
        "eligibility_text": rules,
        "eligible_batches": sorted({y for y in draft.eligible_batches if 2000 <= y <= 2100}),
        "eligible_branches": list(
            dict.fromkeys(b for b in (_line(b, 100) for b in draft.eligible_branches) if b)
        ),
        "eligible_semesters": sorted({n for n in draft.eligible_semesters if 1 <= n <= 12}),
        "min_cpi": round(cpi, 2) if cpi is not None else None,
        "opening_date": opening_date,
        "deadline": deadline,
        "dates_expected": expected,
        "dates_source_url": matching.clean_link(dates_url) if dated else None,
        "stipend": _line(draft.stipend),
        "is_unpaid": draft.is_unpaid,
        "official_url": official_url,
        "team_size_min": _count(draft.team_size_min),
        "team_size_max": _count(draft.team_size_max),
        "prize": _line(draft.prize),
        "event_start": draft.event_start,
        "event_end": draft.event_end,
    }
    identity = matching.identify(
        type=kind,
        organisation=organisation,
        role=role,
        official_url=official_url,
        deadline=deadline,
        opening_date=opening_date,
        dates_expected=expected,
        event_start=draft.event_start,
    )
    return _Incoming(
        external_id=_short_id(_line(draft.external_id, 5000) or matching.link_id(official_url)),
        status=OpeningStatus(draft.status),
        fields=fields,
        listing=Listing(
            identity=identity,
            places=places.cities(location, remote=remote),
            is_official=draft.is_official,
        ),
        source_url=source_url,
    )


def listing_of(row: Opening, *, seen_at: datetime, is_official: bool) -> Listing:
    today = seen_at.astimezone(clock.IST).date()
    closed = row.status == OpeningStatus.closed or has_lapsed(row, today)
    return Listing(
        identity=matching.identity_of(row),
        places=places.cities(row.location, remote=row.work_mode == WorkMode.remote),
        is_official=is_official,
        active=not closed or row.last_seen_at >= seen_at - RECENTLY_CLOSED,
    )


class _Book:
    """The saved openings that this read could touch."""

    def __init__(self, session: Session, source: Source, owner: UUID | None, seen_at: datetime):
        self.session = session
        self.source = source
        self.seen_at = seen_at
        self.today = seen_at.astimezone(clock.IST).date()
        self.mine = (
            Opening.owner_user_id.is_(None) if owner is None else Opening.owner_user_id == owner
        )
        self.owner = owner
        self.rows: dict[UUID, Opening] = {}
        self.keys: dict[str, Opening] = {}
        self.by_external: dict[str, Opening] = {}
        self.by_name: dict[tuple, list[Opening]] = defaultdict(list)
        self.by_link: dict[str, list[Opening]] = defaultdict(list)
        self.second_hand: dict[UUID, bool] = {
            id_: kind in _SECOND_HAND
            for id_, kind in session.execute(select(Source.id, Source.kind))
        }

    def load(self, incoming: list[_Incoming], *, complete: bool) -> None:
        listed_here = [OpeningSource.external_id.in_([i.external_id for i in incoming])]
        if complete:
            listed_here += [
                OpeningSource.gone_at.is_(None),
                Opening.status != OpeningStatus.closed,
            ]
        organisations = {i.listing.identity.organisation for i in incoming}
        links = {i.listing.identity.link for i in incoming}
        events = any(i.listing.identity.family == "event" for i in incoming)
        # Locked, so an admin's correction made meanwhile is not lost.
        rows = self.session.scalars(
            select(Opening)
            .where(
                self.mine,
                or_(
                    Opening.id.in_(
                        select(OpeningSource.opening_id)
                        .where(OpeningSource.source_id == self.source.id, or_(*listed_here))
                        .correlate(Opening)
                    ),
                    func.split_part(Opening.dedupe_key, "|", 2).in_(organisations),
                    func.split_part(Opening.dedupe_key, "|", 5).in_(links),
                    Opening.type.in_(EVENT_TYPES) if events else false(),
                ),
            )
            .order_by(Opening.id)
            .options(selectinload(Opening.sources))
            .with_for_update(of=Opening)
            .execution_options(populate_existing=True)
        )
        for row in rows:
            self.remember(row)

    def remember(self, row: Opening) -> None:
        identity = matching.identity_of(row)
        if row.id not in self.rows:
            self.rows[row.id] = row
        self.keys[row.dedupe_key] = row
        for link in row.sources:
            if link.source_id == self.source.id:
                self.by_external[link.external_id] = row
        for index, value in (
            (self.by_name, (identity.family, identity.organisation, identity.role)),
            (self.by_link, identity.link),
        ):
            if row not in index[value]:
                index[value].append(row)

    def find(self, item: _Incoming) -> Opening | None:
        if row := self.by_external.get(item.external_id):
            return row
        me = item.listing.identity
        near = {
            row.id: row
            for row in (
                *self.by_name.get((me.family, me.organisation, me.role), ()),
                *self.by_link.get(me.link, ()),
            )
        }
        matches = []
        for row in near.values():
            old = listing_of(
                row, seen_at=self.seen_at, is_official=any(s.is_official for s in row.sources)
            )
            here = any(s.source_id == self.source.id for s in row.sources)
            matches.append((matching.compare(item.listing, old, same_source=here), row))
        return matching.best(matches)

    def set_key(self, row: Opening, identity: Identity, external_id: str) -> None:
        if row.dedupe_key and matching.identity_of(row) == identity:
            return
        holder = self.keys.get(identity.key)
        if holder is None or holder is row:
            key = identity.key
        else:
            key = matching.distinct_key(identity, self.source.id, external_id)
        if row.dedupe_key and self.keys.get(row.dedupe_key) is row:
            del self.keys[row.dedupe_key]
            # Rows are written one by one, and the next may take this key before this row is.
            row.dedupe_key = f"moving|{row.id}"
            self.session.flush()
        row.dedupe_key = key

    def rank(self, link: OpeningSource) -> tuple:
        """Lowest first. The last two only make the order the same on every run."""
        return (
            not link.is_official,
            self.second_hand.get(link.source_id, True),
            str(link.source_id),
            link.external_id,
        )


def _stated(values) -> bool:
    return any(v not in _NOT_STATED and v != [] for v in values)


def _same(name: str, old: Any, new: Any) -> bool:
    if name in ("official_url", "dates_source_url") and old and new:
        # Some sites put a new token in the link on every read.
        return matching.link_id(old) == matching.link_id(new)
    return old == new


def _update_fields(row: Opening, fields: dict[str, Any], *, leads: bool, alone: bool) -> bool:
    """Copy what the source says, and return whether anything really changed.

    The leading source sets every field it states. It may also empty fields, but only when no
    other source could have filled them. Any other source just fills gaps.
    """
    frozen = set(row.corrected_fields or ())
    if any(name in frozen and getattr(row, name) for name in ("opening_date", "deadline")):
        # The link and "Expected" describe the date the admin set.
        frozen.update(_GROUPS[0])
    if "dates_source_url" in frozen and not row.dates_source_url:
        # Without a link there can be no dates.
        frozen.update(_GROUPS[0])
    changed = False
    for group in _GROUPS:
        states = _stated(fields[name] for name in group)
        if leads:
            if not states and not alone:
                continue
        elif not states or _stated(getattr(row, name) for name in group):
            continue
        for name in group:
            if name in frozen:
                continue
            old, new = getattr(row, name), fields[name]
            if old != new:
                changed = changed or not _same(name, old, new)
                setattr(row, name, new)
    return changed


def _create(book: _Book, item: _Incoming) -> Opening:
    row = Opening(
        id=uuid4(),
        owner_user_id=book.owner,
        dedupe_key="",
        status=item.status.value,
        corrected_fields=[],
        first_seen_at=book.seen_at,
        last_seen_at=book.seen_at,
        last_checked_at=book.seen_at,
        changed_at=book.seen_at,
        **item.fields,
    )
    book.set_key(row, item.listing.identity, item.external_id)
    row.sources.append(_new_link(book, item))
    if has_lapsed(row, book.today):
        row.status = OpeningStatus.closed.value
    book.session.add(row)
    book.remember(row)
    return row


def _new_link(book: _Book, item: _Incoming) -> OpeningSource:
    return OpeningSource(
        source_id=book.source.id,
        external_id=item.external_id,
        url=item.source_url,
        is_official=item.listing.is_official,
        last_seen_at=book.seen_at,
    )


def _refresh(book: _Book, row: Opening, item: _Incoming) -> bool:
    """Bring a saved opening up to date. Returns whether its content changed."""
    link = next(
        (
            s
            for s in row.sources
            if s.source_id == book.source.id and s.external_id == item.external_id
        ),
        None,
    )
    if link is None:
        link = _new_link(book, item)
        row.sources.append(link)
    link.url = item.source_url
    link.is_official = item.listing.is_official
    link.last_seen_at = book.seen_at
    link.gone_at = None

    live = [s for s in row.sources if s.gone_at is None]
    first = min(live, key=book.rank) is link
    # What the employer published stays, even after their page is gone.
    outranked = any(s.is_official for s in row.sources) and not link.is_official
    leads = first and not outranked
    changed = _update_fields(row, item.fields, leads=leads, alone=len(live) == 1)
    if leads:
        book.set_key(row, item.listing.identity, item.external_id)

    if "status" not in (row.corrected_fields or ()):
        status = item.status.value if first else row.status
        if has_lapsed(row, book.today):
            status = OpeningStatus.closed.value
        if status != row.status:
            row.status = status
            changed = True
    row.last_seen_at = row.last_checked_at = book.seen_at
    if changed:
        row.changed_at = book.seen_at
    book.remember(row)
    return changed


def _refuse_sudden_empty(session: Session, source: Source, mine, seen_at: datetime) -> None:
    today = seen_at.astimezone(clock.IST).date()
    count, last_seen = session.execute(
        select(func.count(Opening.id.distinct()), func.max(OpeningSource.last_seen_at))
        .join(OpeningSource, OpeningSource.opening_id == Opening.id)
        .where(
            mine,
            OpeningSource.source_id == source.id,
            OpeningSource.gone_at.is_(None),
            Opening.status != OpeningStatus.closed,
            not_(lapsed(today)),
        )
    ).one()
    if count >= SUDDENLY_EMPTY and last_seen > seen_at - BELIEVE_EMPTY_AFTER:
        raise SuspiciouslyEmpty(
            f"The page listed nothing, but {count} openings from it were open before. They were "
            f"kept. If it stays empty for {BELIEVE_EMPTY_AFTER.days} days, they will be closed."
        )


def save_openings(
    session: Session,
    source: Source,
    drafts: list[OpeningDraft],
    *,
    seen_at: datetime,
    complete: bool,
    owner_user_id: UUID | None = None,
) -> SaveResult:
    """Save everything one read of ``source`` found. The caller commits.

    ``complete`` means the drafts are the source's whole list, so openings it no longer has are
    closed once no other source lists them. Pass False for searches and alert emails.

    With ``owner_user_id`` the rows are private to that user, and ``session`` must be their
    ``user_session``. Otherwise ``session`` must be a ``system_session``.

    Raises SuspiciouslyEmpty, before changing anything, when a complete read of a source that had
    many openings finds none.
    """
    book = _Book(session, source, owner_user_id, seen_at)
    if complete and not drafts:
        _refuse_sudden_empty(session, source, book.mine, seen_at)

    result = SaveResult()
    incoming: dict[str, _Incoming] = {}
    for draft in drafts:
        item = _prepare(draft)
        if item is None:
            result.skipped += 1
        else:
            incoming.setdefault(item.external_id, item)

    book.load(list(incoming.values()), complete=complete)
    closed = OpeningStatus.closed.value
    # Known ids first, so a new listing is compared with rows that are already up to date.
    for item in sorted(incoming.values(), key=lambda i: i.external_id not in book.by_external):
        row = book.find(item)
        if row is None:
            _create(book, item)
            result.added += 1
            continue
        before = row.status
        if not _refresh(book, row, item):
            result.unchanged += 1
        elif row.status == closed and before != closed:
            result.closed += 1
        else:
            result.updated += 1

    if complete:
        result.closed += _close_missing(book, set(incoming))
    session.flush()
    result.closed += _close_lapsed(book)
    session.flush()
    return result


def _close_missing(book: _Book, seen: set[str]) -> int:
    """After a whole list was read: note what it dropped, and close what nobody lists any more."""
    count = 0
    for row in book.rows.values():
        here = [s for s in row.sources if s.source_id == book.source.id]
        still_here = not here or any(s.external_id in seen for s in here)
        for link in here:
            if link.gone_at is None and link.external_id not in seen:
                link.gone_at = row.last_checked_at = book.seen_at
        if still_here or row.status == OpeningStatus.closed:
            continue
        elsewhere = [s for s in row.sources if s.gone_at is None]
        forgotten = [
            s
            for s in elsewhere
            if book.second_hand.get(s.source_id)
            and s.last_seen_at < book.seen_at - SEARCH_STILL_LISTS
        ]
        if len(forgotten) < len(elsewhere) or "status" in (row.corrected_fields or ()):
            continue
        for link in forgotten:
            link.gone_at = book.seen_at
        row.status = OpeningStatus.closed.value
        row.changed_at = book.seen_at
        count += 1
    return count


def _close_lapsed(book: _Book) -> int:
    """Searches do not return old openings, so their deadlines are checked here."""
    rows = book.session.scalars(
        select(Opening).where(
            book.mine,
            Opening.status != OpeningStatus.closed,
            lapsed(book.today),
            Opening.id.in_(
                select(OpeningSource.opening_id).where(OpeningSource.source_id == book.source.id)
            ),
        )
    ).all()
    for row in rows:
        row.status = OpeningStatus.closed.value
        row.changed_at = book.seen_at
    return len(rows)
