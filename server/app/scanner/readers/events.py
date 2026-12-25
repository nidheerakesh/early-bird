"""Kaggle, Codeforces, MLH and Devfolio: competitions and hackathons."""

import re
from datetime import UTC, date, datetime, timedelta
from typing import Any

from bs4 import BeautifulSoup, Tag

from app import clock
from app.enums import OpeningStatus, OpeningType, RoleCategory, WorkMode
from app.openings import classify
from app.openings.drafts import OpeningDraft
from app.scanner.errors import NotDue, ReadFailed
from app.scanner.readers.base import Found, Reading
from app.scanner.readers.structured import embedded_json, first, objects
from app.scanner.readers.text import (
    day,
    last_day,
    moment,
    plain,
    stated_day,
    web_link,
    whole_number,
)

KAGGLE = "https://www.kaggle.com/api/v1/competitions/list"
KAGGLE_MAX_PAGES = 5
CODEFORCES = "https://codeforces.com/api/contest.list"
CODEFORCES_SPACING_SECONDS = 2  # Its API rules: one request each two seconds

_ONLINE = re.compile(r"\b(online|virtual|digital|remote)\b", re.I)


def read_kaggle(reading: Reading) -> Found:
    key = reading.settings.kaggle_key.get_secret_value()
    if not (reading.settings.kaggle_username and key):
        raise NotDue("No Kaggle key is set on the server")
    drafts: dict[str, OpeningDraft] = {}
    seen: set[str] = set()
    broken = 0
    whole = False
    for page in range(1, KAGGLE_MAX_PAGES + 1):
        data = reading.client.get_json(
            KAGGLE,
            params={"group": "general", "sortBy": "latestDeadline", "page": page},
            auth=(reading.settings.kaggle_username, key),
        )
        # Older answers are the bare list, newer ones wrap it.
        items = data.get("competitions") if isinstance(data, dict) else data
        # Kaggle always has some running, so an empty first page is a fault, not news.
        if not isinstance(items, list) or (page == 1 and not items):
            raise ReadFailed("Kaggle did not send a list of competitions")
        ids = {str(item.get("id")) for item in items if isinstance(item, dict)}
        if not items or (ids and ids <= seen):
            whole = True
            break
        seen |= ids
        for item in items:
            draft = _kaggle_competition(item, reading.now) if isinstance(item, dict) else None
            if draft is None:
                broken += 1
            elif draft.status == OpeningStatus.open:
                drafts[draft.external_id] = draft
    if broken and not drafts:
        raise ReadFailed("Kaggle's competitions no longer have the fields they should")
    note = f"{broken} competitions could not be read" if broken else ""
    return Found(list(drafts.values()), complete=whole and not broken, note=note)


def _kaggle_competition(item: dict[str, Any], now: datetime) -> OpeningDraft | None:
    """None when it cannot be read. A closed status means it is not worth listing."""
    title = plain(item.get("title"))
    link = web_link(item.get("url")) or web_link(item.get("ref"))
    ends = moment(item.get("deadline"))
    if not (item.get("id") and title and link and ends):
        return None
    enter_by = moment(item.get("newEntrantDeadline")) or ends
    # "Getting Started" ones are permanent exercises, not competitions with a deadline.
    is_exercise = plain(item.get("category")).replace(" ", "").lower() == "gettingstarted"
    is_over = is_exercise or item.get("submissionsDisabled") is True or enter_by <= now
    starts = day(item.get("enabledDate"))
    return OpeningDraft(
        external_id=str(item["id"]),
        type=OpeningType.competition,
        status=OpeningStatus.closed if is_over else OpeningStatus.open,
        organisation=plain(first(item, "organizationName", "hostName")) or "Kaggle",
        role=title,
        official_url=link,
        source_url=link,
        is_official=True,
        role_category=RoleCategory.ml,
        location="Online",
        work_mode=WorkMode.remote,
        opening_date=starts,
        deadline=last_day(enter_by.isoformat()),
        dates_source_url=link,
        team_size_max=whole_number(item.get("maxTeamSize")),
        prize=plain(item.get("reward")),
        event_start=starts,
        event_end=last_day(ends.isoformat()),
    )


