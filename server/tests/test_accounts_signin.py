"""Sign-in, sessions, password change and reset, and the personal email."""

import re
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from conftest import PASSWORD
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app import clock, mailer, ratelimit, security
from app.db import system_session
from app.main import app
from app.models import AuthSession, EmailCode, User

NEW = uuid4().hex
PERSONAL = "asha@mail.example"


def sign_in(email, password=PASSWORD, client="desktop", label=""):
    body = {"email": email, "password": password, "client": client, "label": label}
    return TestClient(app).post("/api/auth/signin", json=body)


def last_code() -> str:
    return re.search(r"^(\d{6})$", mailer.outbox[-1].get_content(), re.M).group(1)


def session_count(person) -> int:
    with system_session() as session:
        return session.scalar(
            select(func.count()).select_from(AuthSession).where(AuthSession.user_id == person.id)
        )


def add_personal(person, email=PERSONAL):
    assert person.client.post("/api/me/personal-email", json={"email": email}).status_code == 202
    return person.client.post("/api/me/personal-email/verify", json={"code": last_code()})


def forgot(client, email):
    return client.post("/api/auth/forgot-password", json={"email": email})


def reset(client, email, code, password=NEW):
    body = {"email": email, "code": code, "new_password": password}
    return client.post("/api/auth/reset-password", json=body)


def test_session_lasts_as_long_as_the_setting_and_only_a_hash_is_kept(person):
    body = sign_in(person.user.email).json()
    days = (datetime.fromisoformat(body["expires_at"]) - clock.now()).days
    assert days in (29, 30)
    with system_session() as session:
        hashes = session.scalars(select(AuthSession.token_hash)).all()
    assert security.digest(body["token"]) in hashes
    assert body["token"] not in hashes


def test_expired_sessions_are_cleared_at_the_next_sign_in(person):
    sign_in(person.user.email)
    with system_session() as session:
        session.execute(update(AuthSession).values(expires_at=clock.now() - timedelta(days=1)))
        session.commit()
    sign_in(person.user.email)
    assert session_count(person) == 1


def test_sign_in_is_limited(person):
    codes = [sign_in(person.user.email, "not the password").status_code for _ in range(31)]
    assert codes == [401] * 30 + [429]
    assert sign_in(person.user.email).status_code == 429


def test_sign_out_ends_only_this_session(person):
    token = sign_in(person.user.email, client="extension").json()["token"]
    extension = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    assert extension.post("/api/auth/signout").status_code == 204
    assert extension.get("/api/me").status_code == 401
    assert person.client.get("/api/me").status_code == 200


def test_sessions_are_listed_and_ended(person, other):
    sign_in(person.user.email, client="extension", label="Chrome on a laptop")
    sign_in(other.user.email)
    rows = person.client.get("/api/me/sessions").json()
    assert len(rows) == 2
    assert [r["is_current"] for r in rows if r["client"] == "desktop"] == [True]
    extension = next(r for r in rows if r["client"] == "extension")
    assert extension["label"] == "Chrome on a laptop"
    assert extension["is_current"] is False

    assert other.client.delete(f"/api/me/sessions/{extension['id']}").status_code == 404
    assert person.client.delete(f"/api/me/sessions/{extension['id']}").status_code == 204
    assert len(person.client.get("/api/me/sessions").json()) == 1


def test_the_extension_cannot_manage_the_account(person):
    token = sign_in(person.user.email, client="extension").json()["token"]
    extension = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    assert extension.get("/api/me").status_code == 200
    assert extension.get("/api/me/export").status_code == 403
    assert extension.post("/api/me/delete", json={"password": PASSWORD}).status_code == 403
    assert extension.patch("/api/me", json={"digest_enabled": True}).status_code == 403


def test_morning_email_is_switched_on_and_off(person):
    assert person.client.patch("/api/me", json={"digest_enabled": True}).json()["digest_enabled"]
    assert person.client.patch("/api/me", json={}).json()["digest_enabled"]
    changed = person.client.patch("/api/me", json={"digest_enabled": False}).json()
    assert changed["digest_enabled"] is False


def test_changing_the_password_ends_every_other_session(person, client):
    forgot(client, person.user.email)
    old_code = last_code()
    sign_in(person.user.email)
    sign_in(person.user.email, client="extension")
    body = {"current_password": PASSWORD, "new_password": NEW}
    assert person.client.post("/api/me/password", json=body).status_code == 204
    assert session_count(person) == 1
    assert person.client.get("/api/me").status_code == 200
    assert sign_in(person.user.email).status_code == 401
    assert sign_in(person.user.email, NEW).status_code == 200
    # A reset code asked for before the change no longer works.
    assert reset(client, person.user.email, old_code, "a third password").status_code == 400


def test_changing_the_password_needs_the_current_one(person):
    body = {"current_password": "not the password", "new_password": NEW}
    answers = [person.client.post("/api/me/password", json=body) for _ in range(11)]
    assert [a.status_code for a in answers] == [400] * 10 + [429]
    assert sign_in(person.user.email).status_code == 200


def test_reset_ends_every_session(person, client):
    sign_in(person.user.email)
    forgot(client, person.user.email)
    code = last_code()
    assert reset(client, person.user.email, code).status_code == 200
    assert session_count(person) == 0
    assert person.client.get("/api/me").status_code == 401
    assert sign_in(person.user.email, NEW).status_code == 200
    assert reset(client, person.user.email, code, "a third password").status_code == 400


