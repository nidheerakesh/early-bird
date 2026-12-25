"""Cases that cross features: a scan, the alert mailbox, the digest and two people at once."""

import threading
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from conftest import PASSWORD
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from test_alerts_mailbox import FakeGmail, sample

from app import clock, mailer, worker
from app.alerts import mailbox
from app.alerts.service import poll_mailbox
from app.config import get_settings
from app.db import system_session, user_session
from app.digest.service import send_daily_digests
from app.enums import OpeningStatus, OpeningType, ScanTrigger
from app.main import app
from app.models import Opening, ScanResult, Source
from app.openings.drafts import OpeningDraft
from app.openings.saving import close_forgotten, save_openings
from app.scanner import runner
from app.scanner.client import PoliteClient

NOW = clock.now()
BOARD_JOB = "https://boards.greenhouse.io/acme/jobs/4567"


def add_source(name, kind, config=None, **values):
    with system_session() as session:
        source = Source(
            name=name,
            kind=kind,
            url="https://site.example/",
            config=config or {},
            **{"enabled": True, **values},
        )
        session.add(source)
        session.commit()
        return source


def seeded():
    runner.seed_sources()
    with system_session() as session:
        return {source.name: source for source in session.scalars(select(Source))}


def session_for(owner):
    return user_session(owner) if owner else system_session()


def save(source, drafts, seen_at=NOW, complete=False, owner=None):
    with session_for(owner) as session:
        save_openings(
            session,
            session.get(Source, source.id),
            drafts,
            seen_at=seen_at,
            complete=complete,
            owner_user_id=owner,
        )
        session.commit()


def draft(external_id, link, **values):
    usual = {
        "external_id": external_id,
        "type": OpeningType.internship,
        "organisation": "Acme",
        "role": "Software Intern",
        "official_url": link,
        "source_url": link,
        "location": "Pune, India",
    }
    return OpeningDraft(**{**usual, **values})


def listed(person, query=""):
    return person.client.get(f"/api/openings{query}").json()["items"]


# Alert emails


@pytest.mark.parametrize("name", ["linkedin", "naukri", "internshala", "unstop", "devpost"])
def test_every_kind_of_alert_reaches_the_list(person, monkeypatch, name):
    seeded()
    address = person.client.get("/api/alerts/forwarding").json()["address"]
    token = address.split("+")[1].split("@")[0]
    box = FakeGmail(sample(name, token))
    monkeypatch.setattr(get_settings(), "alert_mailbox_password", SecretStr("x"))
    monkeypatch.setattr(mailbox, "connect", lambda: box)
    poll_mailbox()
    assert listed(person, "?show_all=true")
    assert not box.everything()


# Sources, edited the way the desktop app does it: the whole config comes back


@pytest.mark.parametrize(
    ("name", "change"),
    [
        ("Rubrik", {"board": "rubrikinc"}),
        ("CRED", {"company": "credclub"}),
        ("JSearch", {"queries": ["x intern"]}),
        ("LinkedIn alerts", {"sender_domains": ["linkedin.com", "e.linkedin.com"]}),
        ("SURE, IIT Hyderabad", {"more_pages": ["https://www.iith.ac.in/news/2027/"]}),
    ],
)
def test_a_built_in_source_can_be_edited(admin, name, change):
    source = seeded()[name]
    answer = admin.client.patch(
        f"/api/admin/sources/{source.id}",
        json={
            "config": {**source.config, **change},
            "terms_checked_on": clock.today_ist().isoformat(),
        },
    )
    assert answer.status_code == 200, answer.text


def test_every_built_in_source_can_be_turned_on(admin):
    for name, source in seeded().items():
        answer = admin.client.patch(
            f"/api/admin/sources/{source.id}",
            json={"enabled": True, "terms_checked_on": clock.today_ist().isoformat()},
        )
        assert answer.status_code == 200, (name, answer.text)


def test_a_built_in_board_cannot_be_added_again(admin):
    seeded()
    answer = admin.client.post(
        "/api/admin/sources",
        json={"kind": "greenhouse", "name": "Rubrik two", "config": {"board": "rubrik"}},
    )
    assert answer.status_code == 409


# When an opening closes or becomes a new one


def test_a_finished_event_is_not_open(person):
    source = add_source("Events", "devfolio")
    hack = draft(
        "h",
        "https://h.devfolio.co/",
        type=OpeningType.hackathon,
        organisation="",
        role="Old Hack",
        event_start=date(2025, 1, 1),
        event_end=date(2025, 1, 3),
    )
    save(source, [hack], NOW - timedelta(days=300))
    save(source, [])
    assert listed(person) == []


