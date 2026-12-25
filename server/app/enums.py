"""Fixed lists shared by the database, the API and the clients."""

from enum import StrEnum


class Role(StrEnum):
    student = "student"
    admin = "admin"


class ClientKind(StrEnum):
    desktop = "desktop"
    extension = "extension"


class CodePurpose(StrEnum):
    verify_email = "verify_email"
    reset_password = "reset_password"  # noqa: S105
    verify_personal_email = "verify_personal_email"


class OpeningType(StrEnum):
    internship = "internship"
    job = "job"
    research = "research"
    fellowship = "fellowship"
    hackathon = "hackathon"
    competition = "competition"


EVENT_TYPES = frozenset({OpeningType.hackathon, OpeningType.competition})


class OpeningStatus(StrEnum):
    open = "open"
    upcoming = "upcoming"
    closed = "closed"


class WorkMode(StrEnum):
    onsite = "onsite"
    remote = "remote"
    hybrid = "hybrid"
    unknown = "unknown"


class RoleCategory(StrEnum):
    software = "software"
    ml = "ml"
    data = "data"
    research = "research"
    other = "other"


class Eligibility(StrEnum):
    eligible = "eligible"
    ineligible = "ineligible"
    unclear = "unclear"


class SourceKind(StrEnum):
    gsoc = "gsoc"
    lfx = "lfx"
    outreachy = "outreachy"
    surge = "surge"
    sure = "sure"
    srip = "srip"
    greenhouse = "greenhouse"
    lever = "lever"
    jsearch = "jsearch"
    adzuna = "adzuna"
    kaggle = "kaggle"
    codeforces = "codeforces"
    mlh = "mlh"
    devfolio = "devfolio"
    unstop = "unstop"
    alert_email = "alert_email"


class ApplicationKind(StrEnum):
    job = "job"  # internships, jobs, research and fellowships
    event = "event"  # hackathons and competitions


class ApplicationStatus(StrEnum):
    saved = "saved"
    applied = "applied"
    assessment = "assessment"
    interview = "interview"
    offer = "offer"
    rejected = "rejected"
    no_response = "no_response"
    registered = "registered"
    submitted = "submitted"
    shortlisted = "shortlisted"
    won = "won"
    not_selected = "not_selected"


JOB_STATUSES = (
    ApplicationStatus.saved,
    ApplicationStatus.applied,
    ApplicationStatus.assessment,
    ApplicationStatus.interview,
    ApplicationStatus.offer,
    ApplicationStatus.rejected,
    ApplicationStatus.no_response,
)
EVENT_STATUSES = (
    ApplicationStatus.saved,
    ApplicationStatus.registered,
    ApplicationStatus.submitted,
    ApplicationStatus.shortlisted,
    ApplicationStatus.won,
    ApplicationStatus.not_selected,
)


class EventOrigin(StrEnum):
    manual = "manual"
    csv = "csv"
    extension = "extension"
    auto = "auto"


class ScanTrigger(StrEnum):
    scheduled = "scheduled"
    catch_up = "catch_up"
    manual = "manual"


class SourceOutcome(StrEnum):
    ok = "ok"
    failed = "failed"
    skipped = "skipped"  # no key configured, or not due yet
    blocked = "blocked"  # robots.txt disallows the page, so the source was paused


class SuggestionStatus(StrEnum):
    pending = "pending"
    accepted = "accepted"
    declined = "declined"
