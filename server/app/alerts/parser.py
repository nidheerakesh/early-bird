"""Finds openings in an alert email.

Sites change how their emails look, so nothing here depends on class names. An opening is a link
that ``links`` recognises, its title is the linked text, and the organisation and place are the
lines right after it. What cannot be told apart is left out rather than guessed.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from email.message import Message

from bs4 import BeautifulSoup, Tag
from bs4.element import NavigableString, PageElement

from app.alerts.links import OpeningLink, recognise
from app.enums import EVENT_TYPES, WorkMode
from app.openings import classify
from app.openings.drafts import OpeningDraft

MOST_OPENINGS = 100
_LONGEST_PART = 1024 * 1024
_MOST_PARTS = 30
_MOST_LINKS = 2000
_LONGEST_TITLE = 150
_LONGEST_LINE = 400
_LINES_AFTER = 6

_BLOCKS = frozenset(
    (
        "address article aside blockquote body br center dd div dl dt footer h1 h2 h3 h4 h5 h6 "
        "header hr li main ol p pre section table tbody td tfoot th thead tr ul"
    ).split()
)
_NOT_SHOWN = frozenset(["head", "noscript", "script", "style", "template", "title"])
_HIDDEN_STYLE = re.compile(
    r"display:none|visibility:hidden|mso-hide:all|"
    r"(opacity|font-size|max-height):0(?![.\d]*[1-9])"
)
_LINK_IN_TEXT = re.compile(r"https?://[^\s<>\"']+", re.I)

# Buttons and labels around an opening. Each pattern must cover the whole line.
_NOISE = re.compile(
    r"(easy |quick )?apply( now| here| today| on .{1,30}| by .{1,30})?|"
    r"(register|participate|enter|join|save|share|details|more)( now| here| job| hackathon)?|"
    r"(view|see|show|open|check|check out|know|read|learn|explore|browse|find)( \w+){0,3} "
    r"(jobs?|details?|more|all|internships?|hackathons?|competitions?|posts?|listings?|now|here|"
    r"openings?|opportunit(y|ies)|roles?)|"
    r"(view|similar jobs|new|featured|premium|promoted|verified|just now|today|yesterday)|"
    r"(a |an |\d+\+? ?)?(few )?(min(ute)?|hour|hr|day|week|month)s?( ago| left| to go)?|"
    r"(actively|urgently) (recruiting|hiring)|be (an early|among|one of).*|early applicant|"
    r"fast growing|top applicant|unpaid|"
    r"\d[\d,+]* (connections?|(school |company )?alum\w*|applicants?|applied|participants?|"
    r"registered|openings?|vacanc\w+)\b.*|"
    r"(posted|published|starts?|ends?|closes|deadline|last date|duration|stipend|salary|ctc|"
    r"experience|skills?|prizes?|prize pool)( ?:.*| (by|on|in|date)\b.*|\W*\d.*)?|"
    r"\d+ ?(-|–|to) ?\d+ ?(yrs?|years?|months?|weeks?)\b.*|"
    r"(up ?to )?[\W\d]*(₹|inr\b|rs\.? ?\d|[$€£] ?\d|(lpa|lacs?|lakhs?)\b).*|"
    r"[\W\d]+k? ?(/|per|a) ?(month|week|year|annum)\b.*|.*\bnot disclosed\b.*|"
    r"[\W\d]+(reviews?|ratings?)\W*",
    re.I,
)
# The words around the list of openings: never a title, and the end of an opening's lines.
_AROUND = re.compile(
    r"(hi|hello|hey|dear)( [\w.]+){0,3} ?[,!]|(hi|hello|hey|dear)|"
    r"(your|new|top|more|latest|recommended|similar|other|these|\d{1,3}\+?)\b.*"
    r"\b(jobs|alerts?|internships|opportunities|hackathons|matches|recommendations?|for you)\b"
    r"(?! *(at|in) ).*|"
    r"(jobs?|internships?|hackathons?|opportunities) (for|matching|you|based|similar)\b.*|"
    r".*\b(unsubscribe|privacy policy|job alerts?|email preferences|all rights reserved)\b.*|"
    r"(manage|edit|update|change|turn off) .*|"
    r"(you|you're|this (email|message)|we|if you|because you) .*|©.*|.*\?",
    re.I,
)
_PLACE_WORDS = re.compile(
    r"\b(on-?site|in[- ]office|hybrid|remote|online|work from home|wfh|anywhere|india|new|greater|"
    r"metropolitan|region|area|areas|all|city|district|north|south|east|west|central|urban|"
    r"multiple|locations?|and|andhra|arunachal|pradesh|assam|bihar|chhattisgarh|goa|gujarat|"
    r"haryana|himachal|jharkhand|karnataka|kerala|madhya|maharashtra|manipur|meghalaya|mizoram|"
    r"nagaland|odisha|punjab|rajasthan|sikkim|tamil|nadu|telangana|tripura|uttar|uttarakhand|"
    r"bengal|puducherry|bengaluru|bangalore|hyderabad|secunderabad|pune|chennai|mumbai|navi|thane|"
    r"delhi|ncr|gurgaon|gurugram|noida|faridabad|ghaziabad|kolkata|kochi|kottayam|trivandrum|"
    r"thiruvananthapuram|kozhikode|ahmedabad|gandhinagar|vadodara|surat|jaipur|indore|bhopal|"
    r"nagpur|nashik|coimbatore|madurai|chandigarh|mohali|bhubaneswar|kanpur|lucknow|varanasi|"
    r"roorkee|dehradun|patna|ranchi|guwahati|mangalore|mangaluru|mysuru|mysore|visakhapatnam|"
    r"vijayawada|warangal)\b",
    re.I,
)
_SEPARATOR = re.compile(r"\s*[·•|]\s*|\s+[–—-]\s+|,\s+")
_STRONG_SEPARATOR = re.compile(r"\s*[·•|]\s*")
_RATING = re.compile(r"\s+\d(\.\d)?\s*★?\s*\(?[\d,.k+]*\s*(reviews?|ratings?)?\)?$", re.I)
_NAMED_ORGANISER = re.compile(
    r"(?i:(?:hosted|organi[sz]ed|posted|presented) by):? (.+)|(?:by|at) (.+)"
)


@dataclass(slots=True)
class Parsed:
    drafts: list[OpeningDraft]
    unclear: int = 0  # Links to openings whose title or organisation could not be read


def read_openings(message: Message, sender_domain: str) -> Parsed:
    """Openings in the HTML part, or in the plain text when the HTML has none."""
    html, text = _bodies(message)
    parsed = _from_html(html, sender_domain) if html else Parsed([])
    if not parsed.drafts and text:
        from_text = _from_text(text, sender_domain)
        if from_text.drafts or not parsed.unclear:
            return from_text
    return parsed


def plain_text(message: Message) -> str:
    """The readable text of an email, whichever part it is in."""
    html, text = _bodies(message)
    if text or not html:
        return text
    return "\n".join(line for line, _ in _lines(BeautifulSoup(html, "html.parser"), {}))


def _bodies(message: Message) -> tuple[str, str]:
    html = text = ""
    for count, part in enumerate(message.walk()):
        if count >= _MOST_PARTS:
            break
        if part.is_multipart() or part.get_content_disposition() == "attachment":
            continue
        kind = part.get_content_type()
        if kind == "text/html" and not html:
            html = _decode(part)
        elif kind == "text/plain" and not text:
            text = _decode(part)
    return html, text


def _decode(part: Message) -> str:
    data = (part.get_payload(decode=True) or b"")[:_LONGEST_PART]
    try:
        return data.decode(part.get_content_charset() or "utf-8", "replace")
    except LookupError:
        return data.decode("utf-8", "replace")


def _tidy(text: str) -> str:
    """One line of plain characters. Drops invisible ones used to hide or reorder text."""
    text = "".join(c if c.isprintable() else (" " if c.isspace() else "") for c in text)
    return " ".join(text.split())[:_LONGEST_LINE]


# --- HTML -------------------------------------------------------------------


def _from_html(html: str, sender_domain: str) -> Parsed:
    soup = BeautifulSoup(html, "html.parser")
    linked: dict[int, OpeningLink] = {}
    anchors: dict[OpeningLink, Tag] = {}
    for anchor in soup.find_all("a", href=True, limit=_MOST_LINKS):
        found = recognise(str(anchor["href"]), sender_domain)
        if found and (found in anchors or len(anchors) < MOST_OPENINGS):
            linked[id(anchor)] = found
            anchors.setdefault(found, anchor)

    lines = list(_lines(soup, linked))
    drafts: dict[OpeningLink, OpeningDraft] = {}
    tried: set[OpeningLink] = set()
    for index, (text, found) in enumerate(lines):
        if found is None or found in tried or not _can_be_title(text):
            continue
        # Only the first usable line. The next one in the same link is the organisation.
        tried.add(found)
        if draft := _draft(found, text, _following(lines, index)):
            drafts[found] = draft
    # Without a usable title in the link, usually only a button is linked. Read around it.
    for found, anchor in anchors.items():
        if found in tried:
            continue
        card = _card_around(anchor, found, linked)
        titles = [i for i, line in enumerate(card) if _can_be_title(line)]
        if titles and (draft := _draft(found, card[titles[0]], card[titles[0] + 1 :])):
            drafts[found] = draft
    return Parsed(list(drafts.values()), len(anchors) - len(drafts))


def _lines(root: Tag, linked: dict[int, OpeningLink]) -> Iterator[tuple[str, OpeningLink | None]]:
    """Text as a reader sees it, one line at a time, with the opening each line links to.

    A loop, not recursion, because broken emails can nest thousands of elements.
    """
    words: list[str] = []
    linked_to: OpeningLink | None = None
    # What is still to read, last first, each with the opening it is linked to. None ends a line.
    waiting: list[tuple[PageElement | None, OpeningLink | None]] = [(None, None), (root, None)]
    while waiting:
        node, found = waiting.pop()
        if node is None:
            if line := _tidy("".join(words)):
                yield line, linked_to
            words, linked_to = [], None
        elif type(node) is NavigableString:  # Not its subclasses, such as comments
            words.append(node)
            linked_to = linked_to or found
        elif isinstance(node, Tag) and not _is_hidden(node):
            own = linked.get(id(node))
            children = [(child, own or found) for child in reversed(node.contents)]
            # Text beside a link is its own line, so a title never swallows what follows it.
            if own or node.name in _BLOCKS:
                children = [(None, None), *children, (None, None)]
            waiting.extend(children)


def _is_hidden(tag: Tag) -> bool:
    if tag.name in _NOT_SHOWN or tag.has_attr("hidden"):
        return True
    style = re.sub(r"\s", "", str(tag.get("style", "")).lower())
    return bool(style and _HIDDEN_STYLE.search(style))


def _following(lines: list[tuple[str, OpeningLink | None]], index: int) -> list[str]:
    title, own = lines[index]
    after = []
    for text, found in lines[index + 1 : index + 1 + 2 * _LINES_AFTER]:
        if found is not None and found != own:
            break
        if text != title:
            after.append(text)
    return after


def _card_around(anchor: Tag, own: OpeningLink, linked: dict[int, OpeningLink]) -> list[str]:
    """The lines of the smallest box around a button that holds enough to describe one opening."""
    for depth, box in enumerate(anchor.parents):
        if depth > 12:
            break
        lines = []
        for text, found in _lines(box, linked):
            if found is not None and found != own:
                return []
            lines.append(text)
            if len(lines) > 2 * _LINES_AFTER:
                return []
        if sum(not _NOISE.fullmatch(line) for line in lines) >= 2:
            return lines
    return []


# --- Plain text -------------------------------------------------------------


def _from_text(text: str, sender_domain: str) -> Parsed:
    """In plain text the lines describing an opening come right before its link."""
    drafts: dict[str, OpeningDraft] = {}
    unclear: set[str] = set()
    block: list[str] = []
    ended = False
    for raw in text.splitlines():
        links = _LINK_IN_TEXT.findall(raw)
        line = _tidy(_LINK_IN_TEXT.sub(" ", raw)).strip(" :<>[]")
        if not links:
            if not re.search(r"\w", line):
                ended = True
                continue
            block = [line] if ended else [*block, line]
            ended = False
            continue
        found = next(filter(None, (recognise(link, sender_domain) for link in links)), None)
        if found and found.url not in drafts and len(drafts) < MOST_OPENINGS:
            if _can_be_title(line):
                block.append(line)
            titles = [i for i, candidate in enumerate(block) if _can_be_title(candidate)]
            short = len(block) <= 2 * _LINES_AFTER
            draft = (
                _draft(found, block[titles[0]], block[titles[0] + 1 :])
                if titles and short
                else None
            )
            if draft:
                drafts[found.url] = draft
            else:
                unclear.add(found.url)
        block, ended = [], False
    return Parsed(list(drafts.values()), len(unclear - drafts.keys()))


# --- One opening ------------------------------------------------------------


def _can_be_title(line: str) -> bool:
    return (
        2 <= len(line) <= _LONGEST_TITLE
        and re.search(r"[^\W\d_]{2}", line) is not None
        and not _NOISE.fullmatch(line)
        and not _AROUND.fullmatch(line)
        and not _LINK_IN_TEXT.search(line)
    )


def _is_place(line: str) -> bool:
    """True when the line is nothing but a place or a way of working."""
    return bool(_PLACE_WORDS.search(line)) and not re.search(r"\w", _PLACE_WORDS.sub("", line))


def _draft(found: OpeningLink, title: str, after: list[str]) -> OpeningDraft | None:
    is_event = found.type in EVENT_TYPES
    details: list[str] = []
    for line in after[:_LINES_AFTER]:
        if _AROUND.fullmatch(line):
            break
        line = _RATING.sub("", line)
        if (
            len(line) <= _LONGEST_TITLE
            and re.search(r"[^\W\d_]", line)
            and not _NOISE.fullmatch(line)
        ):
            details.append(line)
    organisation, location = _who_and_where(found, details)
    if not organisation and not is_event and " at " in title:
        title, organisation = (part.strip() for part in title.rsplit(" at ", 1))
    # An event is still worth showing without its organiser. A job without an employer is not
    # clearly a job, and two of them could be taken for the same one.
    if not title or (not organisation and not is_event):
        return None
    mode = classify.work_mode(location, title)
    if mode == WorkMode.unknown and re.search(r"\bonline\b", location, re.I):
        mode = WorkMode.remote
    elif mode == WorkMode.unknown and re.search(r"\bon-?site\b", location, re.I):
        mode = WorkMode.onsite
    return OpeningDraft(
        external_id=found.external_id,
        type=found.type or classify.job_type(title),
        organisation=organisation,
        role=title,
        official_url=found.url,
        source_url=found.url,
        role_category=classify.role_category(title),
        location=location,
        work_mode=mode,
    )


def _who_and_where(found: OpeningLink, details: list[str]) -> tuple[str, str]:
    if not details or _is_place(details[0]):
        return "", details[0] if details else ""
    first, *rest = details
    place = next((line for line in rest if _is_place(line) or _ends_in_place(line)), "")
    named = _NAMED_ORGANISER.fullmatch(first)
    if named:
        first = named[1] or named[2]
    elif found.site == "devpost":
        # The line after the title is a slogan, not the organiser.
        return "", first if _ends_in_place(first) else place
    first, *beside = filter(None, _STRONG_SEPARATOR.split(first))
    if beside:
        # LinkedIn always writes "company · place". Elsewhere the second part could be anything.
        known = found.site == "linkedin"
        place = next((part for part in beside if known or _is_place(part)), place)
        return first, place
    for separator in _SEPARATOR.finditer(first):
        if _is_place(first[separator.end() :]):
            return first[: separator.start()], first[separator.end() :]
    if not place and found.site == "linkedin" and rest:
        place = rest[0]  # LinkedIn's order is title, company, place
    return first, place


def _ends_in_place(line: str) -> bool:
    """A town this file does not know, followed by a state or country it does."""
    town, _, state = line.rpartition(", ")
    return bool(town) and _is_place(state)
