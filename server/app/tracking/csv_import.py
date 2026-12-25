"""Applications from a spreadsheet saved as CSV."""

import csv
import hashlib
import io
import json
import re
from dataclasses import asdict, dataclass
from datetime import date
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import clock
from app import schemas as s
from app.enums import EVENT_STATUSES, JOB_STATUSES, ApplicationKind, ApplicationStatus, EventOrigin
from app.models import Application
from app.tracking.links import link_key
from app.tracking.service import LABELS, clean_line, lock_user, new_application, status_problem

MAX_BYTES = 1024 * 1024
MAX_ROWS = 2000

COLUMNS = ("organisation", "role", "kind", "link", "status", "applied_on", "deadline", "notes")
# Rows whose organisation starts like this are the template's own and are never imported.
EXAMPLE = "(Example)"
_EXAMPLE_ROWS = (
    (
        f"{EXAMPLE} Lakeview Robotics",
        "Software intern",
        "job",
        "https://jobs.example/software-intern",
        "Applied",
        "2027-01-15",
        "2027-01-31",
        "Delete the example rows or leave them. They are not imported.",
    ),
    (
        f"{EXAMPLE} Campus Code Club",
        "Spring hackathon",
        "event",
        "https://hackathon.example/spring",
        "Registered",
        "2027-02-01",
        "2027-02-10",
        "Dates can also be written as 10/02/2027.",
    ),
)

_HEADINGS = {
    "organisation": "organization organisationname organizationname company companyname employer "
    "organiser organizer",
    "role": "roletitle rolename position job jobtitle title",
    "kind": "type",
    "link": "url website weblink joblink applicationlink officiallink",
    "status": "stage currentstatus applicationstatus",
    "applied_on": "applied applieddate dateapplied applicationdate registeredon",
    "deadline": "deadlinedate lastdate closingdate duedate applyby",
    "notes": "note comment comments remarks",
}
_COLUMN_FOR = {
    alias: column
    for column, aliases in _HEADINGS.items()
    for alias in (column.replace("_", ""), *aliases.split())
}

_KINDS = {
    word: kind
    for kind, words in {
        ApplicationKind.job: "job internship intern research fellowship",
        ApplicationKind.event: "event hackathon competition contest",
    }.items()
    for word in words.split()
}
_EVENT_ONLY = frozenset(EVENT_STATUSES) - frozenset(JOB_STATUSES)

_YEAR_FIRST = re.compile(r"([0-9]{4})-([0-9]{1,2})-([0-9]{1,2})")
# India's order. Spreadsheets set to India save dates with hyphens, so both marks are read.
_DAY_FIRST = re.compile(r"([0-9]{1,2})([/-])([0-9]{1,2})\2([0-9]{4})")


@dataclass(frozen=True, slots=True)
class Row:
    organisation: str
    role: str
    kind: str
    link: str
    status: str
    applied_on: date | None
    deadline: date | None
    notes: str

    def import_key(self) -> str:
        """A fingerprint that ignores letter case, spacing and how the link is written."""
        values = {
            name: " ".join(value.split()).casefold() if isinstance(value, str) else value
            for name, value in asdict(self).items()
        }
        values["link"] = link_key(self.link)
        text = json.dumps(values, sort_keys=True, default=str)
        return hashlib.sha256(text.encode()).hexdigest()


def template() -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    writer.writerows(_EXAMPLE_ROWS)
    # Excel reads the file as UTF-8 only when it starts with this mark.
    return out.getvalue().encode("utf-8-sig")


def import_file(session: Session, user_id: UUID, content: bytes) -> s.ImportResult:
    rows, problems = _read(content)
    lock_user(session, user_id)
    tracked = session.execute(
        select(
            Application.organisation, Application.role, Application.link, Application.import_key
        ).where(Application.user_id == user_id)
    ).all()
    known_keys = {key for *_, key in tracked if key}
    known = {_same(organisation, role, link) for organisation, role, link, _ in tracked}

    at = clock.now()
    added = already_there = 0
    for row in rows:
        key = row.import_key()
        # Rows are compared with the list as it was, not with each other: two rows for the same
        # role with other dates or notes are two applications.
        if key in known_keys or _same(row.organisation, row.role, row.link) in known:
            already_there += 1
            continue
        known_keys.add(key)
        session.add(
            new_application(
                user_id,
                EventOrigin.csv,
                at,
                # The file is about the past, so a missing applied date stays missing.
                default_applied_on=False,
                import_key=key,
                **asdict(row),
            )
        )
        added += 1
    session.flush()
    return s.ImportResult(added=added, already_there=already_there, problems=problems)


def _same(organisation: str, role: str, link: str) -> tuple[str, str, str]:
    return clean_line(organisation).casefold(), clean_line(role).casefold(), link_key(link)


# --- Reading the file --------------------------------------------------------


