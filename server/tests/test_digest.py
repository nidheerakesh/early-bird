import smtplib
from datetime import date, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, text, update

from app import clock, mailer
from app.config import get_settings
from app.db import system_session
from app.digest import content, service
from app.digest.service import alert_admin, send_daily_digests
from app.models import Application, DigestLog, JobState, Opening, User
from app.openings.service import DigestOpenings

DAY = date(2027, 1, 5)


def opening(role="ML Intern", **values) -> Opening:
    values = {
        "id": uuid4(),
        "dedupe_key": str(uuid4()),
        "type": "internship",
        "status": "open",
        "organisation": "Example Labs",
        "role": role,
        "location": "Kochi",
        "official_url": "https://jobs.example/1",
        "eligible_batches": [2028],
        "eligible_branches": [],
        "eligible_semesters": [],
        "min_cpi": None,
        "dates_expected": False,
        "is_unpaid": False,
        **values,
    }
    if values.get("deadline"):
        values.setdefault("dates_source_url", "https://jobs.example/1")
    return Opening(**values)


@pytest.fixture
def found(monkeypatch):
    """What the openings part would answer, by user. Records what it was asked."""

    class Found(dict):
        asked: list = []

    answers = Found()
    answers.asked = []

    def fake(session, user_id, since):
        assert session.info["user_id"] == str(user_id)
        answers.asked.append((user_id, since))
        answer = answers.get(user_id, DigestOpenings())
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(service, "openings_for_digest", fake)
    return answers


def opt_in(*people, **values):
    with system_session() as session:
        for one in people:
            session.execute(
                update(User).where(User.id == one.id).values(digest_enabled=True, **values)
            )
        session.commit()


def log_rows(person):
    with person.session() as session:
        return session.scalars(select(DigestLog).order_by(DigestLog.digest_date)).all()


def body(message, kind="plain") -> str:
    return message.get_body((kind,)).get_content()


def test_sends_to_people_who_asked_for_it_only(person, other, found):
    found[person.id] = found[other.id] = DigestOpenings(new=[opening()])
    opt_in(person)
    assert send_daily_digests(DAY) == 1
    [message] = mailer.outbox
    assert message["To"] == "asha@college.example"
    assert get_settings().app_name in message["Subject"]
    assert "ML Intern at Example Labs" in body(message)
    assert log_rows(other) == []


def test_unverified_people_get_nothing(person, found):
    found[person.id] = DigestOpenings(new=[opening()])
    opt_in(person, email_verified_at=None)
    assert send_daily_digests(DAY) == 0


def test_personal_email_is_used_when_set(person, found):
    found[person.id] = DigestOpenings(new=[opening()])
    opt_in(person, personal_email="asha@home.example")
    send_daily_digests(DAY)
    assert mailer.outbox[0]["To"] == "asha@home.example"


def test_second_run_on_the_same_day_sends_nothing(person, found):
    found[person.id] = DigestOpenings(new=[opening()])
    opt_in(person)
    assert [send_daily_digests(DAY), send_daily_digests(DAY)] == [1, 0]
    assert send_daily_digests(DAY + timedelta(days=1)) == 1
    assert len(mailer.outbox) == 2


def test_nothing_to_say_is_recorded_without_an_email(person, found):
    opt_in(person)
    before = clock.now()
    assert send_daily_digests(DAY) == 0
    assert mailer.outbox == []
    assert log_rows(person)[0].sent_at >= before


def test_starts_from_the_previous_digest_or_a_day_ago(person, found):
    opt_in(person)
    send_daily_digests(DAY)
    send_daily_digests(DAY + timedelta(days=1))
    first, second = (since for _, since in found.asked)
    assert abs(first - (clock.now() - timedelta(hours=24))) < timedelta(minutes=1)
    assert second == log_rows(person)[0].sent_at


def test_a_long_pause_does_not_bring_back_old_openings(person, found):
    opt_in(person)
    with person.session() as session:
        long_ago = clock.now() - timedelta(days=90)
        session.add(DigestLog(user_id=person.id, digest_date=date(2026, 10, 1), sent_at=long_ago))
        session.commit()
    send_daily_digests(DAY)
    assert found.asked[0][1] > clock.now() - timedelta(days=8)


def test_crash_while_sending_never_sends_twice_and_loses_no_openings(person, found, monkeypatch):
    found[person.id] = DigestOpenings(new=[opening()])
    opt_in(person)

    def crash(*_args):
        raise KeyboardInterrupt  # Not caught by anything, like the server being stopped

    with monkeypatch.context() as patch:
        patch.setattr(mailer, "send_email", crash)
        with pytest.raises(KeyboardInterrupt):
            send_daily_digests(DAY)
    assert send_daily_digests(DAY) == 0
    assert mailer.outbox == []
    assert send_daily_digests(DAY + timedelta(days=1)) == 1
    first, second = (since for _, since in found.asked)
    assert second == first


@pytest.mark.parametrize("where", ["gathering", "sending"])
def test_one_failure_does_not_stop_the_rest(person, other, found, monkeypatch, caplog, where):
    found[other.id] = DigestOpenings(new=[opening()])
    found[person.id] = ValueError("private") if where == "gathering" else found[other.id]
    opt_in(person, other)
    real = mailer.send_email

    def flaky(to, *rest):
        if to.startswith("asha"):
            raise smtplib.SMTPRecipientsRefused({to: (550, b"no")})
        real(to, *rest)

    monkeypatch.setattr(mailer, "send_email", flaky)
    assert send_daily_digests(DAY) == 1
    assert [m["To"] for m in mailer.outbox] == ["bilal@college.example"]
    assert "asha" not in caplog.text and "private" not in caplog.text


