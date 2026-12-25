"""Decides when two listings are the same opening.

The dedupe key is ``family|organisation|role|year or start date|link``. For jobs and programs the
link is part of it. Hackathons and competitions leave it empty, because several sites list the
same event and each links to its own page.
"""

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from enum import IntEnum
from functools import lru_cache
from urllib.parse import parse_qsl, unquote, urlsplit, urlunsplit

from app.enums import EVENT_TYPES, OpeningType

_TRACKING = re.compile(
    r"utm_\w+|gclid|gbraid|wbraid|fbclid|msclkid|dclid|igshid|mc_[ce]id|_ga|_gl|_hs\w+|"
    r"trk\w*|trackingid|refid|gh_src|lever-(source|origin|via)(\[\])?|li_fat_id|"
    r"midtoken|midsig|otptoken|lipi|licu",
    re.I,
)
# Mostly tracking, but a few sites need them, so they are ignored only when comparing.
_WEAK_TRACKING = re.compile(r"ref|referr?er|src|source|via|from|campaign|medium", re.I)

_KNOWN_JOB_LINKS = (
    ("greenhouse", re.compile(r"(^|\.)greenhouse\.io$"), re.compile(r"/jobs/(\d+)")),
    (
        "lever",
        re.compile(r"^jobs\.(eu\.)?lever\.co$"),
        re.compile(r"^/[^/]+/([0-9a-f]{8}-[0-9a-f-]{27})", re.I),
    ),
    ("linkedin", re.compile(r"(^|\.)linkedin\.com$"), re.compile(r"/jobs/view/(?:[^/]*-)?(\d+)")),
    (
        "adzuna",
        re.compile(r"(^|\.)adzuna\.(com|in|co\.uk)$"),
        re.compile(r"/(?:land/ad|details)/(\d+)"),
    ),
)
_JOB_ID = re.compile(r"(?<!\d)(?!(?:19|20)\d\d(?!\d))\d{4,}|[0-9a-f]{8}-[0-9a-f]{4}-", re.I)
_YEAR = re.compile(r"(?<!\d)(20[2-9]\d)(?!\d)")
_COMPANY_ENDINGS = frozenset(
    "inc incorporated llc llp ltd limited pvt private corp corporation co company gmbh plc bv sa "
    "ag india".split()
)


def is_web_link(url: str) -> bool:
    try:
        parts = urlsplit(url)
        return parts.scheme.lower() in ("http", "https") and bool(parts.hostname)
    except ValueError:
        return False


