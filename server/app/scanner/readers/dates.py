"""Finds application dates in the text of a program's page.

Careful on purpose: a date counts only when the words next to it say that applications open or
close. Anything else, and anything the page contradicts, is left out.
"""

import re
from dataclasses import dataclass
from datetime import date

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?"
)
_NUMBER = r"\d{1,2}(?!\d|:)(?:st|nd|rd|th)?"
_DATE = re.compile(
    rf"""
    (?P<iso>\b20\d\d-\d\d-\d\d\b)
    | (?<![\d./-])(?P<d1>\d{{1,2}})[./-](?P<m1>\d{{1,2}})[./-](?P<y1>20\d\d)\b
    | \b(?P<m2>{_MONTH})\s*(?P<d2>{_NUMBER})(?:,?\s+(?P<y2>20\d\d)\b)?
    | \b(?P<d3>{_NUMBER})\s*(?:of\s+)?(?P<m3>{_MONTH})(?:,?\s+(?P<y3>20\d\d)\b)?
    """,
    re.I | re.X,
)

_APPLYING = re.compile(
    r"\bappl(?:y|ication|ications|ying)\b|\bregistrations?\b|\blast date\b|\bdue date\b|"
    r"\bdeadline\b",
    re.I,
)
_CLOSING = re.compile(
    r"\bdeadline\b|\blast (?:date|day)\b|\bdue\b|\bclos(?:e|es|ed|ing)\b|\bends?\b|\bapply by\b|"
    r"\b(?:un)?till?\b|\bon or before\b",
    re.I,
)
_OPENING = re.compile(r"\bopen(?:s|ed|ing)?\b|\bbegins?\b|\bstarts?\b|\bfrom\b|\bonwards\b", re.I)
# Dates of other steps, which pages list beside the ones that matter.
_OTHER_STEP = re.compile(
    r"\b(?:results?|confirm\w*|fees?|payment|joining|report\w*|abstract|poster|stipend|interviews?|"
    r"hostel|accommodation|selection|announce\w*|advertisement|inauguration|certificates?|"
    r"coding|orientation|evaluations?)\b",
    re.I,
)
_JOINING = {"to", "till", "until", "through", "and", "-", "–", "—"}
_EXTENDED = re.compile(r"^\W*extended\b", re.I)


@dataclass(frozen=True, slots=True)
class Window:
    """When applications open and close, as the page states it. Either can be missing."""

    opens: date | None = None
    closes: date | None = None

    def __bool__(self) -> bool:
        return bool(self.opens or self.closes)


@dataclass(slots=True)
class _Seen:
    kind: str  # "opens" or "closes"
    on: date
    extended: bool = False


def find_window(
    lines: list[str], *, about: str = "", not_about: str = "", labels_follow: bool = False
) -> Window:
    """The latest application window on the page.

    ``about`` and ``not_about`` are patterns the words beside a date must and must not match.
    ``labels_follow`` is for pages that write the date first and its meaning after it.
    """
    seen: list[_Seen] = []
    year: int | None = None
    for index, line in enumerate(lines):
        matches = list(_DATE.finditer(line))
        if not matches:
            years = set(re.findall(r"\b20\d\d\b", line))
            if len(years) == 1 and len(line) <= 80:
                year = int(years.pop())
            continue
        after = lines[index + 1] if index + 1 < len(lines) else ""
        before = lines[index - 1] if index else ""
        # Another date there means that line's words belong to its own date.
        after = "" if _DATE.search(after) else after
        before = "" if _DATE.search(before) else before
        seen += _read_line(
            line, matches, year, after if labels_follow else before, about, not_about, labels_follow
        )
    return _latest(seen)


