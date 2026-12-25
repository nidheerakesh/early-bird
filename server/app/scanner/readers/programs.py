"""Programs with one page and one round at a time: GSoC, LFX, Outreachy, SURGE, SURE, SRIP."""

import re
from dataclasses import dataclass
from datetime import date, timedelta

from app.enums import OpeningStatus, OpeningType, RoleCategory, SourceKind, WorkMode
from app.openings.drafts import OpeningDraft
from app.scanner.errors import ReadFailed
from app.scanner.readers.base import Found, Reading
from app.scanner.readers.dates import Window, find_window
from app.scanner.readers.text import page_lines, plain, web_link

# How long a finished round is shown as closed before the row turns into the next one.
SHOW_CLOSED = timedelta(days=60)
# A page that gives only an opening day is believed for this long.
ASSUME_OPEN = timedelta(days=30)


@dataclass(frozen=True, slots=True)
class Program:
    organisation: str
    role: str
    type: OpeningType
    location: str
    work_mode: WorkMode
    # Every pattern must be on the pages, or they no longer describe this program.
    must_mention: tuple[str, ...]
    usual_month: int  # When applications usually close. Only decides which round comes next.
    category: RoleCategory = RoleCategory.research
    about: str = ""
    not_about: str = ""
    labels_follow: bool = False
    months: frozenset[int] = frozenset(range(1, 13))


PROGRAMS = {
    SourceKind.gsoc: Program(
        organisation="Google Summer of Code",
        role="Open-source contributor",
        type=OpeningType.fellowship,
        location="Remote",
        work_mode=WorkMode.remote,
        must_mention=(r"summer of code|gsoc", r"contributor", r"timeline"),
        usual_month=3,
        category=RoleCategory.software,
        about=r"contributor",
        not_about=r"mentoring organi[sz]ation|discuss",
        labels_follow=True,
    ),
    SourceKind.outreachy: Program(
        organisation="Outreachy",
        role="Open-source internship, May to August",
        type=OpeningType.internship,
        location="Remote",
        work_mode=WorkMode.remote,
        must_mention=(r"outreachy", r"initial application"),
        usual_month=2,
        category=RoleCategory.software,
        about=r"initial application",
        labels_follow=True,
        # Students in India can join only the May to August round, which takes applications in
        # these months. Dates of the December round must not appear on this row.
        months=frozenset({1, 2, 3, 4}),
    ),
    SourceKind.surge: Program(
        organisation="IIT Kanpur",
        role="SURGE summer research internship",
        type=OpeningType.research,
        location="Kanpur, India",
        work_mode=WorkMode.onsite,
        must_mention=(r"\bsurge\b", r"kanpur|iitk"),
        usual_month=2,
    ),
    SourceKind.sure: Program(
        organisation="IIT Hyderabad",
        role="SURE summer research internship",
        type=OpeningType.research,
        location="Hyderabad, India",
        work_mode=WorkMode.onsite,
        must_mention=(r"(?-i:\bSURE\b)|summer undergraduate research", r"hyderabad|iith"),
        usual_month=3,
    ),
    SourceKind.srip: Program(
        organisation="IIT Gandhinagar",
        role="SRIP summer research internship",
        type=OpeningType.research,
        location="Gandhinagar, India",
        work_mode=WorkMode.onsite,
        must_mention=(r"\bsrip\b|summer research internship", r"gandhinagar|iitgn"),
        usual_month=3,
    ),
}


def _pages(reading: Reading) -> list[str]:
    """The source's address, then any others in its "more_pages" setting."""
    more = reading.config.get("more_pages")
    more = [link for link in map(web_link, more) if link] if isinstance(more, list) else []
    return list(dict.fromkeys([reading.url, *more]))


def _read_pages(reading: Reading, must_mention: tuple[str, ...]) -> dict[str, list[str]]:
    pages = {url: page_lines(reading.client.get_text(url)) for url in _pages(reading)}
    everything = "\n".join(line for lines in pages.values() for line in lines)
    if not all(re.search(pattern, everything, re.I) for pattern in must_mention):
        raise ReadFailed("The page no longer looks like this program's page")
    return pages


def read_program(reading: Reading, kind: SourceKind) -> Found:
    program = PROGRAMS[kind]
    pages = _read_pages(reading, program.must_mention)
    window, dates_url = Window(), None
    for url, lines in pages.items():
        found = find_window(
            lines,
            about=program.about,
            not_about=program.not_about,
            labels_follow=program.labels_follow,
        )
        in_season = all(d.month in program.months for d in (found.opens, found.closes) if d)
        if found and in_season and _newer(found, window):
            window, dates_url = found, url
    status, expected = _status(window, reading.today)
    text = "\n".join(_eligibility_lines(pages))
    draft = OpeningDraft(
        external_id=f"{kind}-{_round(program, window, status, expected, reading.today)}",
        type=program.type,
        organisation=program.organisation,
        role=program.role,
        official_url=reading.url,
        source_url=reading.url,
        is_official=True,
        status=status,
        role_category=program.category,
        location=program.location,
        work_mode=program.work_mode,
        eligibility_text=text[:1000],
        opening_date=window.opens,
        deadline=window.closes,
        dates_expected=expected,
        dates_source_url=dates_url,
    )
    if kind == SourceKind.surge:
        _surge_rules(draft, pages)
    note = "" if window else "The page gives no application dates"
    return Found([draft], complete=True, note=note)