def read_codeforces(reading: Reading) -> Found:
    reading.client.at_least(CODEFORCES_SPACING_SECONDS)
    data = reading.client.get_json(CODEFORCES, params={"gym": "false"})
    contests = data.get("result") if isinstance(data, dict) else None
    # The list holds every past contest too, so it is never empty.
    if not contests or not isinstance(contests, list) or data.get("status") != "OK":
        raise ReadFailed("Codeforces did not send its list of contests")
    drafts = []
    broken = 0
    for contest in contests:
        if not isinstance(contest, dict) or "phase" not in contest:
            broken += 1
        elif contest["phase"] == "BEFORE":
            draft = _codeforces_contest(contest)
            drafts += [draft] if draft else []
            broken += draft is None
    if broken and not drafts:
        raise ReadFailed("Codeforces contests no longer have the fields they should")
    note = f"{broken} contests could not be read" if broken else ""
    return Found(drafts, complete=not broken, note=note)


def _codeforces_contest(contest: dict[str, Any]) -> OpeningDraft | None:
    number, name = contest.get("id"), plain(contest.get("name"))
    if not (isinstance(number, int) and name):
        return None
    starts = ends = None
    seconds, length = contest.get("startTimeSeconds"), contest.get("durationSeconds")
    if isinstance(seconds, int):  # Left out while the time is not fixed
        try:
            begin = datetime.fromtimestamp(seconds, UTC).astimezone(clock.IST)
            starts = begin.date()
            ends = (begin + timedelta(seconds=length)).date() if isinstance(length, int) else None
        except (ValueError, OverflowError, OSError):
            return None
    link = f"https://codeforces.com/contests/{number}"
    return OpeningDraft(
        external_id=str(number),
        type=OpeningType.competition,
        status=OpeningStatus.upcoming,
        organisation="Codeforces",
        role=name,
        official_url=link,
        source_url=link,
        is_official=True,
        role_category=RoleCategory.software,
        location="Online",
        work_mode=WorkMode.remote,
        event_start=starts,
        event_end=ends,
    )


# --- Hackathon pages --------------------------------------------------------


def _hackathon(
    *,
    external_id: str,
    name: str,
    link: str,
    page: str,
    organisation: str,
    location: str,
    online: bool,
    **rest: Any,
) -> OpeningDraft:
    return OpeningDraft(
        external_id=external_id,
        type=OpeningType.hackathon,
        organisation=organisation,
        role=name,
        official_url=link,
        source_url=page,
        is_official=True,
        role_category=RoleCategory.software,
        location=location or ("Online" if online else ""),
        work_mode=WorkMode.remote if online else WorkMode.onsite,
        **rest,
    )


def _place(item: dict[str, Any]) -> str:
    """City, state and country from flat fields or from a nested location."""
    where = item.get("location")
    where = where if isinstance(where, dict) else {}
    address = where.get("address")
    address = address if isinstance(address, dict) else {}
    parts = []
    for names in (
        ("city", "addressLocality"),
        ("state", "province", "addressRegion"),
        ("country", "addressCountry"),
    ):
        found = first(item, *names) or first(where, *names) or first(address, *names)
        parts.append(plain(found.get("name") if isinstance(found, dict) else found, 80))
    if not any(parts):
        parts = [plain(item.get("location"), 120) or plain(where.get("address"), 120)]
    return _spell_country(", ".join(part for part in parts if part))


def _spell_country(place: str) -> str:
    return re.sub(r"(^|,\s*)(IN|Ind)$", r"\1India", place)


def _is_online(item: dict[str, Any]) -> bool:
    flag = first(item, "is_online", "isOnline")
    if isinstance(flag, bool):
        return flag
    where = item.get("location")
    if isinstance(where, dict) and "Virtual" in str(where.get("@type")):
        return True
    kind = first(item, "format_type", "formatType", "format", "eventAttendanceMode")
    return bool(_ONLINE.search(str(kind))) or "OnlineEvent" in str(kind)


def _in_scope(place: str, online: bool) -> bool:
    return online or classify.in_india(place)


