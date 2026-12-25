"""Applications, their statuses and their history."""

import threading
from datetime import date, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import event, func, select, update

from app import clock
from app.db import get_engine, system_session
from app.models import Application, Opening, OpeningSource, Resume, Source, StatusEvent
from app.tracking.service import mark_no_response


def add_opening(owner=None, source_url=None, **fields):
    """An opening in the shared list, or in one person's own."""
    values = {
        "dedupe_key": uuid4().hex,
        "type": "internship",
        "status": "open",
        "organisation": "Acme Labs",
        "role": "Software intern",
        "official_url": f"https://acme.example/jobs/{uuid4().hex}",
        "dates_source_url": "https://acme.example/dates",
    } | fields
    with owner.session() if owner else system_session() as session:
        opening = Opening(owner_user_id=owner.id if owner else None, **values)
        session.add(opening)
        session.flush()
        if source_url:
            source = session.scalar(select(Source))
            if source is None:
                source = Source(name="List", kind="jsearch", url="https://list.example")
                session.add(source)
                session.flush()
            session.add(
                OpeningSource(
                    opening_id=opening.id, source_id=source.id, external_id="1", url=source_url
                )
            )
        session.commit()
        return opening.id


def change_opening(opening_id, **values):
    with system_session() as session:
        session.execute(update(Opening).where(Opening.id == opening_id).values(**values))
        session.commit()


def add_resume(person, label="Main"):
    with person.session() as session:
        resume = Resume(
            user_id=person.id,
            label=label,
            filename="cv.pdf",
            content_type="application/pdf",
            size=3,
            sha256="0",
            storage_name=uuid4().hex,
        )
        session.add(resume)
        session.commit()
        return str(resume.id)


def add(person, expect=201, **fields):
    body = {"organisation": "Acme Labs", "role": "Software intern"} | fields
    response = person.client.post("/api/applications", json=body)
    assert response.status_code == expect, response.text
    return response.json()


def track(person, opening_id, expect=200, **fields):
    response = person.client.post(
        "/api/applications/from-opening", json={"opening_id": str(opening_id)} | fields
    )
    assert response.status_code == expect, response.text
    return response.json()


def edit(person, application, expect=200, **fields):
    response = person.client.patch(f"/api/applications/{application['id']}", json=fields)
    assert response.status_code == expect, response.text
    return response.json()


def submit(person, url, role="Software intern", organisation="Acme Labs", expect=200, **fields):
    response = person.client.post(
        "/api/applications/record-submission",
        json={"url": url, "organisation": organisation, "role": role} | fields,
    )
    assert response.status_code == expect, response.text
    return response.json()


def everything(person):
    return person.client.get("/api/applications").json()


def history(application):
    return [(e["old_status"], e["new_status"], e["origin"]) for e in application["events"]]


def sweep(person, days):
    with person.session() as session:
        changed = mark_no_response(session, person.id, clock.now() + timedelta(days=days))
        session.commit()
        return changed


TODAY = str(clock.today_ist())


# --- By hand ----------------------------------------------------------------


def test_add_by_hand_and_read_back(person):
    resume = add_resume(person)
    made = add(
        person,
        link="https://acme.example/1",
        status="applied",
        applied_on="2027-01-02",
        resume_id=resume,
        deadline="2027-02-01",
        notes="=SUM(A1) stays text",
    )
    assert made["resume_label"] == "Main"
    assert made["applied_on"] == "2027-01-02"
    assert made["notes"] == "=SUM(A1) stays text"
    assert history(made) == [(None, "applied", "manual")]
    assert person.client.get(f"/api/applications/{made['id']}").json() == made
    assert everything(person) == [{k: v for k, v in made.items() if k != "events"}]


def test_applied_date_defaults_to_today_in_india(person, monkeypatch):
    # 19:00 in London is already tomorrow in India.
    late = clock.now().replace(hour=19, minute=0)
    monkeypatch.setattr(clock, "now", lambda: late)
    tomorrow = str(late.date() + timedelta(days=1))
    assert add(person, status="applied")["applied_on"] == tomorrow
    assert add(person)["applied_on"] is None
    assert add(person, status="interview")["applied_on"] is None
    assert edit(person, add(person), status="applied")["applied_on"] == tomorrow