def _newer(found: Window, best: Window) -> bool:
    def rank(window: Window) -> tuple[int, int]:
        dates = [d for d in (window.opens, window.closes) if d]
        return (max(d.year for d in dates), len(dates)) if dates else (0, 0)

    return rank(found) > rank(best)


def _status(window: Window, today: date) -> tuple[OpeningStatus, bool]:
    """The status, and whether the dates are an earlier round's."""
    if window.opens and window.opens > today:
        return OpeningStatus.upcoming, False
    if window.closes:
        if window.closes >= today:
            return OpeningStatus.open, False
        if window.closes >= today - SHOW_CLOSED:
            return OpeningStatus.closed, False
        return OpeningStatus.upcoming, True
    if window.opens:
        is_open = window.opens >= today - ASSUME_OPEN
        return (OpeningStatus.open, False) if is_open else (OpeningStatus.upcoming, True)
    return OpeningStatus.upcoming, False


def _round(
    program: Program, window: Window, status: OpeningStatus, expected: bool, today: date
) -> int:
    """The year of the round this row is about, so each year's round is its own opening."""
    if window and not expected:
        return (window.closes or window.opens).year
    last_month_over = today.month > program.usual_month + 1
    year = today.year + 1 if last_month_over else today.year
    known = window.closes or window.opens
    return max(year, known.year + 1) if known and known.year >= year else year


def _eligibility_lines(pages: dict[str, list[str]]) -> list[str]:
    """What the page says after the word "eligibility", as it says it."""
    for lines in pages.values():
        for index, line in enumerate(lines):
            if not re.search(r"\b(?:eligib(?:le|ility)|who can apply)\b", line, re.I):
                continue
            if len(line) > 60:
                return [plain(line, 600)]
            after = [plain(text) for text in lines[index + 1 : index + 5]]
            if any(len(text) > 25 for text in after):
                return after
    return []


_SEMESTERS = {"III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8}


def _surge_rules(draft: OpeningDraft, pages: dict[str, list[str]]) -> None:
    """Semester and CPI for students of other colleges, only where the page states them."""
    section: list[str] = []
    inside = False
    for line in (line for lines in pages.values() for line in lines):
        if re.search(r"\bnon[- ]?(?:iitk|iit kanpur)\b", line, re.I):
            inside = True
        elif re.search(r"\biitk (?:ug )?students\b|\b(?:nepal|bhutan|saarc)\b", line, re.I):
            inside = False
        if inside:
            section.append(line)
    rules = []
    for line in section:
        if not draft.eligible_semesters and re.search(r"\bB\.? ?Tech\b", line, re.I):
            listed = re.search(r"\b([IVX]+(?:\s*(?:/|,|or|and)\s*[IVX]+)*)\s*[Ss]em", line)
            names = re.findall(r"[IVX]+", listed[1]) if listed else []
            numbers = [_SEMESTERS.get(name) for name in names]
            if numbers and all(numbers):
                draft.eligible_semesters = sorted(set(numbers))
                rules.append(line)
        lowest = re.search(r"\bCPI\s*(?::|of|>=|≥|-)?\s*(\d(?:\.\d+)?)\b(?!\s*%)", line, re.I)
        if draft.min_cpi is None and lowest and 0 < float(lowest[1]) <= 10:
            draft.min_cpi = float(lowest[1])
            rules.append(line)
    if rules:
        draft.eligibility_text = "\n".join(plain(rule) for rule in dict.fromkeys(rules))


_LFX_TERM = re.compile(
    r"\(?\b(spring|summer|fall)\b\)?.{0,20}\bmentorships available\b[^:]{0,40}:\s*"
    r"((?:early|mid|late)[- ](?:january|february|march|april|may|june|july|august|september|"
    r"october|november|december))",
    re.I,
)


def read_lfx(reading: Reading) -> Found:
    """The program's three terms.

    The list of mentorships loads by script from an address that LFX does not document, so it is
    not read. The page states each term's start only roughly, which is shown as text, not a date.
    """
    pages = _read_pages(reading, (r"\blfx\b", r"mentorship", r"mentee"))
    found: dict[str, str] = {}
    for line in (line for lines in pages.values() for line in lines):
        for term, when in _LFX_TERM.findall(line):
            found.setdefault(term.lower(), when)
    drafts = [_lfx_draft(reading.url, term, when) for term, when in found.items()]
    note = "" if drafts else "The page no longer says when each term opens"
    return Found(drafts or [_lfx_draft(reading.url, "", "")], complete=True, note=note)


def _lfx_draft(url: str, term: str, when: str) -> OpeningDraft:
    return OpeningDraft(
        external_id=f"lfx-{term}" if term else "lfx",
        type=OpeningType.fellowship,
        organisation="LFX Mentorship",
        role=f"Open-source mentorship, {term} term" if term else "Open-source mentorship",
        official_url=url,
        source_url=url,
        is_official=True,
        status=OpeningStatus.upcoming,
        role_category=RoleCategory.software,
        location="Remote",
        work_mode=WorkMode.remote,
        eligibility_text=f"The program says mentorships appear in {when}." if when else "",
    )
