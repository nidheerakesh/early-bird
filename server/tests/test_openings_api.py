"""The list, corrections, sources, suggestions and the morning email's selection."""

import time
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import event, select

from app import clock
from app.db import get_engine, system_session
from app.models import Application, Opening, OpeningSource, Source
from app.openings.drafts import OpeningDraft
from app.openings.saving import save_openings
from app.openings.service import openings_for_digest

NOW = datetime(2027, 1, 10, 3, 0, tzinfo=UTC)
TODAY = date(2027, 1, 10)
PAGE = "https://acme.example/dates"


@pytest.fixture(autouse=True)
def fixed_now(monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: NOW)


def add_source(name="Acme careers", kind="greenhouse", **kwargs):
    with system_session() as session:
        source = Source(name=name, kind=kind, url="https://feeds.example", **kwargs)
        session.add(source)
        session.commit()
        return source.id


def add(owner=None, source=None, official=True, **kwargs):
    """One opening straight into the table. Returns its id."""
    number = uuid4().hex[:8]
    values = {
        "dedupe_key": number,
        "type": "job",
        "status": "open",
        "organisation": "Acme",
        "role": "Software Engineer",
        "role_category": "software",
        "official_url": f"https://acme.example/jobs/{number}",
        "first_seen_at": NOW,
        "owner_user_id": owner.id if owner else None,
        **kwargs,
    }
    if values.get("deadline"):
        values.setdefault("dates_source_url", PAGE)
    with owner.session() if owner else system_session() as session:
        row = Opening(**values)
        if source:
            row.sources.append(
                OpeningSource(
                    source_id=source, external_id=number, url=row.official_url, is_official=official
                )
            )
        session.add(row)
        session.commit()
        return row.id


