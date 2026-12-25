"""One user can never read or change another user's private rows, at the database itself."""

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError

from app.db import system_session, user_session
from app.models import Application, Opening, Profile, Resume, StatusEvent, User

PRIVATE = ("profiles", "resumes", "applications", "status_events", "digest_log")


def add_private_rows(person) -> dict:
    with person.session() as session:
        resume = Resume(
            user_id=person.id,
            label="Main",
            filename="cv.pdf",
            content_type="application/pdf",
            size=1,
            sha256="0",
            storage_name=str(person.id),
        )
        application = Application(user_id=person.id, organisation="Example", role="Intern")
        opening = Opening(
            owner_user_id=person.id,
            dedupe_key="k",
            type="internship",
            status="open",
            organisation="Example",
            role="Intern",
            official_url="https://jobs.example/1",
        )
        session.add_all([resume, application, opening])
        session.flush()
        event = StatusEvent(
            user_id=person.id, application_id=application.id, new_status="saved", origin="manual"
        )
        session.add(event)
        session.execute(text("INSERT INTO digest_log VALUES (:u, current_date)"), {"u": person.id})
        session.commit()
        return {"resume": resume.id, "application": application.id, "opening": opening.id}


def test_no_scope_sees_nothing(person, raw_sql):
    add_private_rows(person)
    for table in (*PRIVATE, "users", "auth_sessions", "openings"):
        assert raw_sql(f"SELECT * FROM {table}") == [], table


def test_system_work_and_admins_cannot_see_private_rows(person):
    add_private_rows(person)
    with system_session() as session:
        for table in (*PRIVATE, "openings"):
            assert session.execute(text(f"SELECT * FROM {table}")).all() == [], table


def test_other_user_cannot_read_or_change(person, other):
    add_private_rows(person)
    with user_session(other.id) as session:
        for model in (Resume, Application, StatusEvent, Opening):
            assert session.scalars(select(model)).all() == []
        assert session.scalars(select(Profile.user_id)).all() == [other.id]
        assert session.scalars(select(User.id)).all() == [other.id]
        assert session.execute(update(Application).values(notes="x")).rowcount == 0
        assert session.execute(text("DELETE FROM resumes")).rowcount == 0


@pytest.mark.parametrize("field", ["resume", "opening"])
def test_cannot_point_at_another_users_rows(person, other, field):
    ids = add_private_rows(person)
    with user_session(other.id) as session:
        row = Application(user_id=other.id, organisation="E", role="R")
        setattr(row, f"{field}_id", ids[field])
        session.add(row)
        with pytest.raises(DBAPIError, match="row-level security"):
            session.commit()


def test_cannot_write_rows_for_someone_else(person, other):
    with user_session(other.id) as session:
        session.add(Application(user_id=person.id, organisation="E", role="R"))
        with pytest.raises(DBAPIError, match="row-level security"):
            session.commit()


def test_scope_survives_commit_and_is_not_shared_between_sessions(person, other):
    add_private_rows(person)
    with person.session() as session:
        assert len(session.scalars(select(Application)).all()) == 1
        session.commit()
        assert len(session.scalars(select(Application)).all()) == 1
    with user_session(other.id) as session:
        assert session.scalars(select(Application)).all() == []


def test_students_cannot_change_the_shared_list(person):
    with system_session() as session:
        session.add(
            Opening(
                dedupe_key="s",
                type="job",
                status="open",
                organisation="Example",
                role="Engineer",
                official_url="https://jobs.example/2",
            )
        )
        session.commit()
    with person.session() as session:
        assert len(session.scalars(select(Opening)).all()) == 1
        assert session.execute(update(Opening).values(role="x")).rowcount == 0


def test_deleting_a_user_removes_everything(person):
    add_private_rows(person)
    with person.session() as session:
        session.delete(session.get(User, person.id))
        session.commit()
        for table in (*PRIVATE, "openings", "users", "auth_sessions"):
            assert session.execute(text(f"SELECT * FROM {table}")).all() == [], table