@pytest.mark.parametrize(
    ("last_success", "enabled", "days_unseen", "closes"),
    [
        (NOW, True, 40, 1),
        (NOW, True, 20, 0),
        (NOW - timedelta(days=40), True, 40, 0),  # the source itself is failing
        (NOW - timedelta(days=40), False, 40, 1),
    ],
)
def test_an_opening_that_searches_stopped_showing_closes(
    database, last_success, enabled, days_unseen, closes
):
    source = add_source("Search", "jsearch", last_success_at=last_success, enabled=enabled)
    save(source, [draft("1", "https://a.example/jobs/12345")], NOW - timedelta(days=days_unseen))
    with system_session() as session:
        assert close_forgotten(session, None, NOW) == closes


def test_only_the_owners_session_closes_a_private_opening(person, other):
    source = add_source("Alerts", "alert_email", last_success_at=NOW)
    save(
        source,
        [draft("1", "https://a.example/jobs/12345")],
        NOW - timedelta(days=40),
        owner=person.id,
    )
    counts = []
    for owner in (None, other.id, person.id):
        with session_for(owner) as session:
            counts.append(close_forgotten(session, owner, NOW))
            session.commit()
    assert counts == [0, 0, 1]


def test_next_years_round_is_its_own_opening(person):
    source = add_source("Summer research", "surge")
    page = "https://surge.example/dates"

    def round_of(year, status, **values):
        return draft(
            f"surge-{year}",
            page,
            type=OpeningType.research,
            role="Summer research internship",
            opening_date=date(2026, 2, 1),
            deadline=date(2026, 2, 20),
            dates_source_url=page,
            is_official=True,
            status=status,
            **values,
        )

    save(source, [round_of(2026, OpeningStatus.closed)], datetime(2026, 3, 1, tzinfo=UTC), True)
    [old] = listed(person, "?show_all=true&status=closed")
    person.client.post(
        "/api/applications/from-opening", json={"opening_id": old["id"], "status": "applied"}
    )
    expected = round_of(2027, OpeningStatus.upcoming, dates_expected=True)
    for day in (1, 2):
        save(source, [expected], datetime(2026, 8, day, tzinfo=UTC), True)
    [new] = listed(person, "?show_all=true&status=upcoming")
    assert new["id"] != old["id"]
    assert new["application_status"] is None


def test_events_that_swap_dates_are_saved(database):
    source = add_source("Events", "devfolio")

    def night(name, day):
        return draft(
            name,
            f"https://{name}.devfolio.co/",
            type=OpeningType.hackathon,
            role="Hack Night",
            event_start=date(2027, 3, day),
        )

    save(source, [night("x", 1), night("y", 8)])
    save(source, [night("y", 1), night("x", 8)])
    save(source, [night("x", 1), night("y", 15)])
    with system_session() as session:
        starts = session.scalars(select(Opening.event_start).order_by(Opening.event_start)).all()
    assert starts == [date(2027, 3, 1), date(2027, 3, 15)]


def test_a_feed_that_is_suddenly_empty_says_so(database, monkeypatch):
    add_source("Board", "greenhouse", {"board": "acme"})
    jobs = [
        {
            "id": number,
            "title": f"Software Intern {number}",
            "location": {"name": "Pune, India"},
            "absolute_url": f"https://boards.greenhouse.io/acme/jobs/{number}",
        }
        for number in range(4000, 4006)
    ]

    def web(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, json={"jobs": jobs})

    monkeypatch.setattr(
        runner,
        "make_client",
        lambda: PoliteClient("Test/1", transport=httpx.MockTransport(web), sleep=lambda _: None),
    )
    runner.run_scan(ScanTrigger.manual)
    jobs.clear()
    run_id = runner.run_scan(ScanTrigger.manual)
    with system_session() as session:
        result = session.scalars(select(ScanResult).where(ScanResult.run_id == run_id)).one()
    assert "listed nothing" in result.message


# The digest and the daily run