def page(person, **params):
    response = person.client.get("/api/openings", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def roles(person, **params):
    return [item["role"] for item in page(person, **params)["items"]]


def track(person, opening_id, status="saved"):
    with person.session() as session:
        row = Application(
            user_id=person.id, opening_id=opening_id, organisation="A", role="R", status=status
        )
        session.add(row)
        session.commit()
        return str(row.id)


# --- The list ------------------------------------------------------------------


def test_filters(person):
    add(role="Intern A", type="internship", location="Bengaluru, India")
    add(role="Remote B", work_mode="remote", role_category="ml", organisation="Beta_Works")
    add(role="Hack C", type="hackathon", status="upcoming", role_category="other")
    add(role="Closed D", status="closed", location="Pune")
    assert set(roles(person)) == {"Intern A", "Remote B", "Hack C"}
    assert roles(person, type="internship") == ["Intern A"]
    assert set(roles(person, type=["internship", "hackathon"])) == {"Intern A", "Hack C"}
    assert roles(person, status="closed") == ["Closed D"]
    assert set(roles(person, status=["closed", "upcoming"])) == {"Closed D", "Hack C"}
    assert roles(person, role_category="ml") == ["Remote B"]
    assert roles(person, work_mode="remote") == ["Remote B"]
    assert roles(person, location="bangalore") == ["Intern A"]
    assert roles(person, location="India") == ["Intern A"]
    assert roles(person, location="remote") == ["Remote B"]
    assert roles(person, q="beta remote") == ["Remote B"]
    assert roles(person, q="a_w") == ["Remote B"]
    assert roles(person, q="%") == []


def test_the_india_filter_knows_its_cities(person):
    add(role="City only", location="Kochi")
    add(role="Abroad", location="Indiana")
    assert roles(person, location="India") == ["City only"]


def test_sorting(person):
    add(role="Undated", first_seen_at=NOW)
    add(role="Later", deadline=date(2027, 3, 1), first_seen_at=NOW - timedelta(days=1))
    add(role="Sooner", deadline=date(2027, 2, 1), first_seen_at=NOW - timedelta(days=2))
    add(
        role="Last year",
        deadline=date(2026, 3, 1),
        dates_expected=True,
        status="upcoming",
        first_seen_at=NOW - timedelta(days=3),
    )
    assert roles(person) == ["Sooner", "Later", "Undated", "Last year"]
    assert roles(person, sort="newest") == ["Undated", "Later", "Sooner", "Last year"]
    assert roles(person, deadline_before="2027-02-01") == ["Sooner"]


def test_a_passed_deadline_reads_as_closed_between_scans(person, monkeypatch):
    id_ = add(role="Ends today", deadline=TODAY)
    assert roles(person) == ["Ends today"]
    # 18:29 UTC is still the 10th in India; 18:31 is the 11th.
    monkeypatch.setattr(clock, "now", lambda: datetime(2027, 1, 10, 18, 29, tzinfo=UTC))
    assert roles(person) == ["Ends today"]
    monkeypatch.setattr(clock, "now", lambda: datetime(2027, 1, 10, 18, 31, tzinfo=UTC))
    assert roles(person) == []
    assert roles(person, status="closed") == ["Ends today"]
    assert person.client.get(f"/api/openings/{id_}").json()["status"] == "closed"


def test_ineligible_ones_are_hidden_and_counted(person):
    add(role="Mine", eligible_batches=[2028])
    add(role="Unclear")
    add(role="Not mine", eligible_batches=[2027])
    add(role="Not mine either", eligible_batches=[2027], type="internship")
    body = page(person)
    assert {i["role"]: i["eligibility"] for i in body["items"]} == {
        "Mine": "eligible",
        "Unclear": "unclear",
    }
    assert (body["total"], body["hidden_ineligible"]) == (2, 2)
    assert page(person, type="internship")["hidden_ineligible"] == 1
    everything = page(person, show_all=True)
    assert (everything["total"], everything["hidden_ineligible"]) == (4, 0)
    hidden = next(i for i in everything["items"] if i["role"] == "Not mine")
    assert hidden["eligibility_reason"] == "For the 2027 batch; you are 2028"


def test_pages_do_not_overlap(person):
    for n in range(7):
        add(role=f"R{n}", eligible_batches=[2027] if n == 3 else [])
    seen = [r for offset in (0, 3, 6) for r in roles(person, limit=3, offset=offset)]
    assert sorted(seen) == ["R0", "R1", "R2", "R4", "R5", "R6"]
    assert page(person, limit=3)["total"] == 6


def test_sources_official_first_with_attribution(person):
    adzuna = add_source("A search", "adzuna")
    official = add_source("Z careers")
    id_ = add(source=official)
    with system_session() as session:
        session.add(
            OpeningSource(
                opening_id=id_, source_id=adzuna, external_id="1", url="https://search.example/1"
            )
        )
        session.commit()
    sources = page(person)["items"][0]["sources"]
    assert [s["source_name"] for s in sources] == ["Z careers", "A search"]
    assert sources[1]["attribution_label"] == "Jobs by Adzuna"
    assert sources[1]["attribution_url"].startswith("https://www.adzuna.")


def test_shows_the_callers_own_application_only(person, other):
    id_ = add()
    mine = track(person, id_, "applied")
    item = page(person)["items"][0]
    assert (item["application_id"], item["application_status"]) == (mine, "applied")
    assert page(other)["items"][0]["application_id"] is None


# --- Private openings -------------------------------------------------------


def test_private_openings_never_leak(person, other, admin):
    id_ = add(owner=person, role="Secret")
    assert page(person)["items"][0]["is_private"] is True
    for someone in (other, admin):
        assert page(someone, show_all=True)["total"] == 0
        assert someone.client.get(f"/api/openings/{id_}").status_code == 404
    refused = admin.client.patch(f"/api/admin/openings/{id_}", json={"role": "x"})
    assert refused.status_code == 404
    # Not even the admin's own: corrections are for the shared list.
    own = add(owner=admin)
    assert admin.client.patch(f"/api/admin/openings/{own}", json={"role": "x"}).status_code == 404
    assert person.client.get(f"/api/openings/{id_}").json()["role"] == "Secret"


@pytest.mark.parametrize(
    "shared",
    [
        {"dedupe_key": "same"},
        {"official_url": "http://www.alerts.example/view/991", "role": "SWE"},
        {
            "organisation": "Acme Ltd",
            "location": "Bangalore",
            "dedupe_key": "job|acme|software engineer||acme.example/9",
        },
    ],
)
def test_a_private_copy_hides_behind_the_shared_one(person, shared):
    private = add(
        owner=person,
        dedupe_key="same",
        location="Bengaluru",
        official_url="https://alerts.example/view/991/",
    )
    assert page(person)["total"] == 1
    application = track(person, private, "applied")
    id_ = add(**shared)
    (item,) = page(person)["items"]
    assert (item["id"], item["is_private"]) == (str(id_), False)
    # What the user did with the private copy still shows.
    assert (item["application_id"], item["application_status"]) == (application, "applied")
    with person.session() as session:
        digest = openings_for_digest(session, person.id, NOW - timedelta(days=1))
        assert digest.new == []


def test_a_different_private_opening_stays(person):
    add(location="Pune")
    add(owner=person, location="Bengaluru")
    assert page(person)["total"] == 2


def test_a_shared_link_from_any_source_hides_the_private_copy(person):
    search = add_source("Search", "jsearch")
    id_ = add(role="Platform Engineer", source=search, official=False)
    link = "https://www.linkedin.com/jobs/view/swe-at-acme-5551234"
    with system_session() as session:
        session.scalars(select(OpeningSource)).one().url = link
        session.commit()
    add(owner=person, role="SWE", official_url=link)
    assert [i["id"] for i in page(person)["items"]] == [str(id_)]


# --- Speed ---------------------------------------------------------------------


def test_two_thousand_openings_list_quickly(person):
    board = add_source()
    drafts = [
        OpeningDraft(
            external_id=str(n),
            type="job",
            organisation=f"Company {n % 90}",
            role=f"Software Engineer {n}a",
            official_url=f"https://jobs.example/{n}",
            source_url=f"https://jobs.example/{n}",
            is_official=True,
            location="Pune, India",
            eligible_batches=[2027 + n % 3],
            eligible_branches=["CSE", "ECE"],
        )
        for n in range(2000)
    ]
    with system_session() as session:
        source = session.get(Source, board)
        assert save_openings(
            session, source, drafts, seen_at=clock.now(), complete=True
        ).added == len(drafts)
        session.commit()
    # Its organisation is on the shared list too, so the two are compared.
    add(owner=person, organisation="Company 1", role="Another role")

    statements = []
    engine = get_engine()

    def count(_conn, _cursor, statement, *_):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", count)
    try:
        page(person, limit=1)  # The first call of the hour also renews the sign-in
        statements.clear()
        page(person, limit=5)
        few = len(statements)
        statements.clear()
        started = time.perf_counter()
        body = page(person, limit=200)
        took = time.perf_counter() - started
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert body["total"] + body["hidden_ineligible"] == 2001
    assert len(statements) == few
    assert took < 2


# --- Corrections -----------------------------------------------------------------


def test_correction_is_recorded_and_shown(admin, person):
    id_ = add(source=add_source(), stipend="10", min_cpi=7)
    body = {"organisation": "Acme Labs", "min_cpi": None, "stipend": None, "eligible_batches": None}
    response = admin.client.patch(f"/api/admin/openings/{id_}", json=body)
    assert response.status_code == 200, response.text
    shown = response.json()
    assert (shown["organisation"], shown["min_cpi"], shown["stipend"]) == ("Acme Labs", None, "")
    with system_session() as session:
        row = session.get(Opening, id_)
        assert row.corrected_fields == ["eligible_batches", "min_cpi", "organisation", "stipend"]
    more = admin.client.patch(f"/api/admin/openings/{id_}", json={"role": "SDE"})
    assert more.status_code == 200
    with system_session() as session:
        assert "role" in session.get(Opening, id_).corrected_fields
        assert "stipend" in session.get(Opening, id_).corrected_fields
    assert person.client.patch(f"/api/admin/openings/{id_}", json={}).status_code == 403


@pytest.mark.parametrize(
    "body",
    [
        {"organisation": None},
        {"official_url": None},
        {"official_url": "javascript:alert(1)"},
        {"deadline": "2027-05-01"},
        {"deadline": "2027-05-01", "opening_date": "2027-06-01", "dates_source_url": PAGE},
        {"min_cpi": 11},
        {"eligible_semesters": [13]},
        {"eligible_batches": [28]},
        {"team_size_min": 5, "team_size_max": 2},
        {"unknown": 1},
    ],
)
def test_bad_corrections_change_nothing(admin, body):
    id_ = add()
    assert admin.client.patch(f"/api/admin/openings/{id_}", json=body).status_code == 422
    with system_session() as session:
        assert session.get(Opening, id_).corrected_fields == []


def test_extending_a_passed_deadline_reopens(admin, person):
    id_ = add(source=add_source(), deadline=TODAY - timedelta(days=1), status="closed")
    response = admin.client.patch(f"/api/admin/openings/{id_}", json={"deadline": "2027-02-01"})
    assert response.json()["status"] == "open"


def test_an_admins_open_beats_a_passed_deadline(admin, person):
    id_ = add(deadline=TODAY - timedelta(days=1))
    assert page(person)["total"] == 0
    admin.client.patch(f"/api/admin/openings/{id_}", json={"status": "open"})
    assert page(person)["total"] == 1


# --- Sources ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "config", "url"),
    [
        (
            "greenhouse",
            {"board": "acme"},
            "https://boards-api.greenhouse.io/v1/boards/acme/jobs",
        ),
        ("lever", {"company": "acme-labs"}, "https://api.lever.co/v0/postings/acme-labs"),
        ("jsearch", {"queries": ["ml intern"]}, "https://jsearch.p.rapidapi.com/search"),
        ("adzuna", {"queries": ["sde"]}, "https://api.adzuna.com/v1/api/jobs/in/search/1"),
        ("alert_email", {"sender_domains": ["Alerts.Example.com"]}, "https://alerts.example.com"),
    ],
)
def test_add_source(admin, kind, config, url):
    response = admin.client.post(
        "/api/admin/sources", json={"name": "New", "kind": kind, "config": config}
    )
    assert response.status_code == 201, response.text
    source = response.json()
    assert (source["url"], source["enabled"]) == (url, False)
    assert source["attribution_label"] == ("Jobs by Adzuna" if kind == "adzuna" else None)
    assert [s["name"] for s in admin.client.get("/api/admin/sources").json()] == ["New"]