def season_of(today: date) -> int:
    """MLH's season N runs from July of N-1 to June of N."""
    return today.year + 1 if today.month >= 7 else today.year


def read_mlh(reading: Reading) -> Found:
    season = season_of(reading.today)
    if not re.search(r"/seasons/20\d\d/", reading.url):
        raise ReadFailed("The source's address should contain /seasons/ and a year")
    page = re.sub(r"/seasons/20\d\d/", f"/seasons/{season}/", reading.url)
    soup = BeautifulSoup(reading.client.get_text(page), "html.parser")
    events = _mlh_data(soup, page) or _mlh_cards(soup, page, season)
    if not events:
        raise ReadFailed("No events were found on MLH's page, so it may have changed")
    drafts = {
        event.external_id: event
        for event in events
        if (event.event_end or event.event_start) >= reading.today
        and _in_scope(event.location, event.work_mode == WorkMode.remote)
    }
    return Found(list(drafts.values()), complete=True, note=f"{len(events)} events on the page")


def _mlh_data(soup: BeautifulSoup, page: str) -> list[OpeningDraft]:
    found = []
    for item in objects(embedded_json(soup)):
        name = plain(item.get("name"))
        starts = stated_day(first(item, "starts_at", "startsAt", "startDate"))
        link = web_link(first(item, "website_url", "websiteUrl", "url"))
        if not (name and starts and link):
            continue
        ends = stated_day(first(item, "ends_at", "endsAt", "endDate"))
        found.append(_mlh_event(name, link, page, _place(item), _is_online(item), starts, ends))
    return found


def _mlh_event(
    name: str,
    link: str,
    page: str,
    place: str,
    online: bool,
    starts: date,
    ends: date | None,
) -> OpeningDraft:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return _hackathon(
        # Built from the name and start, so it is the same from either way of reading the page.
        external_id=f"{slug}-{starts.isoformat()}",
        name=name,
        link=link,
        page=page,
        organisation="Major League Hacking",
        location=place,
        online=online,
        status=OpeningStatus.upcoming,
        event_start=starts,
        event_end=ends if ends and ends >= starts else None,
    )


_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_CARD_DATES = re.compile(
    r"^([a-z]{3,9})\.? (\d{1,2})(?:st|nd|rd|th)?"
    r"(?: ?[-–] ?(?:([a-z]{3,9})\.? )?(\d{1,2})(?:st|nd|rd|th)?)?$",
    re.I,
)


def _mlh_cards(soup: BeautifulSoup, page: str, season: int) -> list[OpeningDraft]:
    """Event cards: a name, days without a year, a place, a format and a link."""
    found = []
    for text in soup.find_all(string=lambda t: bool(_CARD_DATES.match(plain(t))), limit=300):
        dates = _CARD_DATES.match(plain(text))
        card = _card_around(text)
        if not (dates and card):
            continue
        anchor = card if card.name == "a" else card.find("a", href=True)
        link = web_link(anchor.get("href"))
        month, first_day, end_month, last = dates.groups()
        starts = _season_day(month, first_day, season)
        ends = _season_day(end_month or month, last, season) if last else None
        texts = [t for t in map(plain, card.stripped_strings) if t != dates.group(0)]
        heading = card.find(re.compile(r"^h[1-6]$"))
        name = plain(heading.get_text(" ")) if heading else next(iter(texts), "")
        others = [t for t in texts if t != name]
        place = next((t for t in others if re.search(r",\s*\w", t)), "")
        online = any(_ONLINE.fullmatch(t) for t in others)
        if name and link and starts:
            place = _spell_country(place)
            found.append(_mlh_event(name, link, page, place, online, starts, ends))
    return found


def _card_around(text: Any) -> Tag | None:
    """The smallest element that holds these dates and a link, but no other event's dates."""
    for parent in list(text.parents)[:8]:
        if sum(bool(_CARD_DATES.match(plain(t))) for t in parent.stripped_strings) > 1:
            return None
        if (parent.name == "a" and parent.get("href")) or parent.find("a", href=True):
            return parent
    return None


