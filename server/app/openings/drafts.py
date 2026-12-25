"""What a source reader or the alert mailbox hands over for saving."""

from dataclasses import dataclass, field
from datetime import date

from app.enums import OpeningStatus, OpeningType, RoleCategory, WorkMode


@dataclass(slots=True)
class OpeningDraft:
    """One opening as read from one place. Leave unknown fields at their defaults.

    Never guess: a date needs ``dates_source_url``, and eligibility that the page does not
    state stays empty.
    """

    external_id: str  # Stable id within the source: a job id, or the link when there is none
    type: OpeningType
    organisation: str
    role: str
    official_url: str
    source_url: str  # Where this source shows it. Often the same as official_url.
    is_official: bool = False  # True when the link is the employer's or organiser's own page
    status: OpeningStatus = OpeningStatus.open
    role_category: RoleCategory = RoleCategory.other
    location: str = ""
    work_mode: WorkMode = WorkMode.unknown
    eligibility_text: str = ""
    eligible_batches: list[int] = field(default_factory=list)
    eligible_branches: list[str] = field(default_factory=list)
    eligible_semesters: list[int] = field(default_factory=list)
    min_cpi: float | None = None
    opening_date: date | None = None
    deadline: date | None = None
    dates_expected: bool = False
    dates_source_url: str | None = None
    stipend: str = ""
    is_unpaid: bool = False
    team_size_min: int | None = None
    team_size_max: int | None = None
    prize: str = ""
    event_start: date | None = None
    event_end: date | None = None


@dataclass(slots=True)
class SaveResult:
    added: int = 0
    updated: int = 0
    closed: int = 0
    unchanged: int = 0
    skipped: int = 0  # On-site abroad, senior roles, or outside the listed fields
