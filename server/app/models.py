"""Database tables. The first migration adds row-level security to them."""

from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, CITEXT, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app import enums


def _one_of(column: str, values) -> CheckConstraint:
    listed = ", ".join(f"'{v.value}'" for v in values)
    return CheckConstraint(f"{column} IN ({listed})", name=f"{column}_known")


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {
        str: Text,
        datetime: DateTime(timezone=True),
        date: Date,
        dict[str, Any]: JSONB,
        list[dict[str, Any]]: JSONB,
        list[str]: ARRAY(Text),
        list[int]: ARRAY(Integer),
    }


def _id() -> Mapped[UUID]:
    return mapped_column(primary_key=True, default=uuid4)


def _user_fk(**kwargs) -> Mapped[UUID]:
    return mapped_column(ForeignKey("users.id", ondelete="CASCADE"), **kwargs)


def _created() -> Mapped[datetime]:
    return mapped_column(server_default=func.now())


# --- Accounts ---------------------------------------------------------------


class User(Base):
    __tablename__ = "users"
    __table_args__ = (_one_of("role", enums.Role),)

    id: Mapped[UUID] = _id()
    email: Mapped[str] = mapped_column(CITEXT, unique=True)
    email_verified_at: Mapped[datetime | None]
    # Graduates sign in with this once the college address ends. Set only after it is verified.
    personal_email: Mapped[str | None] = mapped_column(CITEXT, unique=True)
    password_hash: Mapped[str]
    role: Mapped[str] = mapped_column(server_default="student")
    digest_enabled: Mapped[bool] = mapped_column(server_default=text("false"))
    consent_version: Mapped[str]
    consent_at: Mapped[datetime]
    created_at: Mapped[datetime] = _created()


class EmailCode(Base):
    """A six-digit code sent by email. Only its hash is kept."""

    __tablename__ = "email_codes"
    __table_args__ = (_one_of("purpose", enums.CodePurpose),)

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID] = _user_fk(index=True)
    purpose: Mapped[str]
    email: Mapped[str] = mapped_column(CITEXT)
    code_hash: Mapped[str]
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    __table_args__ = (_one_of("client", enums.ClientKind),)

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID] = _user_fk(index=True)
    token_hash: Mapped[str] = mapped_column(unique=True)
    client: Mapped[str]
    label: Mapped[str] = mapped_column(server_default="")
    created_at: Mapped[datetime] = _created()
    last_used_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime]


class Profile(Base):
    """What easy apply fills in, and what eligibility is checked against."""

    __tablename__ = "profiles"

    user_id: Mapped[UUID] = _user_fk(primary_key=True)
    contact: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
    batch_year: Mapped[int | None]
    branch: Mapped[str | None]
    semester: Mapped[int | None]
    cpi: Mapped[float | None] = mapped_column(Numeric(4, 2, asdecimal=False))
    interests: Mapped[list[str]] = mapped_column(server_default=text("'{}'"))
    education: Mapped[list[dict[str, Any]]] = mapped_column(server_default=text("'[]'::jsonb"))
    skills: Mapped[list[str]] = mapped_column(server_default=text("'{}'"))
    projects: Mapped[list[dict[str, Any]]] = mapped_column(server_default=text("'[]'::jsonb"))
    links: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
    answers: Mapped[list[dict[str, Any]]] = mapped_column(server_default=text("'[]'::jsonb"))
    updated_at: Mapped[datetime] = _created()


class Resume(Base):
    __tablename__ = "resumes"

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID] = _user_fk(index=True)
    label: Mapped[str]
    filename: Mapped[str]
    content_type: Mapped[str]
    size: Mapped[int]
    sha256: Mapped[str]
    # Random file name inside RESUME_DIR. The file is encrypted.
    storage_name: Mapped[str] = mapped_column(unique=True)
    is_default: Mapped[bool] = mapped_column(server_default=text("false"))
    created_at: Mapped[datetime] = _created()


# --- Openings ---------------------------------------------------------------