def test_applied_date_is_set_only_the_first_time(person):
    made = add(person, status="applied", applied_on="2026-11-01")
    assert edit(person, made, status="saved")["applied_on"] == "2026-11-01"
    assert edit(person, made, status="applied")["applied_on"] == "2026-11-01"
    edit(person, made, applied_on=None, status="interview")
    assert edit(person, made, status="applied")["applied_on"] is None
    assert edit(person, add(person), status="applied", applied_on=None)["applied_on"] is None


def test_every_change_is_in_the_history(person):
    made = add(person)
    edit(person, made, status="applied", status_note="Sent by email")
    edit(person, made, status="applied")
    edit(person, made, status="offer")
    edit(person, made, status="assessment")
    final = person.client.get(f"/api/applications/{made['id']}").json()
    assert history(final) == [
        (None, "saved", "manual"),
        ("saved", "applied", "manual"),
        ("applied", "offer", "manual"),
        ("offer", "assessment", "manual"),
    ]
    assert final["events"][1]["note"] == "Sent by email"


@pytest.mark.parametrize(
    ("kind", "good", "bad"),
    [
        ("job", ["interview", "no_response", "rejected"], ["registered", "won"]),
        ("event", ["registered", "submitted", "shortlisted", "won"], ["applied", "no_response"]),
    ],
)
def test_statuses_fit_the_kind(person, kind, good, bad):
    made = add(person, kind=kind)
    for status in good:
        assert edit(person, made, status=status)["status"] == status
    for status in bad:
        assert "is not a stage of" in edit(person, made, expect=422, status=status)["detail"]
        assert "is not a stage of" in add(person, expect=422, kind=kind, status=status)["detail"]
    assert len(everything(person)) == 1


def test_fields_left_out_stay_and_null_clears(person):
    resume = add_resume(person)
    made = add(
        person,
        link="https://acme.example/1",
        status="applied",
        resume_id=resume,
        deadline="2027-02-01",
        notes="Hello",
    )
    changed = edit(person, made, role="ML intern")
    ignore = ("role", "updated_at", "last_activity_at")
    assert {k: v for k, v in changed.items() if k not in ignore} == {
        k: v for k, v in made.items() if k not in ignore
    }
    cleared = edit(
        person, made, link=None, applied_on=None, resume_id=None, deadline=None, notes=None
    )
    assert (cleared["link"], cleared["notes"]) == ("", "")
    assert cleared["applied_on"] is cleared["resume_id"] is cleared["deadline"] is None


@pytest.mark.parametrize("field", ["organisation", "role", "status"])
def test_required_fields_cannot_be_cleared(person, field):
    assert isinstance(edit(person, add(person), expect=422, **{field: None})["detail"], str)


def test_an_edit_that_changes_nothing_leaves_no_trace(person):
    made = add(person, notes="Hello")
    assert edit(person, made, notes="Hello", status="saved") == made


def test_text_a_database_cannot_store_is_cleaned(person):
    made = add(person, organisation="Ac\x00me\nLabs", notes="a\x00b\nc")
    assert (made["organisation"], made["notes"]) == ("Acme Labs", "ab\nc")
    assert add(person, expect=422, organisation="\x00")["detail"] == "Enter the organisation."


def test_most_recently_updated_first(person):
    first, second = add(person), add(person)
    assert [a["id"] for a in everything(person)] == [second["id"], first["id"]]
    edit(person, first, notes="x")
    assert [a["id"] for a in everything(person)] == [first["id"], second["id"]]


def test_listing_takes_the_same_number_of_queries_for_any_length(person):
    def queries():
        seen = []

        def note(*args):
            seen.append(args[2])

        event.listen(get_engine(), "before_cursor_execute", note)
        try:
            everything(person)
        finally:
            event.remove(get_engine(), "before_cursor_execute", note)
        return len(seen)

    track(person, add_opening(), resume_id=add_resume(person))
    one = queries()
    for _ in range(5):
        track(person, add_opening(), resume_id=add_resume(person))
    assert queries() == one


def test_delete_removes_the_history(person):
    made = add(person, status="applied")
    url = f"/api/applications/{made['id']}"
    assert person.client.delete(url).status_code == 204
    assert person.client.get(url).status_code == 404
    with person.session() as session:
        assert session.scalar(select(func.count()).select_from(StatusEvent)) == 0


