"""Saving what a read found: duplicates, changes, corrections and closing."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.db import system_session, user_session
from app.enums import OpeningStatus, OpeningType, RoleCategory, WorkMode
from app.models import Opening, OpeningSource, Source
from app.openings.drafts import OpeningDraft, SaveResult
from app.openings.saving import SuspiciouslyEmpty, save_openings

DAY_1 = datetime(2027, 1, 4, 1, 30, tzinfo=UTC)
DAY = timedelta(days=1)


def make_source(name="Acme careers", kind="greenhouse") -> Source:
    with system_session() as session:
        source = Source(name=name, kind=kind, url="https://feeds.example", enabled=True)
        session.add(source)
        session.commit()
        session.refresh(source)
        session.expunge(source)
        return source


@pytest.fixture
def board(database):
    return make_source()


@pytest.fixture
def search(database):
    return make_source("Job search", "jsearch")


@pytest.fixture
def other_search(database):
    return make_source("Other search", "adzuna")


def job(number=1, **kwargs) -> OpeningDraft:
    link = kwargs.pop("link", f"https://acme.example/jobs/{number}")
    return OpeningDraft(
        **{
            "external_id": str(number),
            "type": OpeningType.job,
            "organisation": "Acme",
            "role": "Software Engineer",
            "official_url": link,
            "source_url": link,
            "is_official": True,
            "location": "Bengaluru, India",
            **kwargs,
        }
    )


def found(number=1, **kwargs) -> OpeningDraft:
    """The same kind of job, as a search service shows it."""
    return job(
        number,
        **{
            "external_id": f"s{number}",
            "link": f"https://search.example/view/{number}0000",
            "is_official": False,
            **kwargs,
        },
    )


def hack(**kwargs) -> OpeningDraft:
    return job(
        **{
            "type": OpeningType.hackathon,
            "organisation": "Acme Club",
            "role": "Night Hack",
            "location": "Online",
            "event_start": date(2027, 2, 6),
            **kwargs,
        }
    )


def save(source, *drafts, at=DAY_1, complete=True, owner=None) -> SaveResult:
    with user_session(owner) if owner else system_session() as session:
        result = save_openings(
            session, source, list(drafts), seen_at=at, complete=complete, owner_user_id=owner
        )
        session.commit()
        return result


def rows() -> list[Opening]:
    with system_session() as session:
        found = session.scalars(select(Opening).order_by(Opening.first_seen_at, Opening.role)).all()
        for row in found:
            row.sources  # noqa: B018 - load before the session ends
        return list(found)


def only() -> Opening:
    (row,) = rows()
    return row


def correct(**fields) -> None:
    with system_session() as session:
        row = session.scalars(select(Opening)).one()
        for name, value in fields.items():
            setattr(row, name, value)
        row.corrected_fields = sorted(fields)
        session.commit()


# --- Repeats and changes -----------------------------------------------------


def test_the_same_read_twice_changes_nothing(board, search):
    drafts = [
        job(
            1, deadline=date(2027, 2, 1), dates_source_url="https://acme.example/jobs/1", min_cpi=6
        ),
        job(2, role="Data Analyst", eligible_batches=[2028, 2027], eligible_branches=["CSE"]),
        job(3, location="Pune, India", stipend="Rs 50,000 a month", is_unpaid=False),
        hack(external_id="h", link="https://acme.example/hack", prize="Rs 1 lakh"),
    ]
    assert save(board, *drafts) == SaveResult(added=4)
    before = {r.id: (r.changed_at, r.first_seen_at) for r in rows()}
    assert save(board, *drafts, at=DAY_1 + DAY) == SaveResult(unchanged=4)
    after = rows()
    assert {r.id: (r.changed_at, r.first_seen_at) for r in after} == before
    assert all(r.last_seen_at == r.last_checked_at == DAY_1 + DAY for r in after)


def test_reading_two_overlapping_sources_twice_settles(board, search, other_search):
    reads = [
        (board, [job(1, location="Bangalore")], True),
        (search, [found(1, location="Bengaluru, Karnataka", stipend="10 LPA")], False),
        (other_search, [found(7, location="Bengaluru Urban", stipend="12 LPA")], False),
    ]
    for source, drafts, complete in reads:
        save(source, *drafts, complete=complete)
    assert len(only().sources) == 3
    for day in (1, 2):
        for source, drafts, complete in reads:
            result = save(source, *drafts, complete=complete, at=DAY_1 + day * DAY)
            assert result == SaveResult(unchanged=1)
    assert only().changed_at == DAY_1


def test_changes_are_saved_and_dated(board):
    save(board, job(1))
    result = save(board, job(1, role="Software Engineer, Payments"), at=DAY_1 + DAY)
    assert result == SaveResult(updated=1)
    row = only()
    assert row.role == "Software Engineer, Payments"
    assert row.changed_at == DAY_1 + DAY
    # The key follows, so another source is matched by the new name.
    assert "|software engineer payments|" in row.dedupe_key


def test_the_only_source_can_also_remove_details(board):
    dated = {"deadline": date(2027, 3, 1), "dates_source_url": "https://acme.example/jobs/1"}
    save(board, job(1, stipend="10 LPA", **dated))
    assert save(board, job(1), at=DAY_1 + DAY) == SaveResult(updated=1)
    row = only()
    assert (row.stipend, row.deadline, row.dates_source_url) == ("", None, None)


def test_a_new_token_in_the_link_is_not_a_change(other_search):
    link = "https://www.adzuna.in/land/ad/555?se={}&v=1"
    save(other_search, found(1, link=link.format("aa")), complete=False)
    again = save(other_search, found(1, link=link.format("bb")), complete=False, at=DAY_1 + DAY)
    assert again == SaveResult(unchanged=1)
    row = only()
    assert row.changed_at == DAY_1
    assert "se=bb" in row.official_url


def test_the_same_id_twice_in_one_read_counts_once(board):
    assert save(board, job(1), job(1, role="Data Analyst")) == SaveResult(added=1)
    assert only().role == "Software Engineer"


def test_a_job_renamed_to_an_existing_one_keeps_both(board):
    shared = "https://acme.example/careers"
    save(board, job(1, link=shared), job(2, link=shared, role="Data Analyst"))
    save(board, job(1, link=shared), job(2, link=shared), at=DAY_1 + DAY)
    assert len(rows()) == 2
    again = save(board, job(1, link=shared), job(2, link=shared), at=DAY_1 + 2 * DAY)
    assert again == SaveResult(unchanged=2)


# --- One opening, several sources -------------------------------------------


@pytest.mark.parametrize("board_first", [True, False])
def test_company_feed_and_search_become_one_row(board, search, board_first):
    reads = [
        (board, job(1), True),
        (search, found(1, organisation="Acme India Pvt. Ltd.", location="Bangalore"), False),
    ]
    for source, draft, complete in reads if board_first else reversed(reads):
        save(source, draft, complete=complete)
    row = only()
    assert row.official_url == "https://acme.example/jobs/1"
    assert row.organisation == "Acme"
    assert {s.source_id for s in row.sources} == {board.id, search.id}


def test_same_link_with_tracking_is_the_same_job(board, search):
    save(board, job(1, link="https://boards.greenhouse.io/acme/jobs/4001"))
    link = "https://job-boards.greenhouse.io/acme/jobs/4001/?utm_source=search"
    result = save(search, found(1, link=link, role="SWE (Bengaluru)"), complete=False)
    assert result == SaveResult(unchanged=1)
    assert only().role == "Software Engineer"


def test_same_title_in_two_cities_stays_two(board, search):
    save(board, job(1), job(2, location="Pune, India"))
    save(search, found(1, location="Pune, Maharashtra"), complete=False)
    assert len(rows()) == 2
    pune = next(r for r in rows() if "Pune" in r.location)
    assert len(pune.sources) == 2


def test_two_cities_behind_one_careers_page_stay_two(board):
    page = "https://acme.example/careers"
    drafts = [job(1, link=page), job(2, link=page, location="Pune, India")]
    assert save(board, *drafts) == SaveResult(added=2)
    assert save(board, *drafts, at=DAY_1 + DAY) == SaveResult(unchanged=2)


def test_two_requisitions_at_one_company_stay_two(board, search):
    assert save(board, job(1), job(2)) == SaveResult(added=2)
    # It cannot be told which of the two this is, so neither is touched.
    assert save(search, found(1), complete=False) == SaveResult(added=1)
    assert [len(r.sources) for r in rows()] == [1, 1, 1]


def test_two_official_links_are_two_openings(board):
    second = make_source("Acme second board", "lever")
    save(board, job(1))
    save(second, job(9))
    assert len(rows()) == 2


def test_two_searches_agree_on_city(search, other_search):
    save(search, found(1), complete=False)
    save(other_search, found(2, location="Hyderabad"), complete=False)
    assert len(rows()) == 2
    save(other_search, found(3, location="Bangalore"), complete=False)
    assert len(rows()) == 2


def test_unstated_city_merges_only_when_there_is_one_choice(board, search, other_search):
    save(board, job(1))
    save(search, found(1, location="India"), complete=False)
    assert len(rows()) == 1
    save(board, job(1), job(2, location="Pune, India"))
    save(other_search, found(5, location=""), complete=False)
    assert len(rows()) == 3


def test_last_years_opening_is_not_reused_for_a_new_link(board, search):
    save(board, job(1))
    save(board, job(9, role="Data Analyst"), at=DAY_1 + DAY)
    later = DAY_1 + 200 * DAY
    assert save(search, found(1), complete=False, at=later).added == 1


def test_programs_of_two_years_are_two(board, search):
    page = "https://institute.example/summer"

    def program(year, id_):
        return job(
            id_,
            link=page,
            type=OpeningType.research,
            role="Summer research program",
            deadline=date(year, 3, 1),
            dates_source_url=page,
        )

    save(board, program(2027, 1), complete=False)
    assert save(search, program(2027, 5), complete=False).added == 0
    assert save(search, program(2028, 6), complete=False).added == 1


def test_hackathons_match_on_name_organiser_and_start(board, search):
    save(board, hack(link="https://hack.example"))
    same = hack(external_id="x", link="https://events.example/77", is_official=False)
    assert save(search, same, complete=False) == SaveResult(unchanged=1)
    next_edition = hack(
        external_id="y", link="https://events.example/78", event_start=date(2027, 8, 1)
    )
    assert save(search, next_edition, complete=False) == SaveResult(added=1)


def test_a_weaker_source_fills_gaps_but_never_overwrites(board, search):
    official = job(1, stipend="Rs 60,000 a month", work_mode=WorkMode.hybrid)
    save(board, official)
    weak = found(
        1,
        organisation="ACME",
        stipend="Rs 10",
        location="Bengaluru",
        work_mode=WorkMode.remote,
        status=OpeningStatus.closed,
        eligible_batches=[2028],
        deadline=date(2027, 2, 1),
        dates_source_url="https://search.example/view/1",
    )
    assert save(search, weak, complete=False, at=DAY_1 + DAY) == SaveResult(updated=1)
    row = only()
    assert (row.organisation, row.stipend, row.work_mode, row.status) == (
        "Acme",
        "Rs 60,000 a month",
        "hybrid",
        "open",
    )
    assert row.eligible_batches == [2028] and row.deadline == date(2027, 2, 1)
    # The employer's feed does not state those, which does not make them wrong.
    assert save(board, official, at=DAY_1 + 2 * DAY) == SaveResult(unchanged=1)
    assert only().eligible_batches == [2028]


def test_employer_data_outlives_the_employers_page(board, search):
    save(board, job(1, stipend="Rs 60,000 a month"), job(2, role="Data Analyst"))
    save(search, found(1), complete=False)
    save(board, job(2, role="Data Analyst"), at=DAY_1 + DAY)
    save(search, found(1, stipend="Rs 10"), complete=False, at=DAY_1 + 2 * DAY)
    row = next(r for r in rows() if r.role == "Software Engineer")
    assert (row.status, row.stipend) == ("open", "Rs 60,000 a month")
    assert row.official_url == "https://acme.example/jobs/1"


# --- Closing -----------------------------------------------------------------


def test_missing_jobs_close_and_return(board):
    save(board, job(1), job(2, role="Data Analyst"))
    assert save(board, job(1), at=DAY_1 + DAY) == SaveResult(unchanged=1, closed=1)
    gone = next(r for r in rows() if r.role == "Data Analyst")
    assert (gone.status, gone.changed_at) == ("closed", DAY_1 + DAY)
    assert gone.sources[0].gone_at == DAY_1 + DAY
    # Still gone: nothing more to report.
    assert save(board, job(1), at=DAY_1 + 2 * DAY) == SaveResult(unchanged=1)
    back = save(board, job(1), job(2, role="Data Analyst"), at=DAY_1 + 3 * DAY)
    assert back == SaveResult(unchanged=1, updated=1)
    gone = next(r for r in rows() if r.role == "Data Analyst")
    assert (gone.status, gone.sources[0].gone_at) == ("open", None)


def test_a_partial_read_closes_nothing(board):
    save(board, job(1), job(2, role="Data Analyst"))
    assert save(board, job(1), complete=False, at=DAY_1 + DAY) == SaveResult(unchanged=1)
    assert save(board, complete=False, at=DAY_1 + DAY) == SaveResult()
    assert {r.status for r in rows()} == {"open"}


def test_open_while_another_source_lists_it(board):
    second = make_source("Campus list", "lever")
    save(board, job(1))
    save(second, job(1))
    assert save(board, at=DAY_1 + DAY) == SaveResult()
    assert only().status == "open"
    assert save(second, at=DAY_1 + DAY) == SaveResult(closed=1)
    assert only().status == "closed"


def test_a_search_does_not_keep_a_dropped_job_open_for_ever(board, search):
    save(board, job(1))
    save(search, found(1), complete=False)
    assert save(board, at=DAY_1 + DAY).closed == 0
    assert save(board, at=DAY_1 + 6 * DAY).closed == 0
    assert save(board, at=DAY_1 + 8 * DAY).closed == 1


def test_an_empty_page_after_many_jobs_is_refused(board):
    drafts = [job(n, location=f"Town{n}, India") for n in range(5)]
    save(board, *drafts)
    with pytest.raises(SuspiciouslyEmpty, match="5 openings"):
        save(board, at=DAY_1 + DAY)
    assert {r.status for r in rows()} == {"open"}
    # After a week of the same answer it is believed.
    assert save(board, at=DAY_1 + 8 * DAY) == SaveResult(closed=5)


def test_a_small_board_may_go_empty(board):
    save(board, job(1))
    assert save(board, at=DAY_1 + DAY) == SaveResult(closed=1)


def test_only_out_of_scope_jobs_left_is_not_an_empty_page(board):
    save(board, *[job(n, location=f"Town{n}, India") for n in range(5)])
    abroad = job(99, location="Berlin, Germany")
    assert save(board, abroad, at=DAY_1 + DAY) == SaveResult(closed=5, skipped=1)


def test_a_passed_deadline_closes(board):
    page = "https://acme.example/jobs/1"
    draft = job(1, deadline=date(2027, 1, 5), dates_source_url=page)
    save(board, draft)
    # 5 January, 23:30 in India, then half an hour into the 6th.
    assert save(board, draft, at=datetime(2027, 1, 5, 18, 0, tzinfo=UTC)).unchanged == 1
    assert save(board, draft, at=datetime(2027, 1, 5, 19, 0, tzinfo=UTC)).closed == 1
    assert save(board, draft, at=datetime(2027, 1, 6, 19, 0, tzinfo=UTC)).unchanged == 1
    longer = job(1, deadline=date(2027, 2, 5), dates_source_url=page)
    assert save(board, longer, at=datetime(2027, 1, 7, tzinfo=UTC)).updated == 1
    assert only().status == "open"


def test_a_search_closes_its_passed_deadlines_without_seeing_them(search):
    save(
        search,
        found(1, deadline=date(2027, 1, 5), dates_source_url="https://search.example/1"),
        complete=False,
    )
    assert save(search, complete=False, at=DAY_1 + 5 * DAY) == SaveResult(closed=1)


def test_last_years_dates_do_not_close(board):
    page = "https://institute.example/summer"
    draft = job(
        1,
        type=OpeningType.research,
        role="Summer program",
        status=OpeningStatus.upcoming,
        deadline=date(2026, 3, 1),
        dates_expected=True,
        dates_source_url=page,
    )
    save(board, draft)
    assert (only().status, only().dates_expected) == ("upcoming", True)


# --- Corrections -------------------------------------------------------------


def test_corrected_fields_survive(board):
    save(board, job(1, stipend="10", eligible_batches=[2027]))
    correct(stipend="", organisation="Acme Labs", eligible_batches=[2028])
    result = save(board, job(1, stipend="20", eligible_batches=[2027]), at=DAY_1 + DAY)
    assert result == SaveResult(unchanged=1)
    row = only()
    assert (row.stipend, row.organisation, row.eligible_batches) == ("", "Acme Labs", [2028])


def test_corrected_dates_keep_their_own_link(board):
    page = "https://acme.example/jobs/1"
    save(board, job(1, deadline=date(2027, 2, 1), dates_source_url=page))
    correct(deadline=date(2027, 3, 1))
    save(board, job(1), at=DAY_1 + DAY)
    assert (only().deadline, only().dates_source_url) == (date(2027, 3, 1), page)


def test_cleared_date_link_keeps_dates_out(board):
    save(board, job(1))
    correct(dates_source_url=None)
    dated = job(1, deadline=date(2027, 2, 1), dates_source_url="https://acme.example/jobs/1")
    assert save(board, dated, at=DAY_1 + DAY) == SaveResult(unchanged=1)
    assert only().deadline is None


def test_corrected_status_survives_everything(board):
    page = "https://acme.example/jobs/1"
    save(board, job(1, deadline=date(2027, 1, 5), dates_source_url=page))
    correct(status="open")
    assert save(board, at=DAY_1 + 10 * DAY) == SaveResult()
    assert only().status == "open"


# --- What belongs in the list ------------------------------------------------


@pytest.mark.parametrize(
    "draft",
    [
        job(role="SDE II"),
        job(role="Senior Software Engineer"),
        job(role="Mechanical Engineer"),
        job(role="Account Executive"),
        job(location="Berlin, Germany"),
        job(location="Remote - US only", work_mode=WorkMode.remote),
        hack(location="Austin, Texas"),
        job(organisation=" "),
        job(link="javascript:alert(1)"),
    ],
)
def test_out_of_scope_is_skipped(board, draft):
    assert save(board, draft) == SaveResult(skipped=1)
    assert rows() == []


@pytest.mark.parametrize(
    "draft",
    [
        job(type=OpeningType.fellowship, role="Lead Fellow Program", location="Remote"),
        job(type=OpeningType.research, role="Summer Research Fellowship III", location="Kanpur"),
        hack(role="Senior Citizens Hack 2"),
        hack(type=OpeningType.competition, role="Round 987 (Div. 2)", location=""),
        job(location=""),
        job(location="Remote"),
    ],
)
def test_in_scope_is_kept(board, draft):
    assert save(board, draft) == SaveResult(added=1)


def test_unset_fields_are_worked_out(board):
    save(board, job(1, role="Machine Learning Intern", location="Remote, India"))
    row = only()
    assert (row.type, row.role_category, row.work_mode) == ("internship", "ml", "remote")


def test_a_category_the_reader_knows_is_trusted(board):
    save(board, job(1, role="Associate", role_category=RoleCategory.data))
    assert only().role_category == "data"


def test_dates_without_a_source_are_dropped(board):
    save(board, job(1, deadline=date(2027, 2, 1), dates_expected=True))
    row = only()
    assert (row.deadline, row.dates_expected) == (None, False)


def test_hostile_text_is_stored_safely(board):
    save(
        board,
        job(
            1,
            role="Software\x00 Engineer\n<b>x</b>",
            external_id="i" * 6000,
            link="https://acme.example/" + "a" * 5000,
            eligible_batches=[99999999999],
            min_cpi=5000,
            team_size_min=10**12,
        ),
    )
    row = only()
    assert row.role == "Software Engineer <b>x</b>"
    assert (row.eligible_batches, row.min_cpi, row.team_size_min) == ([], None, None)
    again = job(1, external_id="i" * 6000, link="https://acme.example/" + "a" * 5000)
    assert save(board, again).added == 0


# --- Private openings --------------------------------------------------------


def test_alert_openings_belong_to_one_user(person, other):
    alerts = make_source("LinkedIn alerts", "alert_email")
    draft = found(1, link="https://www.linkedin.com/jobs/view/123456")
    assert save(alerts, draft, complete=False, owner=person.id) == SaveResult(added=1)
    assert save(alerts, draft, complete=False, owner=person.id) == SaveResult(unchanged=1)
    assert rows() == []
    with other.session() as session:
        assert session.scalar(select(func.count()).select_from(Opening)) == 0
        assert session.scalar(select(func.count()).select_from(OpeningSource)) == 0
    assert save(alerts, draft, complete=False, owner=other.id) == SaveResult(added=1)


def test_a_private_opening_never_touches_the_shared_one(board, person):
    save(board, job(1))
    alerts = make_source("LinkedIn alerts", "alert_email")
    save(alerts, found(1, stipend="Rs 1"), complete=False, owner=person.id)
    row = only()
    assert row.stipend == "" and len(row.sources) == 1
