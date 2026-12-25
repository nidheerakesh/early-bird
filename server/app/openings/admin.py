"""Admin work on the shared list: corrections, and sources that need no new code."""

import re
from datetime import date
from typing import Any
from urllib.parse import quote, urlsplit
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import clock
from app import schemas as s
from app.enums import OpeningStatus, RoleCategory, SourceKind, WorkMode
from app.models import Opening, Source
from app.openings.saving import has_lapsed
from app.openings.service import ADZUNA_ATTRIBUTION

# --- Corrections ------------------------------------------------------------

_REQUIRED = {
    "type": "type",
    "status": "status",
    "organisation": "organisation",
    "role": "role",
    "official_url": "official link",
}
# What "no value" is stored as, for fields the database does not leave empty.
_EMPTY = {
    "role_category": RoleCategory.other,
    "location": "",
    "work_mode": WorkMode.unknown,
    "eligibility_text": "",
    "eligible_batches": [],
    "eligible_branches": [],
    "eligible_semesters": [],
    "dates_expected": False,
    "stipend": "",
    "is_unpaid": False,
    "prize": "",
}


def correct(db: Session, opening_id: UUID, body: s.CorrectOpening) -> None:
    row = db.get(Opening, opening_id, with_for_update=True)
    if row is None or row.owner_user_id is not None:
        raise HTTPException(404, "This opening is not on the shared list")
    today = clock.today_ist()
    had_lapsed = has_lapsed(row, today)

    changed = False
    for name in sorted(body.model_fields_set):
        value = getattr(body, name)
        if value is None:
            if name in _REQUIRED:
                raise HTTPException(422, f"The {_REQUIRED[name]} cannot be empty")
            value = _EMPTY.get(name)
        elif name in ("eligible_batches", "eligible_semesters"):
            value = sorted(set(value))
        elif name == "eligible_branches":
            value = list(dict.fromkeys(b for b in value if b))
        if getattr(row, name) != value:
            setattr(row, name, value)
            changed = True
    _check(row)

    row.corrected_fields = sorted({*(row.corrected_fields or ()), *body.model_fields_set})
    lapsed_now = has_lapsed(row, today)
    if (
        had_lapsed
        and not lapsed_now
        and row.status == OpeningStatus.closed
        and "status" not in row.corrected_fields
        and any(o.gone_at is None for o in row.sources)
    ):
        # It was closed only because of the date that was just put right.
        row.status = OpeningStatus.open.value
    if changed:
        row.changed_at = clock.now()
    db.commit()


def _check(row: Opening) -> None:
    def need(ok: bool, message: str) -> None:
        if not ok:
            raise HTTPException(422, message)

    def in_order(first, last) -> bool:
        return first is None or last is None or first <= last

    need(
        bool(row.dates_source_url) or not (row.opening_date or row.deadline),
        "Add the link where the dates are stated, or clear the dates",
    )
    need(in_order(row.opening_date, row.deadline), "The deadline is before the opening date")
    need(in_order(row.event_start, row.event_end), "The event ends before it starts")
    need(
        all(n is None or 1 <= n <= 1000 for n in (row.team_size_min, row.team_size_max))
        and in_order(row.team_size_min, row.team_size_max),
        "Check the team size",
    )
    need(row.min_cpi is None or 0 <= row.min_cpi <= 10, "The CPI must be between 0 and 10")
    need(
        all(2000 <= y <= 2100 for y in row.eligible_batches),
        "Enter batches as graduation years, such as 2028",
    )
    need(all(1 <= n <= 12 for n in row.eligible_semesters), "Semesters go from 1 to 12")


# --- Sources ----------------------------------------------------------------

_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}")
_DOMAIN = re.compile(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}")
# Anyone can send from these, so trusting them would let anyone add openings.
_PUBLIC_MAIL = frozenset(
    "gmail.com googlemail.com outlook.com hotmail.com live.com msn.com yahoo.com yahoo.co.in "
    "yahoo.in ymail.com icloud.com me.com aol.com proton.me protonmail.com zoho.com zohomail.in "
    "rediffmail.com gmx.com mail.com".split()
)
_CONFIG_KEYS = {
    SourceKind.greenhouse: "board",
    SourceKind.lever: "company",
    SourceKind.jsearch: "queries",
    SourceKind.adzuna: "queries",
    SourceKind.alert_email: "sender_domains",
}


def _strings(value: Any, *, most: int, longest: int) -> list[str] | None:
    if not isinstance(value, list) or not 1 <= len(value) <= most:
        return None
    if not all(isinstance(v, str) for v in value):
        return None
    tidy = list(dict.fromkeys(" ".join(v.split()) for v in value))
    fine = all(v and len(v) <= longest and v.isprintable() for v in tidy)
    return tidy if fine else None


def _check_more_pages(source: Source, config: dict[str, Any]) -> dict[str, Any]:
    """Program pages move each year. Only the starting source's own site may be named."""
    pages = config.get("more_pages")
    if set(config) - {"more_pages"} or not isinstance(pages, list) or len(pages) > 5:
        raise HTTPException(422, 'The settings for this source are up to 5 "more_pages"')

    def site(url: str) -> str:
        return (urlsplit(url).hostname or "").removeprefix("www.")

    for page in pages:
        if not isinstance(page, str) or not page.startswith("https://") or len(page) > 500:
            raise HTTPException(422, "Enter full page addresses, starting with https://")
        if site(page) != site(source.url):
            raise HTTPException(422, f"Only pages on {site(source.url)} can be added here")
    return {"more_pages": pages}