def test_the_digest_names_a_saved_alert_opening_once(person):
    alerts = add_source("Alerts", "alert_email")
    board = add_source("Board", "greenhouse", {"board": "acme"})
    due = clock.today_ist() + timedelta(days=3)
    save(alerts, [draft("1", "https://www.linkedin.com/jobs/view/1234567/")], owner=person.id)
    [private] = listed(person)
    saved = person.client.post(
        "/api/applications/from-opening", json={"opening_id": private["id"]}
    ).json()
    person.client.patch(f"/api/applications/{saved['id']}", json={"deadline": due.isoformat()})
    save(
        board,
        [draft("1", BOARD_JOB, is_official=True, deadline=due, dates_source_url=BOARD_JOB)],
        complete=True,
    )
    person.client.patch("/api/me", json={"digest_enabled": True})
    send_daily_digests(clock.today_ist())
    text = mailer.outbox[-1].get_body(("plain",)).get_content()
    assert text.count("Software Intern at Acme") == 1


def test_a_restart_during_the_scan_does_not_lose_the_day(person, monkeypatch):
    class Killed(BaseException):
        """The container stops in the middle of the scan."""

    morning = clock.now().astimezone(clock.IST).replace(hour=7, minute=10).astimezone(UTC)
    monkeypatch.setattr(clock, "now", lambda: morning)
    person.client.patch("/api/me", json={"digest_enabled": True})
    save(add_source("Board", "greenhouse"), [draft("1", BOARD_JOB)], morning, True)

    def killed(_):
        raise Killed

    monkeypatch.setattr(worker, "run_scan", killed)
    for _ in range(worker.MOST_STARTS - 1):
        with pytest.raises(Killed):
            worker.tick()
    assert not mailer.outbox
    # The last start leaves the scan out, so a scan that always fails can't stop the emails.
    for _ in range(3):
        worker.tick()
    digests = [message for message in mailer.outbox if message["To"] == person.user.email]
    assert len(digests) == 1


# Odd input and two requests at once


def quiet_client(person):
    return TestClient(app, raise_server_exceptions=False, headers=person.client.headers)


NUL = "x\x00y"
LONE_SURROGATE = b'"\\ud800"'


@pytest.mark.parametrize(
    ("method", "path", "request_values"),
    [
        ("GET", "/api/openings", {"params": {"q": NUL}}),
        ("GET", "/api/openings", {"params": {"location": NUL}}),
        ("GET", "/api/openings", {"params": {"offset": 10**30}}),
        ("POST", "/api/source-suggestions", {"json": {"name": NUL, "url": "https://a.example"}}),
        (
            "POST",
            "/api/admin/sources",
            {"json": {"name": NUL, "kind": "jsearch", "config": {"queries": ["a"]}}},
        ),
        ("PUT", "/api/profile", {"content": b'{"cpi": NaN}'}),
        ("PUT", "/api/profile", {"content": b'{"branch": ' + LONE_SURROGATE + b"}"}),
        (
            "POST",
            "/api/applications",
            {"content": b'{"organisation": ' + LONE_SURROGATE + b', "role": "r"}'},
        ),
        (
            "POST",
            "/api/auth/signin",
            {"json": {"email": "a@college.example", "password": NUL, "client": "desktop"}},
        ),
    ],
)
def test_odd_input_is_refused(admin, method, path, request_values):
    client = quiet_client(admin)
    client.headers["Content-Type"] = "application/json"
    answer = client.request(method, path, **request_values)
    assert 400 <= answer.status_code < 500, answer.text


def test_two_requests_at_once_never_fail(admin, person, other):
    def together(calls):
        codes, gate = [], threading.Barrier(len(calls))

        def run(call):
            gate.wait()
            codes.append(call().status_code)

        threads = [threading.Thread(target=run, args=(call,)) for call in calls]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert len(codes) == len(calls)
        return codes

    board = {"name": "Acme", "kind": "greenhouse", "config": {"board": "acme"}}
    job = {"organisation": "Acme", "role": "Intern"}
    theirs = {"password": PASSWORD}
    pdf = {"file": ("cv.pdf", b"%PDF-1.4")}
    codes = [
        *together([lambda: quiet_client(admin).post("/api/admin/sources", json=board)] * 5),
        *together([lambda: quiet_client(person).put("/api/profile", json={"branch": "CSE"})] * 5),
        *together([lambda: quiet_client(person).get("/api/alerts/forwarding")] * 5),
        *together([lambda: quiet_client(person).post("/api/resumes", files=pdf)] * 5),
        *together([lambda: quiet_client(person).get("/api/openings")] * 25),
        *together(
            [lambda: quiet_client(other).post("/api/me/delete", json=theirs)]
            + [lambda: quiet_client(other).post("/api/applications", json=job)] * 5
        ),
    ]
    assert max(codes) < 500