@pytest.mark.parametrize(
    ("kind", "config"),
    [
        ("greenhouse", {"board": "acme/../../x"}),
        ("greenhouse", {"board": "evil.example/x"}),
        ("greenhouse", {"board": "acme?x=1"}),
        ("greenhouse", {"board": "a\nb"}),
        ("greenhouse", {"board": ""}),
        ("greenhouse", {"board": 5}),
        ("greenhouse", {"company": "acme"}),
        ("greenhouse", {"board": "acme", "url": "https://evil.example"}),
        ("lever", {"company": "a@b"}),
        ("lever", {}),
        ("jsearch", {"queries": []}),
        ("jsearch", {"queries": "ml"}),
        ("adzuna", {"queries": [""]}),
        ("adzuna", {"queries": ["x" * 101]}),
        ("alert_email", {"sender_domains": ["https://x.example"]}),
        ("alert_email", {"sender_domains": ["localhost"]}),
        ("alert_email", {"sender_domains": ["gmail.com"]}),
        ("gsoc", {}),
        ("unstop", {}),
    ],
)
def test_add_source_refuses(admin, kind, config):
    response = admin.client.post(
        "/api/admin/sources", json={"name": "New", "kind": kind, "config": config}
    )
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


def test_names_and_boards_are_not_added_twice(admin):
    def post(name, board):
        body = {"name": name, "kind": "greenhouse", "config": {"board": board}}
        return admin.client.post("/api/admin/sources", json=body).status_code

    assert post("Acme", "acme") == 201
    assert post("acme", "other") == 409
    assert post("Acme again", "ACME") == 409