class Source(Base):
    __tablename__ = "sources"
    __table_args__ = (_one_of("kind", enums.SourceKind),)

    id: Mapped[UUID] = _id()
    name: Mapped[str] = mapped_column(unique=True)
    kind: Mapped[str]
    url: Mapped[str]
    # What the reader needs: {"board": "rubrik"}, {"company": "cred"},
    # {"queries": ["ml intern"]}, {"sender_domains": ["linkedin.com"]}
    config: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
    enabled: Mapped[bool] = mapped_column(server_default=text("false"))
    paused_reason: Mapped[str | None]
    min_seconds_between_requests: Mapped[float] = mapped_column(
        Numeric(5, 1, asdecimal=False), server_default=text("1")
    )
    attribution_label: Mapped[str | None]
    attribution_url: Mapped[str | None]
    robots_checked_at: Mapped[datetime | None]
    robots_allowed: Mapped[bool | None]
    terms_checked_on: Mapped[date | None]
    terms_note: Mapped[str] = mapped_column(server_default="")
    last_success_at: Mapped[datetime | None]
    last_error: Mapped[str | None]
    last_error_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()


class SourceSuggestion(Base):
    __tablename__ = "source_suggestions"
    __table_args__ = (_one_of("status", enums.SuggestionStatus),)

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID] = _user_fk(index=True)
    name: Mapped[str]
    url: Mapped[str]
    note: Mapped[str] = mapped_column(server_default="")
    status: Mapped[str] = mapped_column(server_default="pending")
    created_at: Mapped[datetime] = _created()


class Opening(Base):
    __tablename__ = "openings"
    __table_args__ = (
        _one_of("type", enums.OpeningType),
        _one_of("status", enums.OpeningStatus),
        _one_of("work_mode", enums.WorkMode),
        _one_of("role_category", enums.RoleCategory),
        UniqueConstraint("owner_user_id", "dedupe_key", postgresql_nulls_not_distinct=True),
        Index("ix_openings_list", "status", "deadline"),
        CheckConstraint(
            "(opening_date IS NULL AND deadline IS NULL) OR dates_source_url IS NOT NULL",
            name="dates_have_source",
        ),
    )

    id: Mapped[UUID] = _id()
    # Empty for the shared list. Set for openings read from one user's forwarded alert emails.
    owner_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    dedupe_key: Mapped[str]
    type: Mapped[str]
    status: Mapped[str]
    organisation: Mapped[str]
    role: Mapped[str]
    role_category: Mapped[str] = mapped_column(server_default="other")
    location: Mapped[str] = mapped_column(server_default="")
    work_mode: Mapped[str] = mapped_column(server_default="unknown")

    eligibility_text: Mapped[str] = mapped_column(server_default="")
    # Empty lists and nulls mean "not stated", which shows as unclear, never as eligible.
    eligible_batches: Mapped[list[int]] = mapped_column(server_default=text("'{}'"))
    eligible_branches: Mapped[list[str]] = mapped_column(server_default=text("'{}'"))
    eligible_semesters: Mapped[list[int]] = mapped_column(server_default=text("'{}'"))
    min_cpi: Mapped[float | None] = mapped_column(Numeric(4, 2, asdecimal=False))

    opening_date: Mapped[date | None]
    deadline: Mapped[date | None]
    # True when the dates are last year's, shown as "Expected".
    dates_expected: Mapped[bool] = mapped_column(server_default=text("false"))
    dates_source_url: Mapped[str | None]

    stipend: Mapped[str] = mapped_column(server_default="")
    is_unpaid: Mapped[bool] = mapped_column(server_default=text("false"))
    official_url: Mapped[str]

    team_size_min: Mapped[int | None]
    team_size_max: Mapped[int | None]
    prize: Mapped[str] = mapped_column(server_default="")
    event_start: Mapped[date | None]
    event_end: Mapped[date | None]

    # Fields an admin corrected by hand. The scan never overwrites these.
    corrected_fields: Mapped[list[str]] = mapped_column(server_default=text("'{}'"))
    first_seen_at: Mapped[datetime] = _created()
    last_seen_at: Mapped[datetime] = _created()
    last_checked_at: Mapped[datetime] = _created()
    changed_at: Mapped[datetime] = _created()

    sources: Mapped[list["OpeningSource"]] = relationship(
        back_populates="opening", cascade="all, delete-orphan"
    )


