"""What the API accepts and returns. The desktop app's types are generated from these."""

from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
)

from app import enums


def _readable(value: str) -> str:
    """Refuses what Postgres cannot store: NUL, and halves of characters."""
    if "\x00" in value or any("\ud800" <= c <= "\udfff" for c in value):
        raise ValueError("Remove the characters that can't be read")
    return value


def _all_readable(value: Any) -> Any:
    if isinstance(value, str):
        _readable(value)
    elif isinstance(value, dict):
        for item in (*value.keys(), *value.values()):
            _all_readable(item)
    elif isinstance(value, list):
        for item in value:
            _all_readable(item)
    return value


Search = Annotated[str, StringConstraints(max_length=100), AfterValidator(_readable)]


def _web_link(value: str) -> str:
    if not value.lower().startswith(("https://", "http://")):
        raise ValueError("Enter a full web address, starting with https://")
    return value


Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Long = Annotated[str, StringConstraints(max_length=5000)]
Password = Annotated[str, StringConstraints(min_length=10, max_length=200)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{6}$")]
WebLink = Annotated[str, StringConstraints(max_length=2000), AfterValidator(_web_link)]


class In(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    @field_validator("*", mode="before")
    @classmethod
    def _check_text(cls, value: Any) -> Any:
        return _all_readable(value)


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Message(Out):
    message: str


class Health(Out):
    name: str
    version: str
    allowed_email_domain: str
    alerts_available: bool


# --- Accounts ---------------------------------------------------------------


class SignUp(In):
    email: EmailStr
    password: Password
    consent: bool = Field(description="Must be true: the person accepted the privacy policy")
    consent_version: Short


class EmailOnly(In):
    email: EmailStr


class VerifyEmail(In):
    email: EmailStr
    code: Code


class ResetPassword(In):
    email: EmailStr
    code: Code
    new_password: Password


class SignIn(In):
    email: EmailStr
    password: Annotated[str, StringConstraints(max_length=200)]
    client: enums.ClientKind
    label: Short = ""


class Me(Out):
    id: UUID
    email: str
    personal_email: str | None
    role: enums.Role
    digest_enabled: bool
    consent_version: str
    created_at: datetime


class SignedIn(Out):
    token: str
    expires_at: datetime
    user: Me


class UpdateMe(In):
    digest_enabled: bool | None = None


class ChangePassword(In):
    current_password: str
    new_password: Password


class DeleteMe(In):
    password: str


class CodeOnly(In):
    code: Code


class SessionOut(Out):
    id: UUID
    client: enums.ClientKind
    label: str
    created_at: datetime
    last_used_at: datetime
    is_current: bool


class PrivacyPolicy(Out):
    version: str
    text: str = Field(description="Markdown")


class Contact(In):
    first_name: Short = ""
    last_name: Short = ""
    phone: Short = ""
    email: Short = Field(default="", description="Email to put on forms, if not the sign-in one")
    city: Short = ""
    state: Short = ""
    country: Short = ""


class EducationItem(In):
    institution: Short = ""
    degree: Short = ""
    field: Short = ""
    start_year: int | None = Field(default=None, ge=1990, le=2100)
    end_year: int | None = Field(default=None, ge=1990, le=2100)
    score: Short = ""


class ProjectItem(In):
    title: Short = ""
    description: Long = ""
    link: Short = ""


class Links(In):
    linkedin: Short = ""
    github: Short = ""
    portfolio: Short = ""
    other: Short = ""


class SavedAnswer(In):
    question: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
    answer: Long


class ProfileData(In):
    contact: Contact = Contact()
    batch_year: int | None = Field(default=None, ge=2000, le=2100, description="Graduation year")
    branch: Short | None = None
    semester: int | None = Field(default=None, ge=1, le=12)
    cpi: float | None = Field(default=None, ge=0, le=10)
    interests: list[enums.RoleCategory] = []
    education: list[EducationItem] = Field(default=[], max_length=10)
    skills: list[Short] = Field(default=[], max_length=100)
    projects: list[ProjectItem] = Field(default=[], max_length=30)
    links: Links = Links()
    answers: list[SavedAnswer] = Field(default=[], max_length=100)


class ResumeOut(Out):
    id: UUID
    label: str
    filename: str
    content_type: str
    size: int
    is_default: bool
    created_at: datetime


class UpdateResume(In):
    label: Name | None = None
    is_default: bool | None = None


class AdminUser(Out):
    """All an admin sees of another user. Never their profile, resumes or applications."""

    id: UUID
    email: str
    role: enums.Role
    created_at: datetime


class UpdateRole(In):
    role: enums.Role


# --- Openings ---------------------------------------------------------------


class OpeningSourceOut(Out):
    source_id: UUID
    source_name: str
    url: str
    is_official: bool
    attribution_label: str | None = None
    attribution_url: str | None = None


class OpeningOut(Out):
    id: UUID
    type: enums.OpeningType
    status: enums.OpeningStatus
    organisation: str
    role: str
    role_category: enums.RoleCategory
    location: str
    work_mode: enums.WorkMode
    eligibility: enums.Eligibility = Field(description="Worked out for the signed-in user")
    eligibility_reason: str
    eligibility_text: str
    eligible_batches: list[int]
    eligible_branches: list[str]
    eligible_semesters: list[int]
    min_cpi: float | None
    opening_date: date | None
    deadline: date | None
    dates_expected: bool
    dates_source_url: str | None
    stipend: str
    is_unpaid: bool
    official_url: str
    team_size_min: int | None
    team_size_max: int | None
    prize: str
    event_start: date | None
    event_end: date | None
    first_seen_at: datetime
    last_checked_at: datetime
    is_private: bool = Field(description="Came from this user's forwarded alerts")
    application_id: UUID | None = Field(description="Set when the user already tracks it")
    application_status: enums.ApplicationStatus | None
    sources: list[OpeningSourceOut]


class OpeningPage(Out):
    items: list[OpeningOut]
    total: int
    hidden_ineligible: int


class CorrectOpening(In):
    """Admin correction. Fields left out stay as they are; sent ones survive later scans."""

    type: enums.OpeningType | None = None
    status: enums.OpeningStatus | None = None
    organisation: Name | None = None
    role: Name | None = None
    role_category: enums.RoleCategory | None = None
    location: Short | None = None
    work_mode: enums.WorkMode | None = None
    eligibility_text: Long | None = None
    eligible_batches: list[int] | None = None
    eligible_branches: list[Short] | None = None
    eligible_semesters: list[int] | None = None
    min_cpi: float | None = None
    opening_date: date | None = None
    deadline: date | None = None
    dates_expected: bool | None = None
    dates_source_url: WebLink | None = None
    stipend: Short | None = None
    is_unpaid: bool | None = None
    official_url: WebLink | None = None
    team_size_min: int | None = None
    team_size_max: int | None = None
    prize: Short | None = None
    event_start: date | None = None
    event_end: date | None = None


class SourceOut(Out):
    id: UUID
    name: str
    kind: enums.SourceKind
    url: str
    config: dict[str, Any]
    enabled: bool
    paused_reason: str | None
    min_seconds_between_requests: float
    attribution_label: str | None
    attribution_url: str | None
    robots_checked_at: datetime | None
    robots_allowed: bool | None
    terms_checked_on: date | None
    terms_note: str
    last_success_at: datetime | None
    last_error: str | None
    last_error_at: datetime | None


class AddSource(In):
    """Only these kinds can be added without new code."""

    name: Name
    kind: enums.SourceKind = Field(description="greenhouse, lever, jsearch, adzuna or alert_email")
    config: dict[str, Any]
    terms_checked_on: date | None = None
    terms_note: Long = ""


class UpdateSource(In):
    name: Name | None = None
    config: dict[str, Any] | None = None
    enabled: bool | None = None
    terms_checked_on: date | None = None
    terms_note: Long | None = None


class SuggestSource(In):
    name: Name
    url: WebLink
    note: Long = ""


class SuggestionOut(Out):
    id: UUID
    name: str
    url: str
    note: str
    status: enums.SuggestionStatus
    created_at: datetime


class UpdateSuggestion(In):
    status: enums.SuggestionStatus


class ScanResultOut(Out):
    source_name: str
    outcome: enums.SourceOutcome
    message: str
    added: int
    updated: int
    closed: int
    unchanged: int


class ScanRunOut(Out):
    id: UUID
    trigger: enums.ScanTrigger
    run_date: date
    started_at: datetime
    finished_at: datetime | None
    results: list[ScanResultOut]


# --- Tracking ---------------------------------------------------------------


class ApplicationOut(Out):
    id: UUID
    opening_id: UUID | None
    kind: enums.ApplicationKind
    organisation: str
    role: str
    link: str
    status: enums.ApplicationStatus
    applied_on: date | None
    resume_id: UUID | None
    resume_label: str | None
    deadline: date | None
    notes: str
    last_activity_at: datetime
    created_at: datetime
    updated_at: datetime


class StatusEventOut(Out):
    id: UUID
    old_status: enums.ApplicationStatus | None
    new_status: enums.ApplicationStatus
    origin: enums.EventOrigin
    note: str
    at: datetime


class ApplicationDetail(ApplicationOut):
    events: list[StatusEventOut]


class AddApplication(In):
    kind: enums.ApplicationKind = enums.ApplicationKind.job
    organisation: Name
    role: Name
    link: WebLink | None = None
    status: enums.ApplicationStatus = enums.ApplicationStatus.saved
    applied_on: date | None = None
    resume_id: UUID | None = None
    deadline: date | None = None
    notes: Long = ""


class TrackOpening(In):
    opening_id: UUID
    status: enums.ApplicationStatus = enums.ApplicationStatus.saved
    applied_on: date | None = None
    resume_id: UUID | None = None


class UpdateApplication(In):
    """Fields left out stay as they are. Send null to clear a date, a link or the resume."""

    organisation: Name | None = None
    role: Name | None = None
    link: WebLink | None = None
    status: enums.ApplicationStatus | None = None
    status_note: Short = ""
    applied_on: date | None = None
    resume_id: UUID | None = None
    deadline: date | None = None
    notes: Long | None = None


class RecordSubmission(In):
    """Sent by the extension after the user says they submitted the form."""

    url: WebLink
    organisation: Name
    role: Name
    resume_id: UUID | None = None


class ImportProblem(Out):
    row: int
    message: str


class ImportResult(Out):
    added: int
    already_there: int
    problems: list[ImportProblem]


# --- Alert emails -----------------------------------------------------------


class AlertSender(Out):
    name: str
    domains: list[str]


class ForwardingOut(Out):
    available: bool = Field(description="False when the server has no alert mailbox")
    address: str | None
    confirmation_code: str | None
    confirmation_url: str | None
    last_received_at: datetime | None
    senders: list[AlertSender]
