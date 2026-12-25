"""Small helpers for text, links and times that come from outside. All of it is data."""

import re
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, NavigableString

from app import clock

_BLOCKS = (
    "address article aside blockquote br dd details div dl dt fieldset figure footer form h1 h2 "
    "h3 h4 h5 h6 header hr li main nav ol p pre section summary table tbody tfoot thead tr ul"
).split()


def plain(value: Any, limit: int = 300) -> str:
    """One line of text without markup, or "" when the value is not text."""
    if not isinstance(value, str):
        return ""
    if "<" in value and ">" in value:
        value = BeautifulSoup(value, "html.parser").get_text()
    value = " ".join(value.replace("\x00", "").split())
    return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"


def web_link(value: Any) -> str:
    """The link if it is an ordinary web address, else ""."""
    if not isinstance(value, str) or len(value) > 2000:
        return ""
    value = value.strip()
    try:
        parts = urlsplit(value)
    except ValueError:
        return ""
    good = parts.scheme in ("http", "https") and "." in (parts.hostname or "")
    return value if good and not re.search(r"[\s<>\"]", value) else ""


def moment(value: Any) -> datetime | None:
    """A time from ISO text. Without a zone it is taken as UTC, which these services use."""
    if not isinstance(value, str):
        return None
    try:
        found = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    return found if found.tzinfo else found.replace(tzinfo=UTC)


def day(value: Any) -> date | None:
    """The day in India. Text that is only a date is kept as it is."""
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value.strip()):
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            return None
    found = moment(value)
    return found.astimezone(clock.IST).date() if found else None


def last_day(value: Any) -> date | None:
    """The last day someone in India can still act.

    A deadline of 23:59 UTC is 5:29 the next morning in India. Showing that next day would make
    people late, so a deadline before noon counts as the day before.
    """
    found = moment(value)
    if found is None or (isinstance(value, str) and len(value.strip()) == 10):
        return day(value)
    local = found.astimezone(clock.IST)
    return local.date() - timedelta(days=1) if local.hour < 12 else local.date()


def stated_day(value: Any) -> date | None:
    """The day as written, for events whose times are in a zone the page does not name."""
    return day(value.strip()[:10]) if isinstance(value, str) else None


def whole_number(value: Any) -> int | None:
    is_count = isinstance(value, int) and not isinstance(value, bool) and 0 < value < 1000
    return value if is_count else None


def page_lines(html: str) -> list[str]:
    """The page as a reader sees it: one line per block, one line per table row."""
    soup = BeautifulSoup(html, "html.parser")
    # A struck-through date is one the page has withdrawn.
    for tag in soup(["script", "style", "noscript", "template", "del", "s", "strike"]):
        tag.decompose()
    for text in soup.find_all(string=True):
        # Exactly this type: comments are a kind of string too, and must stay hidden.
        if type(text) is NavigableString and "\n" in text:
            text.replace_with(NavigableString(text.replace("\n", " ")))
    for row in soup.find_all("tr"):
        if row.find("table") or len(row.get_text()) > 600:
            continue
        cells = [" ".join(c.get_text(" ").split()) for c in row.find_all(["td", "th"])]
        row.string = " | ".join(cell for cell in cells if cell)
    for tag in soup.find_all(_BLOCKS):
        tag.insert_before(NavigableString("\n"))
        tag.insert_after(NavigableString("\n"))
    lines = (" ".join(line.split()) for line in soup.get_text().split("\n"))
    return [line for line in lines if line]