def test_five_wrong_reset_codes_end_the_code(person, client):
    forgot(client, person.user.email)
    code = last_code()
    wrong = f"{(int(code) + 1) % 1_000_000:06d}"
    for _ in range(5):
        assert reset(client, person.user.email, wrong).status_code == 400
    assert reset(client, person.user.email, code).status_code == 400
    assert sign_in(person.user.email).status_code == 200


def test_a_code_only_works_for_the_person_it_was_sent_to(person, other, client):
    forgot(client, person.user.email)
    assert reset(client, other.user.email, last_code()).status_code == 400
    assert sign_in(other.user.email).status_code == 200


def test_personal_email_is_saved_only_once_confirmed(person, client):
    person.client.post("/api/me/personal-email", json={"email": "Asha@Mail.example"})
    assert mailer.outbox[-1]["To"] == PERSONAL
    code = last_code()
    assert person.client.get("/api/me").json()["personal_email"] is None
    assert sign_in(PERSONAL).status_code == 401
    assert forgot(client, PERSONAL).status_code == 202
    assert len(mailer.outbox) == 1

    answer = person.client.post("/api/me/personal-email/verify", json={"code": code})
    assert answer.json()["personal_email"] == PERSONAL
    assert sign_in(PERSONAL.upper()).status_code == 200
    # The college address hears about it, in case it was someone else.
    assert mailer.outbox[-1]["To"] == person.user.email
    assert PERSONAL not in mailer.outbox[-1].get_content()


def test_graduates_can_reset_with_the_personal_email(person, client):
    add_personal(person)
    assert forgot(client, PERSONAL).status_code == 202
    assert mailer.outbox[-1]["To"] == PERSONAL
    assert reset(client, PERSONAL, last_code()).status_code == 200
    assert sign_in(PERSONAL, NEW).status_code == 200


def test_unknown_personal_addresses_get_the_same_answer_and_no_email(person, client, monkeypatch):
    add_personal(person)
    mailer.outbox.clear()
    known, unknown = forgot(client, PERSONAL), forgot(client, "nobody@mail.example")
    assert (known.status_code, known.text) == (unknown.status_code, unknown.text)
    assert [m["To"] for m in mailer.outbox] == [PERSONAL]

    def fail(*args, **kwargs):
        raise OSError

    monkeypatch.setattr(mailer, "send_email", fail)
    known, unknown = forgot(client, PERSONAL), forgot(client, "nobody@mail.example")
    assert (known.status_code, known.text) == (unknown.status_code, unknown.text)


@pytest.mark.parametrize("email", ["asha2@college.example", "asha@alumni.college.example"])
def test_personal_email_cannot_be_a_college_one(person, email):
    answer = person.client.post("/api/me/personal-email", json={"email": email})
    assert answer.status_code == 400
    assert mailer.outbox == []


def test_personal_email_belongs_to_one_account(person, other):
    add_personal(person)
    fresh = other.client.post("/api/me/personal-email", json={"email": "new@mail.example"})
    taken = other.client.post("/api/me/personal-email", json={"email": PERSONAL})
    assert (taken.status_code, taken.text) == (fresh.status_code, fresh.text)
    assert "already linked" in mailer.outbox[-1]["Subject"]
    assert other.client.get("/api/me").json()["personal_email"] is None


def test_two_people_confirming_the_same_address(person, other):
    codes = {}
    for one in (person, other):
        one.client.post("/api/me/personal-email", json={"email": PERSONAL})
        codes[one.id] = last_code()
    path = "/api/me/personal-email/verify"
    assert person.client.post(path, json={"code": codes[person.id]}).status_code == 200
    assert other.client.post(path, json={"code": codes[other.id]}).status_code == 409
    assert sign_in(PERSONAL).json()["user"]["id"] == str(person.id)


def test_removing_the_personal_email_ends_its_use(person, client):
    add_personal(person)
    forgot(client, PERSONAL)
    code = last_code()
    assert person.client.delete("/api/me/personal-email").json()["personal_email"] is None
    assert sign_in(PERSONAL).status_code == 401
    assert reset(client, PERSONAL, code).status_code == 400
    assert reset(client, person.user.email, code).status_code == 400
    with system_session() as session:
        assert session.scalars(select(EmailCode)).all() == []


def test_replacing_the_personal_email_drops_the_old_one(person):
    add_personal(person)
    ratelimit.reset()
    assert add_personal(person, "asha.new@mail.example").status_code == 200
    assert sign_in(PERSONAL).status_code == 401
    assert sign_in("asha.new@mail.example").status_code == 200


def test_personal_email_mail_failure_is_reported(person, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError

    monkeypatch.setattr(mailer, "send_email", fail)
    answer = person.client.post("/api/me/personal-email", json={"email": PERSONAL})
    assert answer.status_code == 503
    monkeypatch.undo()
    assert add_personal(person).status_code == 200


def test_admins_made_on_the_server_can_have_any_address(client):
    with system_session() as session:
        session.add(
            User(
                email="Root@Admin.example",
                email_verified_at=clock.now(),
                password_hash=security.hash_password(PASSWORD),
                role="admin",
                consent_version="server-setup",
                consent_at=clock.now(),
            )
        )
        session.commit()
    assert sign_in("root@admin.example").status_code == 200
    forgot(client, "root@admin.example")
    assert reset(client, "root@admin.example", last_code()).status_code == 200
