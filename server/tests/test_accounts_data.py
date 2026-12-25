"""Export, deletion and roles."""

import io
import json
import threading
import zipfile
from datetime import timedelta

import pytest
from sqlalchemy import Column, ForeignKey, MetaData, Table, Uuid, select, text

from app import clock
from app.accounts import export
from app.config import get_settings
from app.db import system_session, user_session
from app.models import (
    AlertForwarding,
    Application,
    Base,
    DigestLog,
    EmailCode,
    Opening,
    OpeningSource,
    Resume,
    Source,
    SourceSuggestion,
    StatusEvent,
    User,
)

PASSWORD = "correct horse battery"
SHARED = {"sources", "opening_sources", "scan_runs", "scan_results", "job_state"}
PDF = b"%PDF-1.7\nmade up"


def owned_tables(metadata: MetaData) -> set[str]:
    """Tables with a column that names or points at a user, and the users themselves."""

    def is_owner(column: Column) -> bool:
        return column.name.endswith("user_id") or any(
            key.column.table.name == "users" for key in column.foreign_keys
        )

    return {
        table.name
        for table in metadata.tables.values()
        if table.name == "users" or any(is_owner(column) for column in table.columns)
    }


def fill(person, mark: str) -> None:
    """A row for the person in every table they can own, each holding ``mark``."""
    with system_session() as session:
        source = session.scalar(select(Source)) or Source(
            name="Example alerts", kind="alert_email", url="https://jobs.example"
        )
        session.add(source)
        session.commit()
    with person.session() as session:
        opening = Opening(
            owner_user_id=person.id,
            dedupe_key=mark,
            type="internship",
            status="open",
            organisation=f"{mark} Ltd",
            role="Intern",
            official_url="https://jobs.example/1",
        )
        opening.sources = [
            OpeningSource(source_id=source.id, external_id=mark, url="https://jobs.example/1")
        ]
        session.add(opening)
        session.flush()
        application = Application(
            user_id=person.id,
            opening_id=opening.id,
            organisation=f"{mark} Ltd",
            role="Intern",
            notes=f"{mark} notes",
        )
        application.events = [
            StatusEvent(user_id=person.id, new_status="saved", origin="manual", note=f"{mark} one"),
            StatusEvent(
                user_id=person.id,
                old_status="saved",
                new_status="applied",
                origin="manual",
                note=f"{mark} two",
                at=clock.now() + timedelta(minutes=1),
            ),
        ]
        session.add_all(
            [
                application,
                SourceSuggestion(user_id=person.id, name=f"{mark} site", url="https://s.example"),
                AlertForwarding(user_id=person.id, token=f"{mark}-forwarding"),
                DigestLog(user_id=person.id, digest_date=clock.today_ist()),
                EmailCode(
                    user_id=person.id,
                    purpose="verify_personal_email",
                    email=f"{mark}@mail.example",
                    code_hash="hidden-code-hash",
                    expires_at=clock.now(),
                ),
            ]
        )
        session.commit()
    person.client.put("/api/profile", json={"skills": [f"{mark} skill"]})
    for name in ("cv.pdf", "cv.pdf"):
        person.client.post(
            "/api/resumes",
            files={"file": (name, PDF + mark.encode())},
            data={"label": f"{mark} resume"},
        )


def get_export(person) -> tuple[dict, zipfile.ZipFile]:
    answer = person.client.get("/api/me/export")
    assert answer.status_code == 200
    assert answer.headers["content-type"] == "application/zip"
    archive = zipfile.ZipFile(io.BytesIO(answer.content))
    assert archive.testzip() is None
    return json.loads(archive.read("data.json")), archive


def test_every_user_owned_table_is_exported():
    exported = {model.__tablename__ for model in export.OWNED}
    everything = {table.name for table in Base.metadata.tables.values()}
    assert owned_tables(Base.metadata) == exported
    # A new table has to be put on one side or the other.
    assert everything - exported == SHARED


def test_a_new_user_owned_table_would_be_noticed():
    metadata = MetaData()
    Table("users", metadata, Column("id", Uuid, primary_key=True))
    Table("by_name", metadata, Column("user_id", Uuid))
    Table("by_key", metadata, Column("author", Uuid, ForeignKey("users.id")))
    Table("shared", metadata, Column("id", Uuid))
    assert owned_tables(metadata) == {"users", "by_name", "by_key"}