def test_deleting_the_resume_keeps_the_application(person):
    resume = add_resume(person)
    made = add(person, resume_id=resume)
    with person.session() as session:
        session.delete(session.scalar(select(Resume)))
        session.commit()
    [left] = everything(person)
    assert (left["id"], left["resume_id"], left["resume_label"]) == (made["id"], None, None)


# --- From an opening --------------------------------------------------------


def test_tracking_copies_the_opening(person):
    opening = add_opening(deadline=date(2027, 3, 1))
    made = track(person, opening)
    assert (made["opening_id"], made["kind"]) == (str(opening), "job")
    assert (made["organisation"], made["role"]) == ("Acme Labs", "Software intern")
    assert made["link"].startswith("https://acme.example/jobs/")
    assert (made["deadline"], made["status"], made["applied_on"]) == ("2027-03-01", "saved", None)


@pytest.mark.parametrize("kind", ["hackathon", "competition"])
def test_tracking_an_event(person, kind):
    opening = add_opening(type=kind)
    assert "is not a stage of" in track(person, opening, expect=422, status="applied")["detail"]
    made = track(person, opening, status="registered")
    assert (made["kind"], made["applied_on"]) == ("event", TODAY)
    assert track(person, opening, status="submitted")["applied_on"] == TODAY
    assert track(person, opening, status="registered")["status"] == "submitted"


def test_tracking_again_updates_the_same_application(person):
    opening, resume = add_opening(), add_resume(person)
    saved = track(person, opening)
    applied = track(person, opening, status="applied", applied_on="2027-01-05", resume_id=resume)
    assert applied["id"] == saved["id"]
    assert (applied["applied_on"], applied["resume_id"]) == ("2027-01-05", resume)
    assert history(applied) == [(None, "saved", "manual"), ("saved", "applied", "manual")]
    assert track(person, opening) == applied
    assert track(person, opening, status="applied") == applied
    assert len(everything(person)) == 1


def test_buttons_on_an_opening_never_move_an_application_back(person):
    opening = add_opening()
    made = track(person, opening, status="applied")
    edit(person, made, status="interview")
    assert track(person, opening, status="saved")["status"] == "interview"
    assert track(person, opening, status="applied")["status"] == "interview"
    edit(person, made, status="no_response")
    assert track(person, opening, status="saved")["status"] == "no_response"
    assert track(person, opening, status="applied")["status"] == "applied"


def test_tracking_at_the_same_moment_makes_one_application(person):
    opening = add_opening()
    ready = threading.Barrier(4)
    results = []

    def press(status):
        ready.wait()
        results.append(track(person, opening, status=status))

    threads = [threading.Thread(target=press, args=(s,)) for s in ["saved", "applied"] * 2]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len({r["id"] for r in results}) == 1
    [only] = everything(person)
    assert only["status"] == "applied"


def test_losing_the_race_updates_the_winner(person, monkeypatch):
    """The other request commits between our look and our insert."""
    from app.tracking import service

    opening = add_opening()
    real, calls = service._tracked, []

    def late(*args):
        calls.append(1)
        if len(calls) == 1:
            with monkeypatch.context() as patch:
                patch.setattr(service, "_tracked", real)
                track(person, opening)
            return None
        return real(*args)

    monkeypatch.setattr(service, "_tracked", late)
    made = track(person, opening, status="applied")
    assert history(made) == [(None, "saved", "manual"), ("saved", "applied", "manual")]


def test_an_opening_that_is_gone(person):
    assert track(person, uuid4(), expect=404)["detail"] == (
        "This opening is no longer in the list."
    )


def test_an_opening_removed_while_tracking(person, monkeypatch):
    from app.tracking import service

    opening = add_opening()
    real = service.new_application

    def remove_first(*args, **kwargs):
        with system_session() as session:
            session.delete(session.get(Opening, opening))
            session.commit()
        return real(*args, **kwargs)

    monkeypatch.setattr(service, "new_application", remove_first)
    track(person, opening, expect=404)


