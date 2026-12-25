"""Writes the morning email. Every value from a site is data: one line, escaped, never trusted."""

from dataclasses import dataclass, field
from datetime import date
from html import escape
from urllib.parse import urlsplit

from app.models import Opening, Profile

NEW_SHOWN = 15
CLOSING_SHOWN = 15
SAVED_SHOWN = 30
_LONGEST_VALUE = 200


@dataclass(slots=True)
class Item:
    title: str
    link: str = ""
    details: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Group:
    heading: str
    items: list[Item]
    shown: int


def one_line(value: str) -> str:
    """Site text on a single line, so it cannot pose as another part of the email."""
    text = " ".join("".join(c if c.isprintable() else " " for c in value).split())
    return text if len(text) <= _LONGEST_VALUE else text[: _LONGEST_VALUE - 1].rstrip() + "…"


def web_link(value: str) -> str:
    """The link if it is a plain web address, otherwise nothing."""
    if not value.isprintable() or any(c in value for c in " <>\"'\\"):
        return ""
    try:
        parts = urlsplit(value)
        usable = parts.scheme in ("http", "https") and parts.hostname and "@" not in parts.netloc
    except ValueError:
        return ""
    return value if usable else ""


def format_day(day: date) -> str:
    return f"{day.day} {day:%b %Y}"


def deadline_text(day: date, expected: bool) -> str:
    return f"Deadline {format_day(day)}" + (
        " (Expected, from last year's dates)" if expected else ""
    )


def heading_of(organisation: str, role: str) -> str:
    return " at ".join(part for part in (one_line(role), one_line(organisation)) if part)


def eligibility_is_unclear(opening: Opening, profile: Profile | None) -> bool:
    """Whether an opening chosen for this person was kept only because nobody can tell.

    Ones they clearly cannot apply to never get here. What remains is unclear when the opening
    states no rule, or states one the profile has no answer for.
    """
    rules = (
        (opening.eligible_batches, profile and profile.batch_year),
        (opening.eligible_branches, profile and profile.branch),
        (opening.eligible_semesters, profile and profile.semester),
        (opening.min_cpi, profile and profile.cpi),
    )
    stated = [answer for rule, answer in rules if rule not in (None, [])]
    return not stated or any(answer in (None, "") for answer in stated)


def opening_item(opening: Opening, profile: Profile | None, *, is_new: bool = False) -> Item:
    details = [one_line(opening.location)] if opening.location.strip() else []
    if opening.deadline:
        details.append(deadline_text(opening.deadline, opening.dates_expected))
    elif opening.dates_expected:
        details.append("Expected")
    if opening.is_unpaid:
        details.append("Unpaid")
    if eligibility_is_unclear(opening, profile):
        details.append("Eligibility unclear, check the page")
    if is_new:
        details.append("New")
    return Item(
        heading_of(opening.organisation, opening.role), web_link(opening.official_url), details
    )


def _more(group: Group) -> str:
    hidden = len(group.items) - group.shown
    return f"and {hidden} more in the app" if hidden > 0 else ""


def as_text(app_name: str, groups: list[Group]) -> str:
    lines: list[str] = []
    for group in groups:
        lines += [group.heading, ""]
        for item in group.items[: group.shown]:
            lines.append(f"- {item.title}")
            if item.details:
                lines.append(f"  {'. '.join(item.details)}")
            if item.link:
                lines.append(f"  {item.link}")
        if _more(group):
            lines.append(_more(group))
        lines.append("")
    return "\n".join([*lines, "--", _footer(app_name), ""])


def as_html(app_name: str, groups: list[Group]) -> str:
    parts: list[str] = []
    for group in groups:
        parts.append(f"<h2 style='font-size:18px'>{escape(group.heading)}</h2><ul>")
        for item in group.items[: group.shown]:
            title = escape(item.title)
            if item.link:
                title = f'<a href="{escape(item.link)}">{title}</a>'
            details = f"<br>{escape('. '.join(item.details))}" if item.details else ""
            parts.append(f"<li style='margin-bottom:8px'>{title}{details}</li>")
        parts.append("</ul>")
        if _more(group):
            parts.append(f"<p>{escape(_more(group))}</p>")
    return (
        '<!doctype html><html lang="en"><body style="font-family:sans-serif;line-height:1.5">'
        f"{''.join(parts)}<hr><p>{escape(_footer(app_name))}</p></body></html>"
    )


def _footer(app_name: str) -> str:
    return (
        f"You get this because the morning email is on in {app_name}. "
        "To stop it, open Settings in the app and turn it off."
    )