def test_no_transaction_is_open_while_sending(person, found, monkeypatch, raw_sql):
    found[person.id] = DigestOpenings(new=[opening()])
    opt_in(person)
    seen = []

    def look(*_args):
        seen.append(
            raw_sql(
                "SELECT pid FROM pg_stat_activity WHERE datname = current_database() "
                "AND state LIKE 'idle in transaction%'"
            )
        )

    monkeypatch.setattr(mailer, "send_email", look)
    send_daily_digests(DAY)
    assert seen == [[]]


def test_groups_limits_and_labels(person, found):
    soon = opening("Closing Role", deadline=DAY + timedelta(days=2), eligible_batches=[])
    found[person.id] = DigestOpenings(
        new=[
            opening("Unpaid Role", is_unpaid=True),
            opening("Expected Role", dates_expected=True, deadline=date(2027, 3, 1)),
            *(opening(f"Role {n}") for n in range(16)),
            soon,
        ],
        closing_soon=[soon],
    )
    opt_in(person)
    send_daily_digests(DAY)
    plain, html = body(mailer.outbox[0]), body(mailer.outbox[0], "html")
    for text_ in (plain, html):
        assert text_.index("New for you") < text_.index("Closing soon")
        assert "Kochi. Unpaid" in text_
        assert "Deadline 1 Mar 2027 (Expected" in text_
        assert "and 3 more in the app" in text_
        assert text_.count("Closing Role") == 1
        assert "Deadline 7 Jan 2027. Eligibility unclear, check the page. New" in text_
        assert "Settings" in text_
    assert plain.count("Eligibility unclear") == 1
    assert "<img" not in html


def test_saved_deadlines_are_the_users_own_and_within_a_week(person, other, found):
    listed = opening("Tracked", deadline=DAY + timedelta(days=3), dates_expected=True)
    with system_session() as session:
        session.add(listed)
        session.commit()
    rows = [
        (person, "Today", DAY, "saved"),
        (person, "Week", DAY + timedelta(days=7), "saved"),
        (person, "Later", DAY + timedelta(days=8), "saved"),
        (person, "Past", DAY - timedelta(days=1), "saved"),
        (person, "Sent", DAY, "applied"),
        (other, "Theirs", DAY, "saved"),
    ]
    for who, role, deadline, status in rows:
        with who.session() as session:
            session.add(
                Application(
                    user_id=who.id,
                    organisation="Example",
                    role=role,
                    status=status,
                    deadline=deadline,
                    link="javascript:alert(1)",
                )
            )
            session.commit()
    with person.session() as session:
        session.add(
            Application(
                user_id=person.id, organisation="Example", role="Tracked", opening_id=listed.id
            )
        )
        session.commit()
    found[person.id] = DigestOpenings(closing_soon=[listed])
    opt_in(person)
    send_daily_digests(DAY)
    plain = body(mailer.outbox[0])
    assert "Your saved deadlines" in plain and "Closing soon" not in plain
    order = [plain.index(role) for role in ("Today at", "Tracked at", "Week at")]
    assert order == sorted(order)
    assert "Deadline 8 Jan 2027 (Expected" in plain
    for missing in ("Later", "Past", "Sent", "Theirs", "javascript"):
        assert missing not in plain + body(mailer.outbox[0], "html")


def test_site_text_cannot_break_out(person, found):
    found[person.id] = DigestOpenings(
        new=[
            opening(
                "<script>alert(1)</script>\n\nClosing soon\n- Fake",
                organisation='"><img src=x>',
                location="A\r\nBcc: x@evil.example",
                official_url='https://jobs.example/"onclick="x',
            ),
            opening("Plain", official_url="data:text/html,hi"),
        ]
    )
    opt_in(person)
    send_daily_digests(DAY)
    message = mailer.outbox[0]
    html = body(message, "html")
    assert "<script" not in html and "<img" not in html and "onclick" not in html
    assert "data:" not in html and message["Bcc"] is None
    assert "\nClosing soon" not in body(message)


@pytest.mark.parametrize(
    ("link", "kept"),
    [
        ("https://jobs.example/a?b=1&c=2", True),
        ("http://jobs.example/", True),
        ("https://jobs.example@evil.example/", False),
        ("https://", False),
        ("https://[bad/", False),
        ("//jobs.example/", False),
        ("https://jobs.example/\nx", False),
    ],
)
def test_only_plain_web_links(link, kept):
    assert content.web_link(link) == (link if kept else "")


def test_admin_alert(monkeypatch, database):
    alert_admin("Scan failed", "text")
    assert mailer.outbox == []
    monkeypatch.setattr(get_settings(), "admin_alert_email", "admin@college.example")
    for _ in range(6):
        alert_admin("Scan\r\nfailed", "Details")
    alert_admin("Something else", "Details")
    assert [m["Subject"].split(": ")[1] for m in mailer.outbox] == [
        *["Scan failed"] * 3,
        "Something else",
    ]
    assert mailer.outbox[0]["To"] == "admin@college.example"
    with system_session() as session:
        session.execute(
            text("UPDATE job_state SET value = jsonb_set(value, '{date}', '\"2020-01-01\"')")
        )
        session.commit()
    alert_admin("Scan failed", "Details")
    assert len(mailer.outbox) == 5
    with system_session() as session:
        assert session.get(JobState, service.ADMIN_ALERTS).value["counts"] == {"Scan failed": 1}


def test_failed_admin_alert_is_not_an_error(monkeypatch, database, caplog):
    monkeypatch.setattr(get_settings(), "admin_alert_email", "admin@college.example")

    def refuse(*_args):
        raise ConnectionRefusedError("admin@college.example")

    monkeypatch.setattr(mailer, "send_email", refuse)
    alert_admin("Scan failed", "text")
    assert "admin@college.example" not in caplog.text
