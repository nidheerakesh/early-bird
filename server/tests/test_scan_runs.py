"""Whole scans: what is recorded, what is saved, and that one source never harms another."""

from datetime import date

import httpx
import pytest
from sqlalchemy import select, text

from app import worker
from app.db import get_engine, system_session
from app.enums import ScanTrigger, SourceKind, SourceOutcome
from app.models import JobState, ScanResult, ScanRun, Source
from app.openings.drafts import SaveResult
from app.scanner import runner
from app.scanner.client import NEVER_OPEN, PoliteClient, host_of
from app.scanner.seeds import STARTING_SOURCES

JOBS = (
    '{"jobs": [{"id": 7, "title": "Software Intern", "location": {"name": "Pune, India"},'
    ' "absolute_url": "https://jobs.sample.example/7"}], "meta": {"total": 1}}'
)


class Web:
    """Answers for made-up boards: a text, a status, or an error for each board's name."""

    def __init__(self):
        self.boards = {}
        self.robots = {}
        self.requests = []
        self.during = None

    def __call__(self, request):
        self.requests.append(request)
        if self.during:
            self.during(request)
        if request.url.path == "/robots.txt":
            answer = self.robots.get(request.url.host, 404)
        else:
            answer = self.boards[request.url.path.split("/")[-2]]
        if isinstance(answer, BaseException):
            raise answer
        if isinstance(answer, int):
            return httpx.Response(answer)
        return httpx.Response(200, text=answer)


@pytest.fixture
def web(monkeypatch):
    web = Web()

    def make_client():
        transport = httpx.MockTransport(web)
        return PoliteClient("Bot/1", transport=transport, sleep=lambda _: None)

    monkeypatch.setattr(runner, "make_client", make_client)
    return web


@pytest.fixture
def saved(monkeypatch):
    """Stands in for saving, which is another part's work."""
    calls = []

    def save_openings(session, source, drafts, *, seen_at, complete, owner_user_id=None):
        assert session.info["system"] == "on"
        assert owner_user_id is None
        calls.append((source.name, drafts, complete))
        return SaveResult(added=len(drafts), skipped=2)

    monkeypatch.setattr(runner, "save_openings", save_openings)
    return calls


def add(name, *, kind=SourceKind.greenhouse, config=None, enabled=True, **values):
    with system_session() as session:
        source = Source(
            name=name,
            kind=kind,
            url="https://site.example/",
            config={"board": name} if config is None else config,
            enabled=enabled,
            **values,
        )
        session.add(source)
        session.commit()
        return source.id


def get(source_id):
    with system_session() as session:
        return session.get(Source, source_id)


def results(run_id):
    with system_session() as session:
        rows = session.scalars(select(ScanResult).where(ScanResult.run_id == run_id)).all()
        return {row.source.name: row for row in rows}


def test_a_scan_reads_enabled_sources_and_records_them(web, saved):
    web.boards = {"one": JOBS, "off": JOBS}
    one = add("one", last_error="Old trouble", paused_reason="Old reason")
    add("off", enabled=False)
    add("mail", kind=SourceKind.alert_email, config={"sender_domains": ["mail.example"]})
    run_id = runner.run_scan(ScanTrigger.manual)
    [(name, [draft], complete)] = saved
    assert (name, draft.external_id, complete) == ("one", "7", True)
    [row] = results(run_id).values()
    assert (row.outcome, row.added) == (SourceOutcome.ok, 1)
    assert "2 left out" in row.message
    source = get(one)
    assert source.last_success_at
    assert (source.last_error, source.paused_reason) == (None, None)
    assert source.robots_allowed is True
    assert source.robots_checked_at
    with system_session() as session:
        run = session.get(ScanRun, run_id)
        assert run.finished_at >= run.started_at
        assert run.trigger == ScanTrigger.manual


def test_scanning_twice_hands_over_the_same_openings(web, saved):
    web.boards = {"one": JOBS}
    add("one")
    runner.run_scan(ScanTrigger.scheduled)
    runner.run_scan(ScanTrigger.manual)
    assert saved[0] == saved[1]