def test_deadline_follows_the_opening_until_the_user_sets_one(person):
    opening = add_opening(deadline=date(2027, 3, 1))
    made = track(person, opening)
    change_opening(opening, deadline=date(2027, 3, 9))
    assert everything(person)[0]["deadline"] == "2027-03-09"
    # A form that sends the shown date back has not set one.
    edit(person, made, deadline="2027-03-09", notes="x")
    change_opening(opening, deadline=date(2027, 3, 10))
    assert everything(person)[0]["deadline"] == "2027-03-10"

    assert edit(person, made, deadline="2027-03-05")["deadline"] == "2027-03-05"
    change_opening(opening, deadline=date(2027, 3, 20))
    assert everything(person)[0]["deadline"] == "2027-03-05"
    assert edit(person, made, deadline=None)["deadline"] == "2027-03-20"


def test_an_expected_date_is_not_shown_as_the_deadline(person):
    opening = add_opening(deadline=date(2026, 3, 1), dates_expected=True)
    assert track(person, opening)["deadline"] is None
    change_opening(opening, deadline=date(2027, 3, 1), dates_expected=False)
    assert everything(person)[0]["deadline"] == "2027-03-01"


# --- No response ------------------------------------------------------------


@pytest.mark.parametrize("status", ["applied", "assessment"])
def test_no_response_after_thirty_quiet_days(person, status):
    made = add(person, status=status)
    assert sweep(person, 29) == 0
    assert sweep(person, 31) == 1
    assert sweep(person, 31) == 0
    after = person.client.get(f"/api/applications/{made['id']}").json()
    assert history(after)[1:] == [(status, "no_response", "auto")]
    assert after["last_activity_at"] == made["last_activity_at"]


def test_no_response_on_exactly_the_thirtieth_day(person):
    add(person, status="applied")
    with person.session() as session:
        start = session.scalar(select(Application.last_activity_at))
        just_before = start + timedelta(days=30, microseconds=-1)
        assert mark_no_response(session, person.id, just_before) == 0
        # The history was written at the same instant, so it does not hold the change back.
        assert mark_no_response(session, person.id, start + timedelta(days=30)) == 1


def test_other_statuses_never_become_no_response(person):
    for status in ("saved", "interview", "offer", "rejected"):
        add(person, status=status)
    for status in ("saved", "registered", "submitted", "shortlisted"):
        add(person, kind="event", status=status)
    assert sweep(person, 400) == 0


def test_manual_edits_win_over_no_response(person):
    made = add(person, status="applied")
    assert sweep(person, 31) == 1
    # The user says it is still going. That stands for 30 days from their edit, although the
    # silence before it was longer.
    edit(person, made, status="applied")
    assert sweep(person, 29) == 0
    assert sweep(person, 31) == 1


def test_an_edit_starts_the_silence_again(person):
    made = add(person, status="applied")
    with person.session() as session:
        old = clock.now() - timedelta(days=29)
        session.execute(update(Application).values(last_activity_at=old))
        session.execute(update(StatusEvent).values(at=old))
        session.commit()
    edit(person, made, notes="They wrote back")
    assert sweep(person, 2) == 0


def test_a_recent_status_in_the_history_is_enough_to_hold_it(person):
    add(person, status="applied")
    with person.session() as session:
        session.execute(
            update(Application).values(last_activity_at=clock.now() - timedelta(days=90))
        )
        session.commit()
    assert sweep(person, 0) == 0


def test_no_response_touches_only_the_given_user(person, other):
    add(person, status="applied")
    add(other, status="applied")
    assert sweep(person, 31) == 1
    assert everything(other)[0]["status"] == "applied"


# --- From the extension -----------------------------------------------------

JOB = "https://boards.greenhouse.io/acme/jobs/4012345"


def test_submission_marks_the_saved_application(person):
    opening, resume = add_opening(official_url=JOB), add_resume(person)
    saved = track(person, opening)
    form = "https://job-boards.greenhouse.io/acme/jobs/4012345?utm_source=x"
    made = submit(person, form, resume_id=resume)
    assert made["id"] == saved["id"]
    assert (made["applied_on"], made["resume_id"]) == (TODAY, resume)
    assert history(made) == [(None, "saved", "manual"), ("saved", "applied", "extension")]
    assert submit(person, form, resume_id=resume) == made


def test_submission_finds_an_untracked_opening(person):
    opening = add_opening(official_url=JOB, organisation="Acme", role="SDE intern")
    made = submit(person, f"{JOB}/confirmation")
    assert made["opening_id"] == str(opening)
    assert (made["organisation"], made["role"]) == ("Acme", "SDE intern")
    assert history(made) == [(None, "applied", "extension")]
    assert submit(person, JOB) == made


