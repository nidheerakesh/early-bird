"""Shared fixtures. Tests run on a real Postgres, signed in as a role that row security limits.

Set TEST_DATABASE_URL to a superuser address. Every run makes its own database and drops it.
"""

import os
import tempfile
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from cryptography.fernet import Fernet
from sqlalchemy.engine import make_url

ADMIN_URL = make_url(
    os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://postgres@localhost:5433/postgres")
)
DB_NAME = f"test_{uuid4().hex[:12]}"
LOGIN = f"login_{uuid4().hex[:12]}"
# Made fresh for each run, so nothing in this public repository looks like a real password.
PASSWORD = uuid4().hex

os.environ.update(
    DATABASE_URL=ADMIN_URL.set(
        username=LOGIN, password=PASSWORD, database=DB_NAME
    ).render_as_string(hide_password=False),
    MIGRATION_DATABASE_URL=ADMIN_URL.set(database=DB_NAME).render_as_string(hide_password=False),
    ENVIRONMENT="development",
    ALLOWED_EMAIL_DOMAIN="college.example",
    RESUME_DIR=tempfile.mkdtemp(prefix="resumes_"),
    RESUME_KEY=Fernet.generate_key().decode(),
    SMTP_HOST="",
    ALERT_MAILBOX="tracker.alerts@mail.example",
)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import clock, mailer, ratelimit, security  # noqa: E402
from app.db import get_engine, system_session, user_session  # noqa: E402
from app.models import AuthSession, Base, Profile, User  # noqa: E402

SERVER_DIR = Path(__file__).resolve().parent.parent


def _admin(sql: str, database: str = "postgres") -> None:
    url = ADMIN_URL.set(drivername="postgresql", database=database)
    with psycopg.connect(url.render_as_string(hide_password=False), autocommit=True) as conn:
        conn.execute(sql)


@pytest.fixture(scope="session", autouse=True)
def database():
    _admin(f"CREATE DATABASE {DB_NAME}")
    command.upgrade(Config(str(SERVER_DIR / "alembic.ini")), "head")
    _admin(f"CREATE ROLE {LOGIN} LOGIN PASSWORD '{PASSWORD}' IN ROLE app_rw")
    yield
    get_engine().dispose()
    _admin(f"DROP DATABASE {DB_NAME} WITH (FORCE)")
    _admin(f"DROP ROLE {LOGIN}")


@pytest.fixture(autouse=True)
def clean(database):
    yield
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    _admin(f"TRUNCATE {tables} CASCADE", DB_NAME)
    mailer.outbox.clear()
    ratelimit.reset()


@pytest.fixture
def client() -> TestClient:
    from app.main import app

    return TestClient(app)


class Person:
    """A signed-in user: ``person.client`` sends their token with every request."""

    def __init__(self, user: User, client: TestClient) -> None:
        self.user = user
        self.id = user.id
        self.client = client

    def session(self):
        return user_session(self.id)


@pytest.fixture
def make_person():
    from app.main import app

    def make(name: str = "asha", role: str = "student", **profile) -> Person:
        token = security.new_token()
        with system_session() as session:
            user = User(
                email=f"{name}@college.example",
                email_verified_at=clock.now(),
                password_hash=security.hash_password(PASSWORD),
                role=role,
                consent_version="1",
                consent_at=clock.now(),
            )
            session.add(user)
            session.flush()
            session.add(
                AuthSession(
                    user_id=user.id,
                    token_hash=security.digest(token),
                    client="desktop",
                    expires_at=clock.now().replace(year=clock.now().year + 1),
                )
            )
            session.commit()
        with user_session(user.id) as session:
            session.add(Profile(user_id=user.id, **profile))
            session.commit()
        client = TestClient(app, headers={"Authorization": f"Bearer {token}"})
        return Person(user, client)

    return make


@pytest.fixture
def person(make_person) -> Person:
    return make_person("asha", batch_year=2028, branch="CSE", semester=5, cpi=8.2)


@pytest.fixture
def other(make_person) -> Person:
    return make_person("bilal", batch_year=2027, branch="ECE", semester=7, cpi=7.1)


@pytest.fixture
def admin(make_person) -> Person:
    return make_person("chitra", role="admin")


@pytest.fixture
def raw_sql():
    """Run SQL as the limited login with no scope set. Row security should hide everything."""

    def run(sql: str):
        with get_engine().begin() as connection:
            return connection.execute(text(sql)).all()

    return run