def test_export_holds_everything_of_the_user_and_nothing_of_others(person, other):
    fill(person, "mango")
    fill(other, "tamarind")
    data, archive = get_export(person)

    assert set(data) == {"exported_at", *export.OWNED.values()} - {"history"}
    assert all(data.values())
    assert data["account"]["email"] == person.user.email
    assert data["profile"]["skills"] == ["mango skill"]
    [application] = data["applications"]
    assert [e["note"] for e in application["history"]] == ["mango one", "mango two"]
    [opening] = data["private_openings"]
    assert opening["found_at"][0]["external_id"] == "mango"
    assert data["alert_forwarding"]["token"] == "mango-forwarding"
    files = [resume["file"] for resume in data["resumes"]]
    assert len(set(files)) == 2
    assert {archive.read(name) for name in files} == {PDF + b"mango"}
    assert set(archive.namelist()) == {"data.json", *files}

    written = json.dumps(data)
    assert "tamarind" not in written
    assert str(other.id) not in written
    assert other.user.email not in written


def test_export_leaves_out_what_the_server_checks_against(person):
    fill(person, "mango")
    with system_session() as session:
        password_hash = session.get(User, person.id).password_hash
    with person.session() as session:
        stored = session.scalars(select(Resume.storage_name)).all()
    data, _ = get_export(person)
    written = json.dumps(data)
    for secret in (password_hash, "_hash", "hidden-code-hash", "storage_name", *stored):
        assert secret not in written


def test_export_names_a_resume_that_cannot_be_read(person):
    fill(person, "mango")
    with person.session() as session:
        name = session.scalar(select(Resume.storage_name).limit(1))
    (get_settings().resume_dir / name).unlink()
    _, archive = get_export(person)
    assert "cv.pdf" in archive.read("resumes/missing.txt").decode()
    assert len(archive.namelist()) == 3


def test_deleting_the_account_removes_files_and_rows_of_that_user_only(person, other):
    fill(person, "mango")
    fill(other, "tamarind")

    def files(one):
        with one.session() as session:
            names = session.scalars(select(Resume.storage_name)).all()
        return [get_settings().resume_dir / name for name in names]

    mine, theirs = files(person), files(other)
    wrong = person.client.post("/api/me/delete", json={"password": "not the password"})
    assert wrong.status_code == 400
    assert all(file.exists() for file in mine)

    answer = person.client.post("/api/me/delete", json={"password": PASSWORD})
    assert answer.status_code == 204
    assert not any(file.exists() for file in mine)
    assert all(file.exists() for file in theirs)
    assert person.client.get("/api/me").status_code == 401
    with user_session(person.id) as session:
        for table in owned_tables(Base.metadata):
            assert session.execute(text(f"SELECT * FROM {table}")).all() == [], table
    data, _ = get_export(other)
    assert all(data.values())


def test_the_last_admin_stays(admin, make_person):
    body = {"password": PASSWORD}
    answer = admin.client.post("/api/me/delete", json=body)
    assert answer.status_code == 409
    assert "only admin" in answer.json()["detail"]
    path = f"/api/admin/users/{admin.id}"
    assert admin.client.patch(path, json={"role": "student"}).status_code == 409
    assert admin.client.patch(path, json={"role": "admin"}).status_code == 200

    second = make_person("deepa")
    promoted = admin.client.patch(f"/api/admin/users/{second.id}", json={"role": "admin"})
    assert promoted.json()["role"] == "admin"
    assert second.client.get("/api/admin/users").status_code == 200
    assert admin.client.post("/api/me/delete", json=body).status_code == 204
    assert second.client.post("/api/me/delete", json=body).status_code == 409


def test_two_admins_leaving_at_the_same_moment_leave_one(make_person):
    admins = [make_person(name, role="admin") for name in ("chitra", "deepa")]
    barrier, results = threading.Barrier(2), []

    def leave(one):
        barrier.wait()
        results.append(one.client.post("/api/me/delete", json={"password": PASSWORD}).status_code)

    threads = [threading.Thread(target=leave, args=(one,)) for one in admins]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [204, 409]


def test_admins_see_only_who_the_users_are(admin, person):
    with system_session() as session:
        session.add(
            User(
                email="waiting@college.example",
                password_hash="!",
                consent_version="1",
                consent_at=clock.now(),
            )
        )
        session.commit()
        waiting = session.scalar(select(User.id).where(User.email == "waiting@college.example"))
    rows = admin.client.get("/api/admin/users").json()
    assert [row["email"] for row in rows] == [person.user.email, admin.user.email]
    assert all(set(row) == {"id", "email", "role", "created_at"} for row in rows)
    # An address nobody has confirmed cannot be given a role.
    path = f"/api/admin/users/{waiting}"
    assert admin.client.patch(path, json={"role": "admin"}).status_code == 404


@pytest.mark.parametrize("method", ["GET", "PATCH"])
def test_students_cannot_use_admin_routes(person, method):
    path = "/api/admin/users" + (f"/{person.id}" if method == "PATCH" else "")
    assert person.client.request(method, path, json={"role": "admin"}).status_code == 403


def test_losing_the_role_takes_effect_at_once(admin, make_person):
    second = make_person("deepa", role="admin")
    admin.client.patch(f"/api/admin/users/{second.id}", json={"role": "student"})
    assert second.client.get("/api/admin/users").status_code == 403