@lru_cache(maxsize=8192)
def clean_link(url: str) -> str:
    """The same address without tracking, fit to show and open."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return url.strip()
    query = "&".join(
        pair
        for pair in parts.query.split("&")
        if pair and not _TRACKING.fullmatch(unquote(pair.split("=", 1)[0]))
    )
    fragment = parts.fragment if parts.fragment.startswith(("/", "!")) else ""
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path, query, fragment))


@lru_cache(maxsize=8192)
def link_id(url: str) -> str:
    """One name for every spelling of a link. Only for comparing, never for opening."""
    try:
        parts = urlsplit(url.strip())
        host = (parts.hostname or "").rstrip(".").removeprefix("www.")
        port = parts.port
    except ValueError:
        return _bounded(re.sub(r"[|\s]", "", url.casefold()))
    params = parse_qsl(parts.query, keep_blank_values=True)
    named = {name.lower(): value for name, value in params}
    if named.get("gh_jid", "").isdigit():
        return f"greenhouse:{named['gh_jid']}"
    if host.endswith("greenhouse.io") and named.get("token", "").isdigit():
        return f"greenhouse:{named['token']}"
    for site, hosts, path in _KNOWN_JOB_LINKS:
        if hosts.search(host) and (found := path.search(parts.path)):
            return f"{site}:{found[1].lower()}"
    kept = sorted(
        (name, value)
        for name, value in params
        if not _TRACKING.fullmatch(name) and not _WEAK_TRACKING.fullmatch(name)
    )
    text = host + (f":{port}" if port not in (None, 80, 443) else "") + unquote(parts.path)
    text = re.sub(r"/{2,}", "/", text).rstrip("/")
    if kept:
        text += "?" + "&".join(f"{name}={value}" for name, value in kept)
    if parts.fragment.startswith(("/", "!")):
        text += "#" + parts.fragment.rstrip("/")
    return _bounded(text.replace("|", "%7c"))


def _bounded(text: str, limit: int = 300) -> str:
    """Postgres cannot index very long keys."""
    if len(text) <= limit:
        return text
    return f"{text[:60]}~{hashlib.sha256(text.encode()).hexdigest()}"


def names_one_job(link: str) -> bool:
    """True when a link_id holds a job number, so it cannot be a general careers page."""
    return bool(_JOB_ID.search(link.partition("/")[2])) or link.startswith(
        ("greenhouse:", "lever:", "linkedin:", "adzuna:")
    )


def plain(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    text = text.replace("c++", "cpp").replace("c#", "csharp").replace("&", " and ")
    return " ".join(re.sub(r"[^\w]+|_", " ", re.sub(r"['’.]", "", text)).split())


def plain_organisation(name: str) -> str:
    words = plain(name).split()
    while len(words) > 1 and words[-1] in _COMPANY_ENDINGS:
        words.pop()
    if len(words) > 1 and words[0] == "the":
        words.pop(0)
    return " ".join(words)


@dataclass(frozen=True, slots=True)
class Identity:
    family: str  # "job" for everything with an application, "event" for contests
    organisation: str
    role: str
    when: str  # Year for jobs, start date for events. Empty when not stated.
    link: str

    @property
    def key(self) -> str:
        link = "" if self.family == "event" else self.link
        return "|".join((self.family, self.organisation, self.role, self.when, link))


def identify(
    *,
    type: str,
    organisation: str,
    role: str,
    official_url: str,
    deadline: date | None = None,
    opening_date: date | None = None,
    dates_expected: bool = False,
    event_start: date | None = None,
) -> Identity:
    event = type in EVENT_TYPES
    if event:
        when = event_start.isoformat() if event_start else ""
    else:
        years = _YEAR.findall(role)
        when = years[-1] if years else ""
        # Yearly programs reuse one page. Jobs do not, and sources disagree on their dates.
        yearly = type in (OpeningType.research, OpeningType.fellowship)
        if not when and yearly and not dates_expected and (stated := deadline or opening_date):
            when = str(stated.year)
    return Identity(
        family="event" if event else "job",
        organisation=_bounded(plain_organisation(organisation)),
        role=_bounded(plain(role)),
        when=when,
        link=link_id(official_url),
    )


def identity_of(row) -> Identity:
    """Identity of a saved opening, by the names its source used even if an admin changed them."""
    parts = row.dedupe_key.split("|")
    if len(parts) >= 5 and parts[0] in ("job", "event"):
        link = parts[4] or link_id(row.official_url)
        return Identity(parts[0], parts[1], parts[2], parts[3], link)
    return identify(
        type=row.type,
        organisation=row.organisation,
        role=row.role,
        official_url=row.official_url,
        event_start=row.event_start,
    )


def distinct_key(identity: Identity, source_id: object, external_id: str) -> str:
    """For an opening that is different although its key is taken."""
    own = hashlib.sha256(f"{source_id}|{external_id}".encode()).hexdigest()[:16]
    return f"{identity.key}|{own}"


class Match(IntEnum):
    different = 0
    possible = 1  # Same names, but one does not say where. Trust it only when it is the only one.
    likely = 2  # Same names and place, from sources that link to different pages
    same = 3


@dataclass(frozen=True, slots=True)
class Listing:
    identity: Identity
    places: frozenset[str]
    is_official: bool  # The link is the employer's or organiser's own
    active: bool = True  # Open, or closed only recently


def compare(new: Listing, old: Listing, *, same_source: bool) -> Match:
    """``same_source``: the source that lists ``new`` also lists ``old``, under another id."""
    a, b = new.identity, old.identity
    if a.family != b.family:
        return Match.different
    names = a.organisation == b.organisation and a.role == b.role
    same_link = a.link == b.link
    apart = bool(new.places and old.places and not new.places & old.places)

    # One source lists each round of a yearly program, or each date of an event, on its own.
    if a.when != b.when and (same_source or (a.when and b.when)):
        return Match.different
    if a.family == "event":
        if names and a.when and b.when:
            return Match.same
        if same_link and (names or (names_one_job(a.link) and not same_source)):
            return Match.same
        if names and not same_source and old.active:
            return Match.likely
        return Match.different

    if same_link and names:
        return Match.different if same_source and apart else Match.same
    if same_link and names_one_job(a.link) and not same_source:
        return Match.same
    # One source with two ids, or an employer with two pages, means two openings.
    if not names or same_source or (new.is_official and old.is_official) or not old.active:
        return Match.different
    if apart:
        return Match.different
    return Match.likely if new.places and old.places else Match.possible


def best[T](matches: list[tuple[Match, T]]) -> T | None:
    """The one row to merge into, or None when there is none or it cannot be told which."""
    for level in (Match.same, Match.likely, Match.possible):
        found = [row for match, row in matches if match == level]
        if found:
            return found[0] if level == Match.same or len(found) == 1 else None
    return None
