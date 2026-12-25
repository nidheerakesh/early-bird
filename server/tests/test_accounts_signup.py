"""Sign-up, email confirmation, and who controls an address that is not confirmed yet."""

import re
import threading
from datetime import timedelta
from uuid import uuid4

import pytest
from conftest import PASSWORD
from sqlalchemy import select, update

from app import clock, mailer, ratelimit
from app.accounts import passwords, privacy
from app.config import get_settings
from app.db import get_engine, system_session, user_session
from app.models import EmailCode, Profile, User

EMAIL = "dev@college.example"
MINE = "a long password of mine"
THEIRS = uuid4().hex


def sign_up(client, email=EMAIL, password=MINE, **changes):
    body = {
        "email": email,
        "password": password,
        "consent": True,
        "consent_version": privacy.VERSION,
    }
    return client.post("/api/auth/signup", json=body | changes)


def verify(client, code, email=EMAIL):
    return client.post("/api/auth/verify-email", json={"email": email, "code": code})


def sign_in(client, password=MINE, email=EMAIL):
    return client.post(
        "/api/auth/signin", json={"email": email, "password": password, "client": "desktop"}
    )


def last_code() -> str:
    return re.search(r"^(\d{6})$", mailer.outbox[-1].get_content(), re.M).group(1)


def wrong_code(right: str) -> str:
    return f"{(int(right) + 1) % 1_000_000:06d}"


def find(email=EMAIL) -> User | None:
    with system_session() as session:
        return session.scalar(select(User).where(User.email == email))