def _read_line(
    line: str,
    matches: list[re.Match[str]],
    year: int | None,
    beside: str,
    about: str,
    not_about: str,
    labels_follow: bool,
) -> list[_Seen]:
    # "February 2 to February 22, 2026": the year is written once, after the last date.
    written = [int(y) for m in matches if (y := m["y1"] or m["y2"] or m["y3"])]
    if len(set(written)) == 1:
        year = written[0]
    ends = [m.end() for m in matches]
    starts = [m.start() for m in matches[1:]] + [len(line)]
    leads = [line[a : m.start()] for a, m in zip([0, *ends], matches, strict=False)]
    tails = [line[a:b] for a, b in zip(ends, starts, strict=True)]
    found: list[_Seen] = []
    previous: str | None = None
    for match, lead, tail in zip(matches, leads, tails, strict=True):
        on = _to_date(match, year)
        if previous and _bare(lead) in _JOINING:
            # The second end of "opens A till B". One inside another step stays ignored.
            kind = "closes" if previous == "opens" else None
        elif previous == "closes" and not lead.strip(" |,;/") and _EXTENDED.match(tail):
            kind = "closes"
        else:
            sides = [(tail, 0), (lead, -1)] if labels_follow else [(lead, -1), (tail, 0)]
            words, nearest = next(
                (side for side in sides if re.search(r"[a-z]{3}", _bare(side[0]), re.I)),
                (beside, 0 if labels_follow else -1),
            )
            words = _nearest_sentence(words, nearest)
            kind = _meaning(words, about, not_about)
            if kind is None and match is not matches[-1] and _bare(tail) in _JOINING:
                kind = _window_start(words, about, not_about)
        previous = kind
        if kind and on:
            extended = bool(_EXTENDED.match(tail) or re.search(r"\bextended\b", lead, re.I))
            found.append(_Seen(kind, on, extended))
    return found


def _bare(text: str) -> str:
    """The text without times, weekdays and remarks in brackets, which say nothing here."""
    text = re.sub(
        r"\([^()]{0,40}\)|\b\d{1,2}(?::\d\d)?\s?(?:am|pm)\b|\b\d\d?:\d\d\b", " ", text, flags=re.I
    )
    text = re.sub(
        r"\b(?:utc|ist|gmt|am|pm|at|noon|midnight|hrs|(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|"
        r"sat(?:ur)?|sun)(?:day)?)\b",
        " ",
        text,
        flags=re.I,
    )
    return text.strip(" ,|.:;\t").lower()


def _nearest_sentence(text: str, which: int) -> str:
    """An earlier or later sentence is about something else."""
    return re.split(r"(?<=[a-z)])[.;]\s+(?=[A-Z])", text)[which]


def _window_start(words: str, about: str, not_about: str) -> str | None:
    """A range after "Application period" names no opening word, but its first day is one."""
    if re.search(r"\b(?:applications?|registration)\s*(?:period|window|dates?)?\W*$", words, re.I):
        return "opens" if _concerns(words, about, not_about) else None
    return None


def _concerns(words: str, about: str, not_about: str) -> bool:
    return (
        bool(_APPLYING.search(words))
        and not _OTHER_STEP.search(words)
        and (not about or bool(re.search(about, words, re.I)))
        and not (not_about and re.search(not_about, words, re.I))
    )


def _meaning(words: str, about: str, not_about: str) -> str | None:
    if not _concerns(words, about, not_about):
        return None
    if _CLOSING.search(words):
        return "closes"
    return "opens" if _OPENING.search(words) else None


def _to_date(match: re.Match[str], year: int | None) -> date | None:
    try:
        if match["iso"]:
            return date.fromisoformat(match["iso"])
        if match["d1"]:  # Day first, as these pages are Indian
            return date(int(match["y1"]), int(match["m1"]), int(match["d1"]))
        name = match["m2"] or match["m3"]
        number = re.match(r"\d+", match["d2"] or match["d3"])
        written = match["y2"] or match["y3"] or year
        if not (written and number):
            return None
        return date(int(written), _MONTHS.index(name[:3].lower()) + 1, int(number[0]))
    except ValueError:
        return None


def _latest(seen: list[_Seen]) -> Window:
    if not seen:
        return Window()
    newest = max(item.on.year for item in seen)
    closes = _agreed([i for i in seen if i.kind == "closes" and i.on.year == newest])
    opens = _agreed([i for i in seen if i.kind == "opens" and i.on.year == newest])
    if opens and closes and opens > closes:
        return Window()
    return Window(opens, closes)


def _agreed(items: list[_Seen]) -> date | None:
    """The one date the page gives. An extension replaces the first deadline."""
    extended = [item.on for item in items if item.extended]
    if extended:
        return max(extended)
    dates = {item.on for item in items}
    return dates.pop() if len(dates) == 1 else None