class OpeningSource(Base):
    """Where an opening was found. One opening can be found in several places."""

    __tablename__ = "opening_sources"
    __table_args__ = (UniqueConstraint("opening_id", "source_id", "external_id"),)

    id: Mapped[UUID] = _id()
    opening_id: Mapped[UUID] = mapped_column(
        ForeignKey("openings.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[UUID] = mapped_column(
        ForeignKey("sources.id", ondelete="CASCADE"), index=True
    )
    external_id: Mapped[str]
    url: Mapped[str]
    # True when the link is the employer's or organiser's own page. Those are listed first.
    is_official: Mapped[bool] = mapped_column(server_default=text("false"))
    last_seen_at: Mapped[datetime] = _created()
    # Set when a complete read of the source no longer lists it.
    gone_at: Mapped[datetime | None]

    opening: Mapped[Opening] = relationship(back_populates="sources")
    source: Mapped[Source] = relationship()


class ScanRun(Base):
    __tablename__ = "scan_runs"
    __table_args__ = (_one_of("trigger", enums.ScanTrigger),)

    id: Mapped[UUID] = _id()
    trigger: Mapped[str]
    run_date: Mapped[date]
    started_at: Mapped[datetime] = _created()
    finished_at: Mapped[datetime | None]

    results: Mapped[list["ScanResult"]] = relationship(back_populates="run")


class ScanResult(Base):
    __tablename__ = "scan_results"
    __table_args__ = (_one_of("outcome", enums.SourceOutcome),)

    id: Mapped[UUID] = _id()
    run_id: Mapped[UUID] = mapped_column(ForeignKey("scan_runs.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[UUID] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"))
    outcome: Mapped[str]
    message: Mapped[str] = mapped_column(server_default="")
    added: Mapped[int] = mapped_column(server_default=text("0"))
    updated: Mapped[int] = mapped_column(server_default=text("0"))
    closed: Mapped[int] = mapped_column(server_default=text("0"))
    unchanged: Mapped[int] = mapped_column(server_default=text("0"))

    run: Mapped[ScanRun] = relationship(back_populates="results")
    source: Mapped[Source] = relationship()


# --- Tracking ---------------------------------------------------------------


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        _one_of("kind", enums.ApplicationKind),
        _one_of("status", enums.ApplicationStatus),
        UniqueConstraint("user_id", "opening_id"),
        UniqueConstraint("user_id", "import_key"),
    )

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID] = _user_fk(index=True)
    opening_id: Mapped[UUID | None] = mapped_column(ForeignKey("openings.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(server_default="job")
    organisation: Mapped[str]
    role: Mapped[str]
    link: Mapped[str] = mapped_column(server_default="")
    status: Mapped[str] = mapped_column(server_default="saved")
    applied_on: Mapped[date | None]
    resume_id: Mapped[UUID | None] = mapped_column(ForeignKey("resumes.id", ondelete="SET NULL"))
    deadline: Mapped[date | None]
    notes: Mapped[str] = mapped_column(server_default="")
    # Fingerprint of an imported CSV row, so importing the same file twice adds nothing.
    import_key: Mapped[str | None]
    # Last time something happened. "No response" counts 30 days from here.
    last_activity_at: Mapped[datetime] = _created()
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _created()

    events: Mapped[list["StatusEvent"]] = relationship(
        back_populates="application",
        cascade="all, delete-orphan",
        order_by="StatusEvent.at, StatusEvent.id",
    )


class StatusEvent(Base):
    __tablename__ = "status_events"
    __table_args__ = (_one_of("origin", enums.EventOrigin),)

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID] = _user_fk(index=True)
    application_id: Mapped[UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), index=True
    )
    old_status: Mapped[str | None]
    new_status: Mapped[str]
    origin: Mapped[str]
    note: Mapped[str] = mapped_column(server_default="")
    at: Mapped[datetime] = _created()

    application: Mapped[Application] = relationship(back_populates="events")


# --- Email ------------------------------------------------------------------


class AlertForwarding(Base):
    """The private address a user forwards job alerts to: mailbox+token@host."""

    __tablename__ = "alert_forwardings"

    user_id: Mapped[UUID] = _user_fk(primary_key=True)
    token: Mapped[str] = mapped_column(unique=True)
    # Gmail asks the receiving address to confirm forwarding. The code and link are shown in the
    # app until the first alert arrives.
    confirmation_code: Mapped[str | None]
    confirmation_url: Mapped[str | None]
    last_received_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()


class DigestLog(Base):
    """One row per user and day, so a restart never sends a digest twice."""

    __tablename__ = "digest_log"

    user_id: Mapped[UUID] = _user_fk(primary_key=True)
    digest_date: Mapped[date] = mapped_column(primary_key=True)
    sent_at: Mapped[datetime] = _created()


class JobState(Base):
    """Small facts the worker keeps between restarts."""

    __tablename__ = "job_state"

    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[dict[str, Any]]
    updated_at: Mapped[datetime] = _created()