@pytest.fixture
def mail_down(monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("mail server unreachable")

    monkeypatch.setattr(mailer, "send_email", fail)


def test_sign_up_confirm_and_sign_in(client):
    assert sign_up(client).status_code == 202
    assert mailer.outbox[-1]["To"] == EMAIL
    assert find().email_verified_at is None
    assert sign_in(client).status_code == 403

    assert verify(client, last_code()).status_code == 200
    answer = sign_in(client)
    assert answer.status_code == 200
    body = answer.json()
    assert body["user"]["email"] == EMAIL
    assert body["user"]["role"] == "student"
    assert body["user"]["digest_enabled"] is False
    assert body["user"]["consent_version"] == privacy.VERSION
    client.headers["Authorization"] = f"Bearer {body['token']}"
    assert client.get("/api/me").json() == body["user"]
    with user_session(find().id) as session:
        assert len(session.scalars(select(Profile)).all()) == 1


@pytest.mark.parametrize(
    "email",
    [
        "dev@example.org",
        "dev@students.college.example",
        "dev@college.example.org",
        "dev@notcollege.example",
        "dev@colleqe.example",
        "dev@cоllege.example",  # The first "o" is Cyrillic
        "dev+college.example@mail.example",
    ],
)
def test_only_the_exact_college_domain_can_sign_up(client, email):
    answer = sign_up(client, email=email)
    assert answer.status_code == 400
    assert "@college.example" in answer.json()["detail"]
    assert mailer.outbox == []


def test_capital_letters_are_the_same_address(client):
    sign_up(client, email="Dev@College.Example")
    assert verify(client, last_code(), email="DEV@college.example").status_code == 200
    assert sign_in(client, email="dEv@COLLEGE.example").status_code == 200


@pytest.mark.parametrize("changes", [{"consent": False}, {"consent_version": "0"}])
def test_consent_to_the_current_policy_is_required(client, changes):
    assert sign_up(client, **changes).status_code == 400
    assert find() is None
    assert mailer.outbox == []


def test_short_password_is_refused(client):
    assert sign_up(client, password="too short").status_code == 422


def test_answers_do_not_say_whether_an_address_has_an_account(client, person):
    sign_up(client, email="waiting@college.example")
    mailer.outbox.clear()
    addresses = [person.user.email, "waiting@college.example", "nobody@college.example"]
    for path in ("resend-code", "forgot-password"):
        answers = [client.post(f"/api/auth/{path}", json={"email": a}) for a in addresses]
        assert {(a.status_code, a.text) for a in answers} == {(202, answers[0].text)}
        # One email each, so the time taken is alike too.
        assert [m["To"] for m in mailer.outbox] == addresses
        mailer.outbox.clear()
    answers = [sign_up(client, email=a) for a in addresses]
    assert {(a.status_code, a.text) for a in answers} == {(202, answers[0].text)}
    assert [m["To"] for m in mailer.outbox] == addresses

    answers = [sign_in(client, "wrong password here", a) for a in addresses]
    assert {(a.status_code, a.text) for a in answers} == {(401, answers[0].text)}
    answers = [verify(client, "000000", a) for a in ("nobody2@college.example", addresses[0])]
    assert {(a.status_code, a.text) for a in answers} == {(400, answers[0].text)}


def test_the_same_password_work_is_done_for_every_address(client, person, monkeypatch):
    sign_up(client, email="waiting@college.example")
    done = []
    for name in ("hash_password", "verify_password"):
        real = getattr(passwords.security, name)
        monkeypatch.setattr(
            passwords.security,
            name,
            lambda *a, real=real, name=name: (done.append(name), real(*a))[1],
        )

    def work(call, email):
        done.clear()
        call(email)
        return sorted(done)

    addresses = [person.user.email, "waiting@college.example", "nobody@college.example"]
    for call in (
        lambda email: sign_up(client, email=email),
        lambda email: sign_in(client, "wrong password here", email),
        lambda email: client.post("/api/auth/resend-code", json={"email": email}),
        lambda email: client.post("/api/auth/forgot-password", json={"email": email}),
    ):
        first, *rest = [work(call, email) for email in addresses]
        assert first
        assert rest == [first, first]


def test_existing_user_is_told_by_email_and_keeps_their_password(client, person):
    sign_up(client, email=person.user.email, password=THEIRS)
    assert "already" in mailer.outbox[-1]["Subject"]
    assert not re.search(r"^\d{6}$", mailer.outbox[-1].get_content(), re.M)
    assert sign_in(client, THEIRS, person.user.email).status_code == 401
    assert sign_in(client, PASSWORD, person.user.email).status_code == 200


@pytest.mark.parametrize("order", [(THEIRS, MINE), (MINE, THEIRS), (THEIRS, MINE, THEIRS)])
def test_a_stranger_cannot_choose_the_password_of_an_unconfirmed_address(client, order):
    for password in order:
        assert sign_up(client, password=password).status_code == 202
    answer = verify(client, last_code())
    assert answer.status_code == 200
    assert "Forgot password" in answer.json()["message"]
    assert sign_in(client, THEIRS).status_code == 401

    # The owner is not locked out: only they can read the code.
    client.post("/api/auth/forgot-password", json={"email": EMAIL})
    reset = {"email": EMAIL, "code": last_code(), "new_password": MINE}
    assert client.post("/api/auth/reset-password", json=reset).status_code == 200
    assert sign_in(client, MINE).status_code == 200
    assert sign_in(client, THEIRS).status_code == 401


def test_signing_up_again_with_the_same_password_keeps_it(client):
    sign_up(client)
    first = last_code()
    sign_up(client)
    second = last_code()
    if first != second:
        assert verify(client, first).status_code == 400
    assert verify(client, second).status_code == 200
    assert sign_in(client).status_code == 200


def test_one_caller_cannot_use_up_another_persons_tries(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "trusted_proxy", True)
    stranger = {"X-Forwarded-For": "192.0.2.1"}
    body = {"email": EMAIL}
    answers = [
        client.post("/api/auth/forgot-password", json=body, headers=stranger).status_code
        for _ in range(8)
    ]
    assert answers == [202] * 5 + [429] * 3
    client.headers["X-Forwarded-For"] = "192.0.2.2"
    assert sign_up(client).status_code == 202


def test_codes_are_limited_per_address_whoever_asks(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "trusted_proxy", True)
    answers = [
        client.post(
            "/api/auth/resend-code",
            json={"email": EMAIL},
            headers={"X-Forwarded-For": f"192.0.2.{n}"},
        ).status_code
        for n in range(14)
    ]
    assert answers == [202] * 12 + [429] * 2


def test_code_is_stored_only_as_a_slow_hash(client):
    sign_up(client)
    with system_session() as session:
        row = session.scalar(select(EmailCode))
    assert last_code() not in row.code_hash
    assert row.code_hash.startswith("$argon2id$")


def test_code_works_once(client):
    sign_up(client)
    assert verify(client, last_code()).status_code == 200
    assert verify(client, last_code()).status_code == 400


def test_code_expires(client):
    sign_up(client)
    with system_session() as session:
        minutes = (session.scalar(select(EmailCode.expires_at)) - clock.now()) / timedelta(
            minutes=1
        )
        assert 19 < minutes <= 20
        session.execute(update(EmailCode).values(expires_at=clock.now()))
        session.commit()
    assert verify(client, last_code()).status_code == 400
    assert find().email_verified_at is None


def test_five_wrong_tries_end_a_code(client):
    sign_up(client)
    code = last_code()
    for _ in range(5):
        assert verify(client, wrong_code(code)).status_code == 400
    with system_session() as session:
        assert session.scalar(select(EmailCode.attempts)) == 5
    assert verify(client, code).status_code == 400

    client.post("/api/auth/resend-code", json={"email": EMAIL})
    assert verify(client, last_code()).status_code == 200


def test_the_fifth_try_still_counts(client):
    sign_up(client)
    for _ in range(4):
        verify(client, wrong_code(last_code()))
    assert verify(client, last_code()).status_code == 200


def test_tries_made_at_the_same_moment_all_count(client):
    sign_up(client)
    wrong = wrong_code(last_code())
    threads = [threading.Thread(target=verify, args=(client, wrong)) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    with system_session() as session:
        assert session.scalar(select(EmailCode.attempts)) == 5


def test_a_new_code_cancels_the_older_one(client):
    sign_up(client)
    old = last_code()
    client.post("/api/auth/resend-code", json={"email": EMAIL})
    if old != last_code():
        assert verify(client, old).status_code == 400
    assert verify(client, last_code()).status_code == 200


def test_a_reset_code_does_not_confirm_an_address_and_the_other_way_round(client, person):
    client.post("/api/auth/forgot-password", json={"email": person.user.email})
    assert verify(client, last_code(), person.user.email).status_code == 400
    sign_up(client)
    body = {"email": EMAIL, "code": last_code(), "new_password": THEIRS}
    assert client.post("/api/auth/reset-password", json=body).status_code == 400


def test_mail_failure_is_reported_and_leaves_nothing_behind(client, mail_down, monkeypatch):
    answer = sign_up(client, password=THEIRS)
    assert answer.status_code == 503
    assert "email could not be sent" in answer.json()["detail"]
    assert find() is None
    monkeypatch.undo()
    assert sign_up(client).status_code == 202
    assert verify(client, last_code()).status_code == 200
    assert sign_in(client).status_code == 200


def test_mail_failure_looks_the_same_for_every_college_address(client, person, mail_down):
    for path in ("resend-code", "forgot-password"):
        answers = [
            client.post(f"/api/auth/{path}", json={"email": email})
            for email in (person.user.email, "nobody@college.example")
        ]
        assert {(a.status_code, a.text) for a in answers} == {(503, answers[0].text)}


def test_no_database_connection_is_held_while_sending(client, person, monkeypatch):
    held = []
    monkeypatch.setattr(
        mailer, "send_email", lambda *a, **k: held.append(get_engine().pool.checkedout())
    )
    sign_up(client)
    sign_up(client, email=person.user.email)
    client.post("/api/auth/resend-code", json={"email": EMAIL})
    client.post("/api/auth/forgot-password", json={"email": person.user.email})
    person.client.post("/api/me/personal-email", json={"email": "asha@mail.example"})
    assert held == [0] * 5


def test_unconfirmed_sign_ups_are_forgotten_after_a_week(client, person):
    for name in ("old", "recent"):
        sign_up(client, email=f"{name}@college.example")
    old, recent = find("old@college.example"), find("recent@college.example")
    week_ago = clock.now() - timedelta(days=8)
    with system_session() as session:
        session.execute(
            update(User).where(User.id.in_([old.id, person.id])).values(created_at=week_ago)
        )
        session.execute(
            update(EmailCode).where(EmailCode.user_id == old.id).values(expires_at=week_ago)
        )
        session.commit()
    ratelimit.reset()
    sign_up(client)
    assert find("old@college.example") is None
    with user_session(old.id) as session:
        assert session.scalars(select(Profile)).all() == []
    assert find("recent@college.example").id == recent.id
    assert find(person.user.email).id == person.id


def test_too_large_a_request_is_stopped(client):
    answer = client.post("/api/auth/signin", content=b"x" * 70_000)
    assert answer.status_code == 413
    answer = client.post("/api/auth/signin", content=(b"x" * 1000 for _ in range(70)))
    assert answer.status_code == 413


def test_privacy_policy_is_open_and_filled_in(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "app_name", "Example Tracker")
    body = client.get("/api/privacy").json()
    assert body["version"] == privacy.VERSION
    assert "Example Tracker" in body["text"]
    assert "@college.example" in body["text"]
    assert "{" not in body["text"]
    assert "EarlyBird" not in privacy._FILE.read_text()