def check_config(kind: SourceKind, config: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """The tidy settings and the address they lead to.

    The address is always built here from a strict name, so settings can never send the server
    to another host.
    """
    key = _CONFIG_KEYS.get(kind)
    if key is None:
        raise HTTPException(422, "This kind of source has no settings to change here")
    named = kind in (SourceKind.greenhouse, SourceKind.lever)
    if key not in config or set(config) - {key, "organisation" if named else key}:
        raise HTTPException(422, f'The settings for this kind of source are just "{key}"')
    value = config[key]

    if kind in (SourceKind.greenhouse, SourceKind.lever):
        if not isinstance(value, str) or not _SLUG.fullmatch(value.strip()):
            raise HTTPException(
                422,
                "Enter only the company's short name from its job board address: letters, "
                "numbers, hyphens and underscores",
            )
        slug = value.strip()
        tidy = {key: slug}
        if "organisation" in config:
            # The name to show, when the board's own is not it.
            shown = _strings([config["organisation"]], most=1, longest=200)
            if not shown:
                raise HTTPException(422, "Enter the company's name in up to 200 characters")
            tidy["organisation"] = shown[0]
        if kind == SourceKind.greenhouse:
            return tidy, f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
        return tidy, f"https://api.lever.co/v0/postings/{slug}"

    if kind == SourceKind.alert_email:
        domains = _strings(value, most=10, longest=253)
        domains = [d.lower() for d in domains or ()]
        if not domains or not all(_DOMAIN.fullmatch(d) for d in domains):
            raise HTTPException(422, "Enter sender domains such as alerts.example.com")
        if public := next((d for d in domains if d in _PUBLIC_MAIL), None):
            raise HTTPException(422, f"Anyone can send email from {public}, so it cannot be used")
        return {key: list(dict.fromkeys(domains))}, f"https://{quote(domains[0])}"

    queries = _strings(value, most=20, longest=100)
    if not queries:
        raise HTTPException(422, "Enter 1 to 20 search terms of up to 100 characters each")
    if kind == SourceKind.jsearch:
        return {key: queries}, "https://jsearch.p.rapidapi.com/search"
    return {key: queries}, "https://api.adzuna.com/v1/api/jobs/in/search/1"


def _check_terms_date(checked_on: date | None) -> None:
    if checked_on and checked_on > clock.today_ist():
        raise HTTPException(422, "The date the terms were checked cannot be in the future")


def _board(kind: str, config: dict[str, Any]) -> tuple[str, str] | None:
    if kind not in (SourceKind.greenhouse, SourceKind.lever):
        return None
    return str(kind), str(config.get(_CONFIG_KEYS[SourceKind(kind)], "")).casefold()


def _check_not_taken(
    db: Session, *, name: str, kind: str, config: dict[str, Any], except_id: UUID | None = None
) -> None:
    board = _board(kind, config)
    for other in db.scalars(select(Source)):
        if other.id == except_id:
            continue
        if other.name.casefold() == name.casefold():
            raise HTTPException(409, "A source with this name already exists")
        if board and board == _board(other.kind, other.config):
            raise HTTPException(409, f"This job board is already on the list as {other.name}")


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "A source with this name already exists") from error


def add(db: Session, body: s.AddSource) -> Source:
    if body.kind not in _CONFIG_KEYS:
        raise HTTPException(
            422,
            "Only Greenhouse and Lever job boards, JSearch and Adzuna searches, and alert email "
            "senders can be added here. Other websites need their own reader.",
        )
    config, url = check_config(body.kind, body.config)
    _check_terms_date(body.terms_checked_on)
    _check_not_taken(db, name=body.name, kind=body.kind, config=config)
    source = Source(
        name=body.name,
        kind=body.kind.value,
        url=url,
        config=config,
        enabled=False,
        terms_checked_on=body.terms_checked_on,
        terms_note=body.terms_note,
    )
    if body.kind == SourceKind.adzuna:
        source.attribution_label, source.attribution_url = ADZUNA_ATTRIBUTION
    db.add(source)
    _commit(db)
    db.refresh(source)
    return source


def update(db: Session, source_id: UUID, body: s.UpdateSource) -> Source:
    source = db.get(Source, source_id, with_for_update=True)
    if source is None:
        raise HTTPException(404, "This source does not exist")
    sent = body.model_fields_set
    if body.config is not None:
        if "more_pages" in (source.config or {}):
            source.config = _check_more_pages(source, body.config)
        else:
            source.config, source.url = check_config(SourceKind(source.kind), body.config)
    if body.name is not None:
        source.name = body.name
    if body.name is not None or body.config is not None:
        with db.no_autoflush:
            _check_not_taken(
                db, name=source.name, kind=source.kind, config=source.config, except_id=source.id
            )
    if "terms_checked_on" in sent:
        _check_terms_date(body.terms_checked_on)
        source.terms_checked_on = body.terms_checked_on
    if "terms_note" in sent:
        source.terms_note = body.terms_note or ""
    if body.enabled is not None:
        source.enabled = body.enabled
        if body.enabled:
            source.paused_reason = None
    # Alert sources start on without a date, because no site is read for them.
    asked = body.enabled or "terms_checked_on" in sent
    if asked and source.enabled and source.terms_checked_on is None:
        raise HTTPException(
            422,
            "Check the site's terms and fill in the date you did, before turning this source on"
            if body.enabled
            else "Turn this source off before clearing the date its terms were checked",
        )
    _commit(db)
    return source