def test_turning_a_source_on(admin, person):
    id_ = add_source(paused_reason="robots.txt blocks the page")
    url = f"/api/admin/sources/{id_}"
    refused = admin.client.patch(url, json={"enabled": True})
    assert refused.status_code == 422
    assert "terms" in refused.json()["detail"]
    future = {"enabled": True, "terms_checked_on": "2027-01-11"}
    assert admin.client.patch(url, json=future).status_code == 422
    on = admin.client.patch(url, json={"enabled": True, "terms_checked_on": "2027-01-10"}).json()
    assert (on["enabled"], on["paused_reason"]) == (True, None)
    assert admin.client.patch(url, json={"terms_checked_on": None}).status_code == 422
    assert admin.client.patch(url, json={"enabled": False}).json()["enabled"] is False
    assert person.client.patch(url, json={"enabled": True}).status_code == 403


def test_changing_settings_moves_the_address(admin):
    id_ = add_source(config={"board": "acme"})
    url = f"/api/admin/sources/{id_}"
    moved = admin.client.patch(url, json={"config": {"board": "beta"}, "name": "Beta"}).json()
    assert moved["url"] == "https://boards-api.greenhouse.io/v1/boards/beta/jobs"
    assert admin.client.patch(url, json={"config": {"board": "../x"}}).status_code == 422
    add_source("Taken")
    assert admin.client.patch(url, json={"name": "taken"}).status_code == 409
    fixed = add_source("Program", "gsoc")
    refused = admin.client.patch(f"/api/admin/sources/{fixed}", json={"config": {}})
    assert refused.status_code == 422
    assert admin.client.patch(f"/api/admin/sources/{uuid4()}", json={}).status_code == 404