def _read(content: bytes) -> tuple[list[Row], list[s.ImportProblem]]:
    if len(content) > MAX_BYTES:
        raise HTTPException(413, "This file is larger than 1 MB. Split it and import each part.")
    try:
        text = content.decode("utf-8-sig").replace("\x00", "")
    except UnicodeDecodeError:
        raise HTTPException(
            422,
            "This file could not be read. In your spreadsheet, save it as CSV UTF-8 and try again.",
        ) from None
    if not text.strip():
        raise HTTPException(422, "This file is empty.")

    # Spreadsheets set to some languages save CSV with semicolons.
    readings = [_records(text, delimiter) for delimiter in ",;"]
    records, broken = max(readings, key=lambda reading: len(_columns(_heading(reading[0]))))
    heading = _heading(records)
    columns = _columns(heading)
    if not {"organisation", "role"} <= columns.keys():
        raise HTTPException(
            422,
            "The first row must name the columns, with at least organisation and role. "
            "Start from the template.",
        )

    named = [_COLUMN_FOR.get(_plain(cell)) for cell in heading]
    for column in columns:
        if named.count(column) > 1:
            raise HTTPException(
                422, f'Two columns are both read as "{column}". Rename or remove one of them.'
            )

    start = next(iter(records))
    waiting = {
        number: {name: cells[at].strip() for name, at in columns.items() if at < len(cells)}
        for number, cells in records.items()
        if number != start
    }
    waiting = {
        number: cells
        for number, cells in waiting.items()
        if any(cells.values())
        and not cells.get("organisation", "").casefold().startswith(EXAMPLE.casefold())
    }
    if len(waiting) + len(broken) > MAX_ROWS:
        raise HTTPException(
            422, f"This file has more than {MAX_ROWS:,} rows. Split it and import each part."
        )

    rows = []
    problems = [
        s.ImportProblem(
            row=number,
            message="A quotation mark in this row is not closed or is in the wrong place.",
        )
        for number in broken
    ]
    for number, cells in waiting.items():
        try:
            rows.append(_row(cells))
        except ValueError as error:
            problems.append(s.ImportProblem(row=number, message=str(error)))
    problems.sort(key=lambda problem: problem.row)
    return rows, problems


def _records(text: str, delimiter: str) -> tuple[dict[int, list[str]], list[int]]:
    """Filled rows by their number in a spreadsheet, and the numbers of unreadable ones."""
    records, broken = {}, []
    # strict: otherwise an unclosed quotation mark swallows the rows after it without a word.
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    number = 0
    while True:
        number += 1
        try:
            cells = next(reader)
        except StopIteration:
            return records, broken
        except csv.Error:
            broken.append(number)
            continue
        if any(cell.strip() for cell in cells):
            records[number] = cells


def _heading(records: dict[int, list[str]]) -> list[str]:
    return next(iter(records.values()), [])


def _plain(cell: str) -> str:
    return re.sub(r"[\W_]", "", cell.casefold())


def _columns(heading: list[str]) -> dict[str, int]:
    columns = {}
    for index, cell in enumerate(heading):
        if column := _COLUMN_FOR.get(_plain(cell)):
            columns.setdefault(column, index)
    return columns


def _row(cells: dict[str, str]) -> Row:
    """One application, or a ValueError with a sentence for the user.

    Text stays exactly as typed, also when it begins with = + - or @. Nothing here writes a
    spreadsheet from it. Anything that ever does must escape those.
    """
    applied_on = _date(cells.get("applied_on", ""), "applied date")
    deadline = _date(cells.get("deadline", ""), "deadline")
    kind, status = _kind_and_status(
        cells.get("kind", ""), cells.get("status", ""), applied_on is not None
    )
    link = cells.get("link", "")
    if link and not re.match(r"https?://[^\s/]", link, re.I):
        raise ValueError("Write the link in full, starting with https://")
    if len(link) > 2000:
        raise ValueError("The link is too long.")
    notes = cells.get("notes", "")
    if len(notes) > 5000:
        raise ValueError("The notes are longer than 5,000 characters.")
    return Row(
        organisation=_name(cells, "organisation"),
        role=_name(cells, "role"),
        kind=kind,
        link=link,
        status=status,
        applied_on=applied_on,
        deadline=deadline,
        notes=notes,
    )


def _name(cells: dict[str, str], column: str) -> str:
    value = clean_line(cells.get(column, ""))
    if not value:
        raise ValueError(f"The {column} is missing.")
    if len(value) > 200:
        raise ValueError(f"The {column} is longer than 200 characters.")
    return value


def _kind_and_status(
    kind_text: str, status_text: str, has_applied_date: bool
) -> tuple[ApplicationKind, ApplicationStatus]:
    status = None
    if status_text:
        code = re.sub(r"[\W_]+", "_", status_text.casefold()).strip("_")
        if code not in LABELS:
            raise ValueError(
                f'"{_short(status_text)}" is not a status. Use one of: '
                f"{', '.join(LABELS.values())}."
            )
        status = ApplicationStatus(code)
    if kind_text:
        kind = _KINDS.get(_plain(kind_text))
        if kind is None:
            raise ValueError(f'"{_short(kind_text)}" is not a kind. Use job or event.')
    else:
        # With no kind given, a stage that only hackathons and competitions have settles it.
        kind = ApplicationKind.event if status in _EVENT_ONLY else ApplicationKind.job
    if status is None:
        # An applied date with no status still says the form was sent.
        sent = (
            ApplicationStatus.registered
            if kind == ApplicationKind.event
            else ApplicationStatus.applied
        )
        status = sent if has_applied_date else ApplicationStatus.saved
    if problem := status_problem(kind, status):
        raise ValueError(problem)
    return kind, status


def _date(text: str, what: str) -> date | None:
    if not text:
        return None
    try:
        if found := _YEAR_FIRST.fullmatch(text):
            return date(int(found[1]), int(found[2]), int(found[3]))
        if found := _DAY_FIRST.fullmatch(text):
            return date(int(found[4]), int(found[3]), int(found[1]))
    except ValueError:
        pass
    raise ValueError(
        f'The {what} "{_short(text)}" is not a date this can read. '
        "Write it as 2027-03-31 or 31/03/2027."
    )


def _short(text: str) -> str:
    return text if len(text) <= 40 else f"{text[:40]}..."