def test_submission_finds_an_opening_by_a_source_link(person):
    opening = add_opening(source_url="https://list.example/view/7")
    assert submit(person, "https://www.LIST.example/view/7/")["opening_id"] == str(opening)


def test_submission_registers_for_an_event(person):
    add_opening(type="hackathon", official_url="https://hack.example/form")
    made = submit(person, "https://hack.example/form")
    assert (made["kind"], made["status"], made["applied_on"]) == ("event", "registered", TODAY)


def test_submission_with_no_match_adds_one(person):
    made = submit(person, "https://new.example/form?utm_source=a")
    assert (made["opening_id"], made["status"], made["applied_on"]) == (None, "applied", TODAY)
    assert made["link"] == "https://new.example/form?utm_source=a"
    assert submit(person, "https://new.example/form") == made
    assert len(everything(person)) == 1


def test_submissions_at_the_same_moment_are_recorded_once(person):
    ready = threading.Barrier(3)

    def send():
        ready.wait()
        submit(person, "https://new.example/form")

    threads = [threading.Thread(target=send) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(everything(person)) == 1


def test_submission_never_moves_an_application_back(person):
    made = add(person, link="https://acme.example/1", status="interview")
    assert submit(person, "https://acme.example/1")["status"] == "interview"
    edit(person, made, status="no_response")
    assert submit(person, "https://acme.example/1")["status"] == "applied"


def test_roles_that_share_a_page_are_told_apart(person):
    page = "https://acme.example/careers"
    add_opening(official_url=page, role="Data intern")
    tracked = track(person, add_opening(official_url=page, role="ML intern"))
    data = submit(person, page, role="Data Intern")
    assert (data["role"], data["status"]) == ("Data intern", "applied")
    assert submit(person, page, role="ML intern")["id"] == tracked["id"]
    # A third role matches neither, so nothing existing is changed.
    third = submit(person, page, role="Design intern")
    assert third["opening_id"] is None
    assert submit(person, page, role="Design intern") == third
    assert len(everything(person)) == 3


def test_submission_uses_only_what_the_user_can_see(person, other):
    add_opening(owner=other, official_url="https://acme.example/private")
    add(other, link="https://acme.example/private")
    assert submit(person, "https://acme.example/private")["opening_id"] is None
    assert everything(other)[0]["status"] == "saved"


@pytest.mark.parametrize("url", ["https://", "https://?a"])
def test_submission_needs_a_usable_link(person, url):
    add(person)
    submit(person, url, expect=422)
    assert everything(person)[0]["status"] == "saved"


def test_wildcards_in_a_link_are_plain_text(person):
    add(person, link="https://acme.example/a-b")
    submit(person, "https://acme.example/a_b")
    assert len(everything(person)) == 2


# --- Other people -----------------------------------------------------------


def test_someone_elses_application_does_not_exist(person, other):
    made = add(person, status="applied")
    url = f"/api/applications/{made['id']}"
    assert other.client.get(url).status_code == 404
    assert other.client.patch(url, json={"status": "offer"}).status_code == 404
    assert other.client.delete(url).status_code == 404
    draft = other.client.get(f"{url}/email-draft", params={"to": "hr@acme.example"})
    assert draft.status_code == 404
    assert everything(other) == []
    assert person.client.get(url).json() == made


def test_someone_elses_resume_or_opening_is_refused(person, other):
    theirs, mine = add_resume(other), add(person)
    opening = add_opening()
    for response in (
        add(person, expect=422, resume_id=theirs),
        edit(person, mine, expect=422, resume_id=theirs),
        track(person, opening, expect=422, resume_id=theirs),
        submit(person, "https://acme.example/1", expect=422, resume_id=theirs),
    ):
        assert response["detail"] == "That resume is not in your profile. Choose another one."
    track(person, add_opening(owner=other), expect=404)
    assert everything(person) == [{k: v for k, v in mine.items() if k != "events"}]


def test_admins_cannot_read_applications(person, admin):
    made = add(person)
    assert admin.client.get(f"/api/applications/{made['id']}").status_code == 404
    assert everything(admin) == []