# --- Suggestions -------------------------------------------------------------------


def suggest(person, url="https://jobs.example/a", name="Jobs"):
    return person.client.post("/api/source-suggestions", json={"name": name, "url": url})


def test_suggestions(person, other, admin):
    first = suggest(person)
    assert first.status_code == 201
    assert first.json()["status"] == "pending"
    assert suggest(person, "https://www.jobs.example/a/").status_code == 409
    assert suggest(other).status_code == 201
    assert suggest(person, "ftp://jobs.example").status_code == 422
    assert len(admin.client.get("/api/admin/source-suggestions").json()) == 2
    url = f"/api/admin/source-suggestions/{first.json()['id']}"
    assert admin.client.patch(url, json={"status": "declined"}).json()["status"] == "declined"
    listed = admin.client.get("/api/admin/source-suggestions").json()
    assert [s["status"] for s in listed] == ["pending", "declined"]
    # Answered ones may be suggested again.
    assert suggest(person).status_code == 201
    missing = admin.client.patch(
        f"/api/admin/source-suggestions/{uuid4()}", json={"status": "accepted"}
    )
    assert missing.status_code == 404


def test_suggestions_are_limited_per_user(person, other):
    codes = [suggest(person, f"https://jobs.example/{n}").status_code for n in range(12)]
    assert codes[:10] == [201] * 10
    assert set(codes[10:]) <= {409, 429}
    assert suggest(other).status_code == 201


# --- Morning email ---------------------------------------------------------------


def digest(person, since=NOW - timedelta(days=1)):
    with person.session() as session:
        found = openings_for_digest(session, person.id, since)
        return [r.role for r in found.new], [r.role for r in found.closing_soon]


def test_digest_picks_what_fits(make_person):
    person = make_person("dev", batch_year=2028, branch="CSE", interests=["ml"])
    old = {"first_seen_at": NOW - timedelta(days=5)}
    add(role="ML new", role_category="ml")
    add(role="Software new")
    add(role="Hack new", type="hackathon", role_category="other")
    add(role="Open source summer", type="fellowship", role_category="other")
    add(role="ML other batch", role_category="ml", eligible_batches=[2027])
    add(role="ML closed", role_category="ml", status="closed")
    add(role="ML old", role_category="ml", **old)
    add(role="ML ends in 7", role_category="ml", deadline=TODAY + timedelta(days=7), **old)
    add(role="ML ends in 8", role_category="ml", deadline=TODAY + timedelta(days=8), **old)
    add(role="ML ended", role_category="ml", deadline=TODAY - timedelta(days=1))
    add(
        role="ML expected",
        role_category="ml",
        deadline=TODAY + timedelta(days=2),
        dates_expected=True,
        **old,
    )
    new, closing = digest(person)
    assert set(new) == {"ML new", "Hack new", "Open source summer"}
    assert closing == ["ML ends in 7"]


def test_digest_without_interests_takes_every_field(person):
    add(role="ML", role_category="ml")
    add(role="Data", role_category="data")
    assert set(digest(person)[0]) == {"ML", "Data"}


def test_digest_leaves_out_what_was_applied_to(make_person):
    person = make_person("dev", interests=["ml"])
    soon = {"deadline": TODAY + timedelta(days=2)}
    track(person, add(role="Applied", role_category="ml", **soon), "applied")
    track(person, add(role="Saved", **soon), "saved")
    add(role="Untouched", role_category="ml", **soon)
    new, closing = digest(person)
    assert new == ["Untouched"]
    # Saving one shows interest, whatever the profile says.
    assert set(closing) == {"Saved", "Untouched"}


def test_digest_keeps_private_openings_private(person, other):
    add(owner=person, role="Secret")
    assert digest(person)[0] == ["Secret"]
    assert digest(other)[0] == []
