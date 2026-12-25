"""first tables

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

ALL_TABLES = (
    "job_state",
    "scan_runs",
    "sources",
    "users",
    "alert_forwardings",
    "auth_sessions",
    "digest_log",
    "email_codes",
    "openings",
    "profiles",
    "resumes",
    "scan_results",
    "source_suggestions",
    "applications",
    "opening_sources",
    "status_events",
)


def _add_row_security() -> None:
    op.execute(
        """
        CREATE FUNCTION app_user_id() RETURNS uuid LANGUAGE sql STABLE AS
        $$ SELECT nullif(current_setting('app.user_id', true), '')::uuid $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION app_is_system() RETURNS boolean LANGUAGE sql STABLE AS
        $$ SELECT coalesce(current_setting('app.system', true), 'off') = 'on' $$
        """
    )
    # The API and worker sign in as a member of app_rw. It owns nothing and cannot skip policies.
    op.execute(
        """
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_rw') THEN
            CREATE ROLE app_rw NOLOGIN NOBYPASSRLS;
          END IF;
        EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL;
        END $$
        """
    )
    op.execute("GRANT USAGE ON SCHEMA public TO app_rw")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_rw")
    op.execute("REVOKE ALL ON alembic_version FROM app_rw")

    for table in ALL_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")

    # Private to one user. There is no exception for admins, the scan or sign-in.
    for table in ("profiles", "resumes", "digest_log"):
        op.execute(
            f"CREATE POLICY own ON {table} "
            "USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id())"
        )
    # The inner lookups are filtered by the same policies, so a row can only point at
    # a resume, opening or application that its owner can see.
    op.execute(
        """
        CREATE POLICY own ON applications USING (user_id = app_user_id())
        WITH CHECK (
          user_id = app_user_id()
          AND (resume_id IS NULL OR EXISTS (SELECT 1 FROM resumes r WHERE r.id = resume_id))
          AND (opening_id IS NULL OR EXISTS (SELECT 1 FROM openings o WHERE o.id = opening_id))
        )
        """
    )
    op.execute(
        """
        CREATE POLICY own ON status_events USING (user_id = app_user_id())
        WITH CHECK (
          user_id = app_user_id()
          AND EXISTS (SELECT 1 FROM applications a WHERE a.id = application_id)
        )
        """
    )

    # A user's own rows, plus system work such as sign-in, admin lists and the alert mailbox.
    op.execute(
        "CREATE POLICY own_or_system ON users "
        "USING (id = app_user_id() OR app_is_system()) "
        "WITH CHECK (id = app_user_id() OR app_is_system())"
    )
    for table in ("email_codes", "auth_sessions", "source_suggestions", "alert_forwardings"):
        op.execute(
            f"CREATE POLICY own_or_system ON {table} "
            "USING (user_id = app_user_id() OR app_is_system()) "
            "WITH CHECK (user_id = app_user_id() OR app_is_system())"
        )

    # The shared list: everyone reads it, only system work changes it. Openings read from
    # forwarded alerts belong to one user, and system work cannot see them.
    op.execute(
        """
        CREATE POLICY read_shared_or_own ON openings FOR SELECT
        USING (owner_user_id IS NULL OR owner_user_id = app_user_id())
        """
    )
    op.execute(
        """
        CREATE POLICY write_shared_or_own ON openings FOR ALL
        USING ((owner_user_id IS NULL AND app_is_system()) OR owner_user_id = app_user_id())
        WITH CHECK ((owner_user_id IS NULL AND app_is_system()) OR owner_user_id = app_user_id())
        """
    )
    op.execute(
        """
        CREATE POLICY read_with_opening ON opening_sources FOR SELECT
        USING (EXISTS (SELECT 1 FROM openings o WHERE o.id = opening_id))
        """
    )
    op.execute(
        """
        CREATE POLICY write_with_opening ON opening_sources FOR ALL
        USING (EXISTS (
          SELECT 1 FROM openings o WHERE o.id = opening_id
          AND ((o.owner_user_id IS NULL AND app_is_system()) OR o.owner_user_id = app_user_id())
        ))
        WITH CHECK (EXISTS (
          SELECT 1 FROM openings o WHERE o.id = opening_id
          AND ((o.owner_user_id IS NULL AND app_is_system()) OR o.owner_user_id = app_user_id())
        ))
        """
    )
    op.execute("CREATE POLICY read_all ON sources FOR SELECT USING (true)")
    op.execute(
        "CREATE POLICY write_system ON sources FOR ALL "
        "USING (app_is_system()) WITH CHECK (app_is_system())"
    )
    for table in ("scan_runs", "scan_results", "job_state"):
        op.execute(
            f"CREATE POLICY system_only ON {table} "
            "USING (app_is_system()) WITH CHECK (app_is_system())"
        )


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")
    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table(
        "job_state",
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_job_state")),
    )
    op.create_table(
        "scan_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("trigger", sa.Text(), nullable=False),
        sa.Column("run_date", sa.Date(), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "trigger IN ('scheduled', 'catch_up', 'manual')",
            name=op.f("ck_scan_runs_trigger_known"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_scan_runs")),
    )
    op.create_table(
        "sources",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column(
            "config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("paused_reason", sa.Text(), nullable=True),
        sa.Column(
            "min_seconds_between_requests",
            sa.Numeric(precision=5, scale=1, asdecimal=False),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column("attribution_label", sa.Text(), nullable=True),
        sa.Column("attribution_url", sa.Text(), nullable=True),
        sa.Column("robots_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("robots_allowed", sa.Boolean(), nullable=True),
        sa.Column("terms_checked_on", sa.Date(), nullable=True),
        sa.Column("terms_note", sa.Text(), server_default="", nullable=False),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("last_error_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('gsoc', 'lfx', 'outreachy', 'surge', 'sure', 'srip', 'greenhouse', 'lever', 'jsearch', 'adzuna', 'kaggle', 'codeforces', 'mlh', 'devfolio', 'unstop', 'alert_email')",
            name=op.f("ck_sources_kind_known"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sources")),
        sa.UniqueConstraint("name", name=op.f("uq_sources_name")),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", postgresql.CITEXT(), nullable=False),
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("personal_email", postgresql.CITEXT(), nullable=True),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), server_default="student", nullable=False),
        sa.Column("digest_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("consent_version", sa.Text(), nullable=False),
        sa.Column("consent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("role IN ('student', 'admin')", name=op.f("ck_users_role_known")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
        sa.UniqueConstraint("personal_email", name=op.f("uq_users_personal_email")),
    )
    op.create_table(
        "alert_forwardings",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token", sa.Text(), nullable=False),
        sa.Column("confirmation_code", sa.Text(), nullable=True),
        sa.Column("confirmation_url", sa.Text(), nullable=True),
        sa.Column("last_received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_alert_forwardings_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_alert_forwardings")),
        sa.UniqueConstraint("token", name=op.f("uq_alert_forwardings_token")),
    )
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("client", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_used_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "client IN ('desktop', 'extension')", name=op.f("ck_auth_sessions_client_known")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_auth_sessions_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auth_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_auth_sessions_token_hash")),
    )
    op.create_index(op.f("ix_auth_sessions_user_id"), "auth_sessions", ["user_id"], unique=False)
    op.create_table(
        "digest_log",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("digest_date", sa.Date(), nullable=False),
        sa.Column(
            "sent_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_digest_log_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", "digest_date", name=op.f("pk_digest_log")),
    )
    op.create_table(
        "email_codes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("email", postgresql.CITEXT(), nullable=False),
        sa.Column("code_hash", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "purpose IN ('verify_email', 'reset_password', 'verify_personal_email')",
            name=op.f("ck_email_codes_purpose_known"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_email_codes_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_codes")),
    )
    op.create_index(op.f("ix_email_codes_user_id"), "email_codes", ["user_id"], unique=False)
    op.create_table(
        "openings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        sa.Column("dedupe_key", sa.Text(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("organisation", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("role_category", sa.Text(), server_default="other", nullable=False),
        sa.Column("location", sa.Text(), server_default="", nullable=False),
        sa.Column("work_mode", sa.Text(), server_default="unknown", nullable=False),
        sa.Column("eligibility_text", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "eligible_batches",
            postgresql.ARRAY(sa.Integer()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column(
            "eligible_branches",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column(
            "eligible_semesters",
            postgresql.ARRAY(sa.Integer()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("min_cpi", sa.Numeric(precision=4, scale=2, asdecimal=False), nullable=True),
        sa.Column("opening_date", sa.Date(), nullable=True),
        sa.Column("deadline", sa.Date(), nullable=True),
        sa.Column("dates_expected", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("dates_source_url", sa.Text(), nullable=True),
        sa.Column("stipend", sa.Text(), server_default="", nullable=False),
        sa.Column("is_unpaid", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("official_url", sa.Text(), nullable=False),
        sa.Column("team_size_min", sa.Integer(), nullable=True),
        sa.Column("team_size_max", sa.Integer(), nullable=True),
        sa.Column("prize", sa.Text(), server_default="", nullable=False),
        sa.Column("event_start", sa.Date(), nullable=True),
        sa.Column("event_end", sa.Date(), nullable=True),
        sa.Column(
            "corrected_fields",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_checked_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role_category IN ('software', 'ml', 'data', 'research', 'other')",
            name=op.f("ck_openings_role_category_known"),
        ),
        sa.CheckConstraint(
            "status IN ('open', 'upcoming', 'closed')", name=op.f("ck_openings_status_known")
        ),
        sa.CheckConstraint(
            "type IN ('internship', 'job', 'research', 'fellowship', 'hackathon', 'competition')",
            name=op.f("ck_openings_type_known"),
        ),
        sa.CheckConstraint(
            "work_mode IN ('onsite', 'remote', 'hybrid', 'unknown')",
            name=op.f("ck_openings_work_mode_known"),
        ),
        sa.CheckConstraint(
            "(opening_date IS NULL AND deadline IS NULL) OR dates_source_url IS NOT NULL",
            name=op.f("ck_openings_dates_have_source"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"],
            ["users.id"],
            name=op.f("fk_openings_owner_user_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_openings")),
        sa.UniqueConstraint(
            "owner_user_id",
            "dedupe_key",
            name=op.f("uq_openings_owner_user_id_dedupe_key"),
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_index("ix_openings_list", "openings", ["status", "deadline"], unique=False)
    op.create_index(op.f("ix_openings_owner_user_id"), "openings", ["owner_user_id"], unique=False)
    op.create_table(
        "profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "contact",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("batch_year", sa.Integer(), nullable=True),
        sa.Column("branch", sa.Text(), nullable=True),
        sa.Column("semester", sa.Integer(), nullable=True),
        sa.Column("cpi", sa.Numeric(precision=4, scale=2, asdecimal=False), nullable=True),
        sa.Column(
            "interests", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column(
            "education",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "skills", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column(
            "projects",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "links",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "answers",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_profiles_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_profiles")),
    )
    op.create_table(
        "resumes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("content_type", sa.Text(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.Text(), nullable=False),
        sa.Column("storage_name", sa.Text(), nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_resumes_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resumes")),
        sa.UniqueConstraint("storage_name", name=op.f("uq_resumes_storage_name")),
    )
    op.create_index(op.f("ix_resumes_user_id"), "resumes", ["user_id"], unique=False)
    op.create_table(
        "scan_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("message", sa.Text(), server_default="", nullable=False),
        sa.Column("added", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("updated", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("closed", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("unchanged", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.CheckConstraint(
            "outcome IN ('ok', 'failed', 'skipped', 'blocked')",
            name=op.f("ck_scan_results_outcome_known"),
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["scan_runs.id"], name=op.f("fk_scan_results_run_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_scan_results_source_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_scan_results")),
    )
    op.create_index(op.f("ix_scan_results_run_id"), "scan_results", ["run_id"], unique=False)
    op.create_table(
        "source_suggestions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), server_default="", nullable=False),
        sa.Column("status", sa.Text(), server_default="pending", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'accepted', 'declined')",
            name=op.f("ck_source_suggestions_status_known"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_source_suggestions_user_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_suggestions")),
    )
    op.create_index(
        op.f("ix_source_suggestions_user_id"), "source_suggestions", ["user_id"], unique=False
    )
    op.create_table(
        "applications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("opening_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.Text(), server_default="job", nullable=False),
        sa.Column("organisation", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("link", sa.Text(), server_default="", nullable=False),
        sa.Column("status", sa.Text(), server_default="saved", nullable=False),
        sa.Column("applied_on", sa.Date(), nullable=True),
        sa.Column("resume_id", sa.Uuid(), nullable=True),
        sa.Column("deadline", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), server_default="", nullable=False),
        sa.Column("import_key", sa.Text(), nullable=True),
        sa.Column(
            "last_activity_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("kind IN ('job', 'event')", name=op.f("ck_applications_kind_known")),
        sa.CheckConstraint(
            "status IN ('saved', 'applied', 'assessment', 'interview', 'offer', 'rejected', 'no_response', 'registered', 'submitted', 'shortlisted', 'won', 'not_selected')",
            name=op.f("ck_applications_status_known"),
        ),
        sa.ForeignKeyConstraint(
            ["opening_id"],
            ["openings.id"],
            name=op.f("fk_applications_opening_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["resume_id"],
            ["resumes.id"],
            name=op.f("fk_applications_resume_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_applications_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_applications")),
        sa.UniqueConstraint(
            "user_id", "import_key", name=op.f("uq_applications_user_id_import_key")
        ),
        sa.UniqueConstraint(
            "user_id", "opening_id", name=op.f("uq_applications_user_id_opening_id")
        ),
    )
    op.create_index(op.f("ix_applications_user_id"), "applications", ["user_id"], unique=False)
    op.create_table(
        "opening_sources",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("opening_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("is_official", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("gone_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["opening_id"],
            ["openings.id"],
            name=op.f("fk_opening_sources_opening_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_opening_sources_source_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_opening_sources")),
        sa.UniqueConstraint(
            "opening_id",
            "source_id",
            "external_id",
            name=op.f("uq_opening_sources_opening_id_source_id_external_id"),
        ),
    )
    op.create_index(
        op.f("ix_opening_sources_opening_id"), "opening_sources", ["opening_id"], unique=False
    )
    op.create_index(
        op.f("ix_opening_sources_source_id"), "opening_sources", ["source_id"], unique=False
    )
    op.create_table(
        "status_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("old_status", sa.Text(), nullable=True),
        sa.Column("new_status", sa.Text(), nullable=False),
        sa.Column("origin", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            "origin IN ('manual', 'csv', 'extension', 'auto')",
            name=op.f("ck_status_events_origin_known"),
        ),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
            name=op.f("fk_status_events_application_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_status_events_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_status_events")),
    )
    op.create_index(
        op.f("ix_status_events_application_id"), "status_events", ["application_id"], unique=False
    )
    op.create_index(op.f("ix_status_events_user_id"), "status_events", ["user_id"], unique=False)
    # ### end Alembic commands ###
    _add_row_security()


def downgrade() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    op.drop_index(op.f("ix_status_events_user_id"), table_name="status_events")
    op.drop_index(op.f("ix_status_events_application_id"), table_name="status_events")
    op.drop_table("status_events")
    op.drop_index(op.f("ix_opening_sources_source_id"), table_name="opening_sources")
    op.drop_index(op.f("ix_opening_sources_opening_id"), table_name="opening_sources")
    op.drop_table("opening_sources")
    op.drop_index(op.f("ix_applications_user_id"), table_name="applications")
    op.drop_table("applications")
    op.drop_index(op.f("ix_source_suggestions_user_id"), table_name="source_suggestions")
    op.drop_table("source_suggestions")
    op.drop_index(op.f("ix_scan_results_run_id"), table_name="scan_results")
    op.drop_table("scan_results")
    op.drop_index(op.f("ix_resumes_user_id"), table_name="resumes")
    op.drop_table("resumes")
    op.drop_table("profiles")
    op.drop_index(op.f("ix_openings_owner_user_id"), table_name="openings")
    op.drop_index("ix_openings_list", table_name="openings")
    op.drop_table("openings")
    op.drop_index(op.f("ix_email_codes_user_id"), table_name="email_codes")
    op.drop_table("email_codes")
    op.drop_table("digest_log")
    op.drop_index(op.f("ix_auth_sessions_user_id"), table_name="auth_sessions")
    op.drop_table("auth_sessions")
    op.drop_table("alert_forwardings")
    op.drop_table("users")
    op.drop_table("sources")
    op.drop_table("scan_runs")
    op.drop_table("job_state")
    # ### end Alembic commands ###
    op.execute("DROP FUNCTION app_user_id()")
    op.execute("DROP FUNCTION app_is_system()")