def _season_day(month: str, number: str, season: int) -> date | None:
    """The season's page leaves out the year, which its season settles."""
    if month[:3].lower() not in _MONTHS:
        return None
    index = _MONTHS.index(month[:3].lower()) + 1
    try:
        return date(season - 1 if index >= 7 else season, index, int(number))
    except ValueError:
        return None


_SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,80}", re.I)
_NOT_EVENTS = {"www", "api", "docs", "blog", "app", "guide", "help", "assets"}


def read_devfolio(reading: Reading) -> Found:
    soup = BeautifulSoup(reading.client.get_text(reading.url), "html.parser")
    items = [
        item
        for item in objects(embedded_json(soup))
        if isinstance(item.get("slug"), str)
        and _SLUG.fullmatch(item["slug"])
        and plain(item.get("name"))
        and first(item, "starts_at", "startsAt")
    ]
    drafts: dict[str, OpeningDraft] = {}
    for item in items:
        draft = _devfolio_event(item, reading.url, reading.now)
        if draft:
            drafts.setdefault(draft.external_id, draft)
    cards = [] if items else _devfolio_cards(soup, reading.url)
    for draft in cards:
        if _in_scope(draft.location, draft.work_mode == WorkMode.remote):
            drafts.setdefault(draft.external_id, draft)
    if not items and not cards:
        raise ReadFailed("No hackathons were found on Devfolio's page, so it may have changed")
    # The page loads more as someone scrolls, so an event missing here may still be running.
    return Found(
        list(drafts.values()),
        complete=False,
        note=f"{len(items) or len(cards)} hackathons on the page",
    )


def _devfolio_event(item: dict[str, Any], page: str, now: datetime) -> OpeningDraft | None:
    """None when the event is over, closed for entries, or abroad."""
    settings = first(item, "settings", "hackathon_setting", "hackathon_settings")
    settings = settings if isinstance(settings, dict) else {}
    opens = first(settings, "reg_starts_at") or item.get("reg_starts_at")
    closes = first(settings, "reg_ends_at") or item.get("reg_ends_at")
    online, place = _is_online(item), _place(item)
    ends = moment(first(item, "ends_at", "endsAt"))
    if not _in_scope(place, online) or (ends and ends < now):
        return None
    if (closed := moment(closes)) and closed < now:
        return None
    opened = moment(opens)
    link = f"https://{item['slug'].lower()}.devfolio.co/"
    smallest = whole_number(first(item, "team_min", "team_size_min"))
    largest = whole_number(first(item, "team_max", "team_size", "team_size_max"))
    starts_on, closes_on = day(first(item, "starts_at", "startsAt")), last_day(closes)
    return _hackathon(
        external_id=item["slug"].lower(),
        name=plain(item["name"]),
        link=link,
        page=page,
        organisation="Devfolio",
        location=place,
        online=online,
        status=OpeningStatus.upcoming if opened and opened > now else OpeningStatus.open,
        opening_date=day(opens),
        deadline=closes_on,
        dates_source_url=page if day(opens) or closes_on else None,
        team_size_min=smallest,
        team_size_max=largest,
        event_start=starts_on,
        event_end=day(first(item, "ends_at", "endsAt")),
    )


def _devfolio_cards(soup: BeautifulSoup, page: str) -> list[OpeningDraft]:
    """Without the page's data only the name, link and place are certain, so no dates."""
    found: dict[str, OpeningDraft] = {}
    for link in soup.find_all("a", href=True):
        match = re.match(r"https://([a-z0-9-]+)\.devfolio\.co(?:/|\?|$)", link["href"], re.I)
        heading = link.find(["h2", "h3"])
        if not match or match[1].lower() in _NOT_EVENTS or not isinstance(heading, Tag):
            continue
        slug, name = match[1].lower(), plain(heading.get_text(" "))
        texts = [plain(text, 120) for text in link.stripped_strings if text.strip() != name]
        online = any(_ONLINE.fullmatch(text) for text in texts)
        place = next((text for text in texts if classify.in_india(text)), "")
        if name:
            found[slug] = _hackathon(
                external_id=slug,
                name=name,
                link=f"https://{slug}.devfolio.co/",
                page=page,
                organisation="Devfolio",
                location=place,
                online=online,
            )
    return list(found.values())