def test_one_failing_source_never_stops_the_others(web, saved):
    web.boards = {
        "a": 500,
        "b": httpx.ConnectError("https://site.example/?key=hidden"),
        "c": "<html>",
        "d": ValueError("hidden"),
        "e": JOBS,
    }
    ids = {name: add(name) for name in web.boards}
    found = results(runner.run_scan(ScanTrigger.scheduled))
    assert [found[name].outcome for name in "abcde"] == ["failed"] * 4 + ["ok"]
    assert [name for name, *_ in saved] == ["e"]  # Nothing is saved, so nothing is closed
    for name in "abcd":
        source = get(ids[name])
        assert source.last_error == found[name].message
        assert source.last_error_at
        assert source.last_success_at is None
        assert source.enabled
        assert "hidden" not in source.last_error
        assert "http" not in source.last_error


def test_a_failed_save_leaves_nothing_half_done(web, saved, monkeypatch):
    def broken(session, source, drafts, **_):
        source.terms_note = "half done"
        session.flush()
        raise RuntimeError("hidden")

    monkeypatch.setattr(runner, "save_openings", broken)
    web.boards = {"one": JOBS}
    one = add("one")
    [row] = results(runner.run_scan(ScanTrigger.manual)).values()
    assert row.outcome == SourceOutcome.failed
    assert "hidden" not in row.message
    assert get(one).terms_note == ""


def test_a_source_that_robots_blocks_is_paused(web, saved):
    web.robots = {"boards-api.greenhouse.io": "User-agent: *\nDisallow: /v1/boards/one/"}
    web.boards = {"one": JOBS, "two": JOBS}
    one, two = add("one"), add("two")
    found = results(runner.run_scan(ScanTrigger.scheduled))
    assert (found["one"].outcome, found["two"].outcome) == ("blocked", "ok")
    source = get(one)
    assert not source.enabled
    assert "robots.txt" in source.paused_reason
    assert source.robots_allowed is False
    assert get(two).enabled
    assert set(results(runner.run_scan(ScanTrigger.scheduled))) == {"two"}


def test_unreadable_robots_fails_the_source_without_pausing_it(web, saved):
    web.robots = {"boards-api.greenhouse.io": 503}
    one = add("one")
    [row] = results(runner.run_scan(ScanTrigger.scheduled)).values()
    assert row.outcome == SourceOutcome.failed
    source = get(one)
    assert source.enabled
    assert source.robots_allowed is None
    assert saved == []


def test_a_source_without_its_key_is_skipped(web, saved):
    one = add("search", kind=SourceKind.jsearch, config={"queries": ["ml intern"]})
    add("later", kind=SourceKind.unstop, config={})
    found = results(runner.run_scan(ScanTrigger.scheduled))
    assert {row.outcome for row in found.values()} == {SourceOutcome.skipped}
    assert get(one).last_error is None
    assert web.requests == []


def test_a_second_scan_does_not_start_while_one_runs(web, saved, admin):
    web.boards = {"one": JOBS}
    add("one")
    seen = []

    def during(_request):
        seen.append(runner.run_scan(ScanTrigger.manual))
        seen.append(admin.client.post("/api/admin/scan-runs").json()["message"])

    web.during = during
    run_id = runner.run_scan(ScanTrigger.scheduled)
    assert seen[0] == run_id
    assert "running now" in seen[1]
    assert worker.get_state(worker.SCAN_REQUEST) is None
    with system_session() as session:
        assert len(session.scalars(select(ScanRun)).all()) == 1
        assert not runner.is_scanning(session)


def test_a_crash_keeps_what_finished_and_frees_the_lock(web, saved):
    web.boards = {"a": JOBS, "b": KeyboardInterrupt()}
    add("a")
    add("b")
    with pytest.raises(KeyboardInterrupt):
        runner.run_scan(ScanTrigger.scheduled)
    with system_session() as session:
        [run] = session.scalars(select(ScanRun)).all()
        assert run.finished_at is None
        assert not runner.is_scanning(session)
    assert set(results(run.id)) == {"a"}
    web.boards["b"] = JOBS
    assert runner.run_scan(ScanTrigger.manual) != run.id


def test_no_transaction_is_open_while_a_site_is_read(web, saved):
    web.boards = {"one": JOBS}
    add("one")
    counts = []

    def during(_request):
        with get_engine().connect() as connection:
            counts.append(
                connection.scalar(
                    text(
                        "SELECT count(*) FROM pg_stat_activity WHERE state LIKE 'idle in%' "
                        "AND datname = current_database() AND pid <> pg_backend_pid()"
                    )
                )
            )

    web.during = during
    runner.run_scan(ScanTrigger.manual)
    assert set(counts) == {0}


# --- Starting sources -------------------------------------------------------


def test_seeding_adds_each_source_once():
    assert runner.seed_sources() == len(STARTING_SOURCES)
    assert runner.seed_sources() == 0
    with system_session() as session:
        sources = session.scalars(select(Source)).all()
    assert {s.kind for s in sources} == set(SourceKind)
    assert {s.kind for s in sources if s.enabled} == {SourceKind.alert_email}
    assert all(s.terms_checked_on is None and s.terms_note for s in sources)
    adzuna = next(s for s in sources if s.kind == SourceKind.adzuna)
    assert (adzuna.attribution_label, bool(adzuna.attribution_url)) == ("Jobs by Adzuna", True)
    # The sites that forbid it are known only by their emails.
    for source in sources:
        if host_of(source.url).removeprefix("www.") in NEVER_OPEN:
            assert source.kind == SourceKind.alert_email


def test_seeding_keeps_an_admins_changes():
    runner.seed_sources()
    with system_session() as session:
        rubrik = session.scalar(select(Source).where(Source.name == "Rubrik"))
        rubrik.name, rubrik.enabled = "Rubrik careers", True
        rubrik.terms_checked_on = date(2027, 1, 2)
        adzuna = session.scalar(select(Source).where(Source.kind == SourceKind.adzuna))
        adzuna.config = {"queries": ["mine"]}
        session.delete(session.scalar(select(Source).where(Source.name == "CRED")))
        session.commit()
    assert runner.seed_sources() == 1
    with system_session() as session:
        assert session.scalar(select(Source).where(Source.name == "Rubrik")) is None
        kept = session.scalar(select(Source).where(Source.name == "Rubrik careers"))
        assert (kept.enabled, kept.terms_checked_on) == (True, date(2027, 1, 2))
        adzuna = session.scalar(select(Source).where(Source.kind == SourceKind.adzuna))
        assert adzuna.config == {"queries": ["mine"]}


# --- For admins -------------------------------------------------------------


def test_scan_history_is_newest_first(web, saved, admin, person):
    web.boards = {"b": JOBS, "A": 500}
    add("b")
    add("A")
    runner.run_scan(ScanTrigger.scheduled)
    last = runner.run_scan(ScanTrigger.manual)
    body = admin.client.get("/api/admin/scan-runs").json()
    assert [run["trigger"] for run in body] == ["manual", "scheduled"]
    assert body[0]["id"] == str(last)
    assert [r["source_name"] for r in body[0]["results"]] == ["A", "b"]
    assert body[0]["results"][1]["added"] == 1
    assert len(admin.client.get("/api/admin/scan-runs?limit=1").json()) == 1
    assert person.client.get("/api/admin/scan-runs").status_code == 403


def test_asking_for_a_scan_queues_only_one(admin, person, monkeypatch):
    assert person.client.post("/api/admin/scan-runs").status_code == 403
    first = admin.client.post("/api/admin/scan-runs")
    second = admin.client.post("/api/admin/scan-runs")
    assert (first.status_code, second.status_code) == (202, 202)
    assert "already" in second.json()["message"]
    with system_session() as session:
        assert len(session.scalars(select(JobState)).all()) == 1
    ran = []
    monkeypatch.setattr(worker, "run_scan", ran.append)
    monkeypatch.setattr(worker, "daily_due", lambda _: None)
    worker.tick()
    worker.tick()
    assert ran == [ScanTrigger.manual]
