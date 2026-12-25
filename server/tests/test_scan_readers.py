"""Each reader against short made-up samples, whole and broken."""

import json
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import SecretStr

from app import clock
from app.config import Settings
from app.enums import OpeningStatus, OpeningType, SourceKind, WorkMode
from app.scanner.client import PoliteClient
from app.scanner.errors import NotDue, ReadFailed
from app.scanner.readers import READERS
from app.scanner.readers.base import Reading
from app.scanner.readers.dates import Window, find_window
from app.scanner.readers.events import season_of
from app.scanner.readers.text import last_day, page_lines, plain, web_link
from app.scanner.state import Allowance

SAMPLES = Path(__file__).parent / "samples" / "scan"
NOW = datetime(2027, 1, 5, 2, 0, tzinfo=UTC)
KEYS = {
    "jsearch_api_key": SecretStr("made-up"),
    "adzuna_app_id": "made-up",
    "adzuna_app_key": SecretStr("made-up"),
    "kaggle_username": "made-up",
    "kaggle_key": SecretStr("made-up"),
}


def sample(name):
    return (SAMPLES / name).read_text()


def read(kind, answer, *, url="https://program.example/page", config=None, now=NOW, **more):
    """Run one reader. ``answer`` is a text, or a function from request to text."""
    requests = []

    def handle(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        requests.append(request)
        text = answer(request) if callable(answer) else answer
        return httpx.Response(200, text=text)

    client = PoliteClient("Bot/1", transport=httpx.MockTransport(handle), sleep=lambda _: None)
    reading = Reading(
        source_id=more.pop("source_id", None) or uuid4(),
        url=url,
        config=config or {},
        client=client.for_source(0),
        settings=Settings(**{**KEYS, **more}),
        now=now,
        today=now.astimezone(clock.IST).date(),
    )
    return READERS[kind](reading), requests


def drafts_of(kind, answer, **options):
    found, _ = read(kind, answer, **options)
    return {draft.external_id: draft for draft in found.drafts}


# --- Dates in page text -----------------------------------------------------


@pytest.mark.parametrize(
    ("lines", "opens", "closes"),
    [
        (["Apply by Monday, 5 March 2027"], None, date(2027, 3, 5)),
        (
            ["Application period: 1 February to 20 February 2027"],
            date(2027, 2, 1),
            date(2027, 2, 20),
        ),
        (["Applications open", "5th Feb, 2027"], date(2027, 2, 5), None),
        (["March 5, 2027: last date to apply"], None, date(2027, 3, 5)),
        (["Application deadline: 2027-03-05"], None, date(2027, 3, 5)),
        (
            ["Last date to apply: 05/03/2027", "Last date extended to 9 March 2027"],
            None,
            date(2027, 3, 9),
        ),
        # An old round beside the new one
        (
            ["Application deadline: 1 March 2026", "Application deadline: 3 March 2027"],
            None,
            date(2027, 3, 3),
        ),
        # Not about applying, impossible, without a year, or contradicting each other
        (["The institute opened on 5 March 2027"], None, None),
        (["Project report deadline: 5 July 2027"], None, None),
        (["Application deadline: 31 February 2027"], None, None),
        (["Application deadline: 5 March"], None, None),
        (["Apply by 5 March 2027", "Apply by 1 March 2027"], None, None),
        (["Applications open 9 March 2027", "Applications close 1 March 2027"], None, None),
    ],
)
def test_dates_count_only_beside_words_about_applying(lines, opens, closes):
    assert find_window(lines) == Window(opens, closes)


def test_page_lines_keep_rows_together_and_drop_what_is_hidden():
    html = (
        "<p>One\n<b>line</b></p><!-- secret\n5 March --><table><tr><td><p>A</p></td><td>B</td></tr>"
        "</table><p>Due <del>1 May</del> 2 May</p><script>x</script>"
    )
    assert page_lines(html) == ["One line", "A | B", "Due 2 May"]


def test_a_deadline_early_in_the_indian_morning_counts_as_the_day_before():
    assert last_day("2027-02-08T23:59:00Z") == date(2027, 2, 8)
    assert last_day("2027-02-08T18:29:00Z") == date(2027, 2, 8)
    assert last_day("2027-02-08") == date(2027, 2, 8)
    assert last_day("soon") is None


def test_outside_text_is_made_plain():
    assert plain("<b>Data</b>\n Intern") == "Data Intern"
    assert plain(["x"]) == ""
    assert web_link("javascript:alert(1)") == ""
    assert web_link("https://a.example/x") == "https://a.example/x"


# --- Programs ---------------------------------------------------------------


def test_gsoc_takes_the_contributor_dates_not_the_organisations():
    [draft] = drafts_of(SourceKind.gsoc, sample("gsoc.html")).values()
    assert (draft.opening_date, draft.deadline) == (date(2027, 3, 8), date(2027, 3, 24))
    assert draft.status == OpeningStatus.upcoming
    assert not draft.dates_expected
    assert draft.dates_source_url == "https://program.example/page"
    assert draft.is_official
    assert draft.external_id == "gsoc-2027"


@pytest.mark.parametrize(
    ("now", "status", "expected", "key"),
    [
        (datetime(2027, 3, 7, tzinfo=UTC), OpeningStatus.upcoming, False, "gsoc-2027"),
        (datetime(2027, 3, 8, tzinfo=UTC), OpeningStatus.open, False, "gsoc-2027"),
        (datetime(2027, 3, 24, tzinfo=UTC), OpeningStatus.open, False, "gsoc-2027"),
        (datetime(2027, 3, 25, tzinfo=UTC), OpeningStatus.closed, False, "gsoc-2027"),
        (datetime(2027, 6, 25, tzinfo=UTC), OpeningStatus.upcoming, True, "gsoc-2028"),
        (datetime(2028, 1, 25, tzinfo=UTC), OpeningStatus.upcoming, True, "gsoc-2028"),
    ],
)
def test_a_round_opens_closes_and_becomes_the_next_one(now, status, expected, key):
    [draft] = drafts_of(SourceKind.gsoc, sample("gsoc.html"), now=now).values()
    assert (draft.status, draft.dates_expected, draft.external_id) == (status, expected, key)
    assert draft.deadline == date(2027, 3, 24)


def test_surge_reads_dates_and_the_rules_for_other_colleges():
    def answer(request):
        return sample("surge_rules.html" if request.url.path == "/rules" else "surge_dates.html")

    [draft] = drafts_of(
        SourceKind.surge, answer, config={"more_pages": ["https://program.example/rules"]}
    ).values()
    assert (draft.opening_date, draft.deadline) == (date(2027, 2, 3), date(2027, 2, 20))
    assert draft.eligible_semesters == [5, 6]
    assert draft.min_cpi == 6.0
    assert "V/VI Sem" in draft.eligibility_text


def test_surge_rules_stay_empty_when_the_page_does_not_state_them():
    [draft] = drafts_of(SourceKind.surge, sample("surge_dates.html")).values()
    assert draft.eligible_semesters == []
    assert draft.min_cpi is None


def test_last_years_dates_are_shown_as_expected():
    [sure] = drafts_of(SourceKind.sure, sample("sure.html")).values()
    assert (sure.status, sure.dates_expected) == (OpeningStatus.upcoming, True)
    assert (sure.opening_date, sure.deadline) == (None, date(2026, 3, 11))
    assert sure.external_id == "sure-2027"
    assert sure.eligibility_text.startswith("Second and third year")
    [srip] = drafts_of(SourceKind.srip, sample("srip.html")).values()
    assert (srip.deadline, srip.dates_expected) == (date(2026, 3, 4), True)
    assert "bachelor's or master's" in srip.eligibility_text


def test_outreachy_shows_only_the_round_students_in_india_can_join():
    [draft] = drafts_of(SourceKind.outreachy, sample("outreachy.html")).values()
    assert (draft.opening_date, draft.deadline) == (date(2027, 2, 3), date(2027, 2, 12))
    december = sample("outreachy.html").replace("Feb. ", "Aug. ")
    [draft] = drafts_of(SourceKind.outreachy, december).values()
    assert (draft.status, draft.opening_date, draft.deadline) == (
        OpeningStatus.upcoming,
        None,
        None,
    )
    assert draft.dates_source_url is None


def test_a_program_page_without_dates_is_upcoming_and_a_different_page_fails():
    [draft] = drafts_of(SourceKind.srip, "<p>SRIP, IIT Gandhinagar. Dates soon.</p>").values()
    assert draft.status == OpeningStatus.upcoming
    assert (draft.deadline, draft.dates_expected, draft.dates_source_url) == (None, False, None)
    for kind in (SourceKind.gsoc, SourceKind.lfx, SourceKind.srip, SourceKind.surge):
        with pytest.raises(ReadFailed, match="no longer looks like"):
            read(kind, "<h1>This site is being repaired</h1>")


def test_lfx_gives_each_term_without_inventing_a_date():
    found = drafts_of(SourceKind.lfx, sample("lfx.html"))
    assert set(found) == {"lfx-spring", "lfx-summer", "lfx-fall"}
    assert "mid-January" in found["lfx-spring"].eligibility_text
    assert all(d.opening_date is None and d.deadline is None for d in found.values())
    assert set(drafts_of(SourceKind.lfx, "<p>LFX mentorship for a mentee</p>")) == {"lfx"}


# --- Company feeds ----------------------------------------------------------


def test_greenhouse_reads_the_whole_board():
    found, requests = read(
        SourceKind.greenhouse, sample("greenhouse.json"), config={"board": "sample"}
    )
    assert str(requests[0].url) == "https://boards-api.greenhouse.io/v1/boards/sample/jobs"
    assert found.complete
    intern, engineer = found.drafts
    assert (intern.external_id, intern.type) == ("4001", OpeningType.internship)
    assert intern.is_official
    assert intern.opening_date == date(2027, 1, 3)
    assert intern.dates_source_url == intern.official_url
    assert engineer.work_mode == WorkMode.remote
    assert engineer.dates_source_url is None


def test_a_partly_broken_feed_never_closes_what_it_lost():
    data = json.loads(sample("greenhouse.json"))
    del data["jobs"][0]["title"]
    found, _ = read(SourceKind.greenhouse, json.dumps(data), config={"board": "sample"})
    assert (len(found.drafts), found.complete) == (1, False)
    data = json.loads(sample("greenhouse.json")) | {"meta": {"total": 40}}
    found, _ = read(SourceKind.greenhouse, json.dumps(data), config={"board": "sample"})
    assert not found.complete


def test_lever_reads_page_after_page():
    [job, _] = json.loads(sample("lever.json"))

    def answer(request):
        skip = int(request.url.params["skip"])
        size = 100 if skip == 0 else 5
        return json.dumps([{**job, "id": f"job-{skip + n}"} for n in range(size)])

    found, requests = read(SourceKind.lever, answer, config={"company": "sample"})
    assert (len(found.drafts), len(requests), found.complete) == (105, 2, True)
    assert requests[0].url.params["mode"] == "json"


def test_lever_that_ignores_paging_is_not_a_complete_read():
    [job, _] = json.loads(sample("lever.json"))
    same = json.dumps([{**job, "id": f"job-{n}"} for n in range(100)])
    found, requests = read(SourceKind.lever, same, config={"company": "sample"})
    assert (len(found.drafts), len(requests), found.complete) == (100, 2, False)


def test_lever_fields():
    found = drafts_of(SourceKind.lever, sample("lever.json"), config={"company": "sample"})
    assert found["aa-1"].location == "Domlur, India"
    assert found["aa-1"].work_mode == WorkMode.hybrid
    assert found["aa-1"].opening_date is None
    assert found["aa-2"].type == OpeningType.internship
    assert found["aa-2"].work_mode == WorkMode.remote


@pytest.mark.parametrize("config", [{}, {"board": "../x"}, {"board": 5}, {"board": "a?b"}])
def test_a_feed_needs_a_proper_company_name(config):
    with pytest.raises(ReadFailed, match="board"):
        read(SourceKind.greenhouse, "{}", config=config)


# --- Job search -------------------------------------------------------------

QUERIES = {"queries": ["ml intern", "sde fresher"]}


def test_jsearch_prefers_the_employers_link_and_stays_inside_its_share():
    found, requests = read(SourceKind.jsearch, sample("jsearch.json"), config=QUERIES)
    drafts = {draft.external_id: draft for draft in found.drafts}
    assert set(drafts) == {"j1", "j2"}
    assert drafts["j1"].official_url == "https://careers.kaveri.example/ml"
    assert drafts["j1"].is_official
    assert drafts["j1"].location == "Pune, Maharashtra, India"
    assert drafts["j1"].type == OpeningType.internship
    # Stored, never opened, and never called the employer's own page.
    assert drafts["j2"].official_url == "https://www.linkedin.com/jobs/view/2"
    assert not drafts["j2"].is_official
    assert drafts["j2"].work_mode == WorkMode.remote
    assert not found.complete
    assert len(requests) == 4  # Two terms, in India and remote
    assert {r.url.host for r in requests} == {"api.openwebninja.com"}
    assert {r.headers["x-api-key"] for r in requests} == {"made-up"}
    assert {r.url.params["country"] for r in requests} == {"in"}
    assert sum("work_from_home" in r.url.params for r in requests) == 2


def test_jsearch_goes_on_with_the_next_searches_the_next_day():
    source_id = uuid4()
    config = {"queries": [f"term {n}" for n in range(5)]}  # Ten searches, six a day

    def searches(now):
        _, requests = read(
            SourceKind.jsearch, sample("jsearch.json"), config=config, source_id=source_id, now=now
        )
        return [r.url.params["query"] for r in requests]

    first = searches(NOW)
    assert len(first) == 6
    with pytest.raises(NotDue):
        searches(NOW)
    second = searches(NOW.replace(day=6))
    assert len(set(first + second[:4])) == 10


def test_jsearch_keeps_earlier_results_when_a_later_search_fails():
    answers = [sample("jsearch.json"), "broken"]
    found, _ = read(
        SourceKind.jsearch, lambda _: answers.pop(0) if answers else "broken", config=QUERIES
    )
    assert len(found.drafts) == 2
    assert "it stopped" in found.note


def test_adzuna_reads_the_india_list():
    found, requests = read(
        SourceKind.adzuna, sample("adzuna.json"), config={"queries": ["data science intern"]}
    )
    [draft] = found.drafts
    assert (draft.role, draft.organisation) == ("Data Science Intern", "Godavari Data")
    assert draft.official_url == "https://www.adzuna.example/land/ad/9001?se=abc"
    assert not draft.is_official
    assert draft.location.endswith("India")
    assert not found.complete
    assert requests[0].url.path == "/v1/api/jobs/in/search/1"


@pytest.mark.parametrize(
    ("kind", "empty"),
    [
        (SourceKind.jsearch, {"jsearch_api_key": SecretStr("")}),
        (SourceKind.adzuna, {"adzuna_app_key": SecretStr("")}),
        (SourceKind.kaggle, {"kaggle_username": ""}),
    ],
)
def test_without_a_key_nothing_is_asked(kind, empty):
    with pytest.raises(NotDue, match="key is set"):
        read(kind, lambda _: pytest.fail("asked"), config=QUERIES, **empty)


def test_unstop_has_no_reader_yet():
    with pytest.raises(NotDue, match="no reader"):
        read(SourceKind.unstop, "")


def test_a_months_allowance_is_spread_and_never_passed():
    limit = Allowance("sample", per_month=200, per_day=6)
    one = uuid4()
    used = 0
    for number in range(1, 32):
        while limit.take(one, [one], date(2027, 1, number)) is not None:
            used += 1
    assert 180 <= used <= 200
    small = Allowance("small", per_month=5, per_day=6)
    days = [date(2027, 1, n) for n in range(1, 32) for _ in range(3)]
    assert sum(small.take(one, [one], day) is not None for day in days) == 5
    assert small.take(one, [one], date(2027, 2, 1)) is not None


def test_sources_of_one_service_share_the_day():
    limit = Allowance("shared", per_month=200, per_day=6)
    ids = [UUID(int=n) for n in range(4)]
    counts = [0] * 4
    for number in (1, 2):
        for place, one in enumerate(ids):
            while limit.take(one, ids, date(2027, 1, number)) is not None:
                counts[place] += 1
    assert sum(counts) == 12
    assert min(counts) >= 2


# --- Competitions and hackathons --------------------------------------------


def test_kaggle_lists_competitions_that_can_still_be_joined():
    found, requests = read(SourceKind.kaggle, sample("kaggle.json"))
    [draft] = found.drafts
    assert draft.role == "Predict River Levels"
    assert draft.deadline == date(2027, 2, 8)
    assert (draft.event_start, draft.event_end) == (date(2026, 12, 20), date(2027, 2, 15))
    assert (draft.prize, draft.team_size_max) == ("10,000 Usd", 5)
    assert found.complete
    assert requests[0].headers["authorization"].startswith("Basic ")


def test_kaggles_older_bare_list_reads_the_same():
    bare = json.dumps(json.loads(sample("kaggle.json"))["competitions"])
    assert drafts_of(SourceKind.kaggle, bare) == drafts_of(SourceKind.kaggle, sample("kaggle.json"))


@pytest.mark.parametrize(
    ("kind", "empty"),
    [(SourceKind.kaggle, '{"competitions": []}'), (SourceKind.codeforces, '{"status": "OK"}')],
)
def test_a_list_that_is_never_empty_fails_when_it_is(kind, empty):
    with pytest.raises(ReadFailed):
        read(kind, empty)


def test_codeforces_takes_only_contests_to_come():
    found, _ = read(SourceKind.codeforces, sample("codeforces.json"))
    dated, undated = found.drafts
    assert (dated.external_id, dated.event_start) == ("9103", date(2027, 1, 14))
    assert undated.event_start is None
    assert all(d.status == OpeningStatus.upcoming for d in found.drafts)


@pytest.mark.parametrize("page", ["mlh_data.html", "mlh_cards.html"])
def test_mlh_reads_its_data_or_its_cards_the_same(page):
    found, requests = read(
        SourceKind.mlh, sample(page), url="https://mlh.example/seasons/2026/events"
    )
    assert requests[0].url.path == "/seasons/2027/events"
    drafts = {draft.external_id: draft for draft in found.drafts}
    assert set(drafts) == {"backwater-hacks-2027-01-16", "anywhere-hacks-2027-02-05"}
    india = drafts["backwater-hacks-2027-01-16"]
    assert (india.location, india.event_end) == ("Kottayam, Kerala, India", date(2027, 1, 17))
    assert india.official_url == "https://backwater.example/"
    assert drafts["anywhere-hacks-2027-02-05"].work_mode == WorkMode.remote


def test_mlh_season_starts_in_july():
    assert season_of(date(2026, 6, 30)) == 2026
    assert season_of(date(2026, 7, 1)) == 2027


def test_devfolio_reads_the_pages_own_data():
    found = drafts_of(SourceKind.devfolio, sample("devfolio.html"))
    assert set(found) == {"monsoon-hack", "cloud-jam"}
    monsoon = found["monsoon-hack"]
    assert monsoon.official_url == "https://monsoon-hack.devfolio.co/"
    assert monsoon.deadline == date(2027, 1, 30)
    assert (monsoon.team_size_min, monsoon.team_size_max) == (2, 4)
    assert (monsoon.event_start, monsoon.event_end) == (date(2027, 2, 6), date(2027, 2, 7))
    assert monsoon.status == OpeningStatus.open
    assert found["cloud-jam"].status == OpeningStatus.upcoming


def test_devfolio_falls_back_to_links_without_dates():
    page = (
        '<a href="https://docs.devfolio.co/"><h3>Guide</h3><p>Online</p></a>'
        '<a href="https://sea-hack.devfolio.co/"><h3>Sea Hack</h3><p>Online</p></a>'
        '<a href="https://far.devfolio.co/"><h3>Far</h3><p>Berlin</p></a>'
    )
    [draft] = drafts_of(SourceKind.devfolio, page).values()
    assert (draft.external_id, draft.deadline, draft.event_start) == ("sea-hack", None, None)


# --- All of them ------------------------------------------------------------

EVERY = {
    SourceKind.gsoc: ("gsoc.html", {}),
    SourceKind.lfx: ("lfx.html", {}),
    SourceKind.outreachy: ("outreachy.html", {}),
    SourceKind.surge: ("surge_dates.html", {}),
    SourceKind.sure: ("sure.html", {}),
    SourceKind.srip: ("srip.html", {}),
    SourceKind.greenhouse: ("greenhouse.json", {"board": "sample"}),
    SourceKind.lever: ("lever.json", {"company": "sample"}),
    SourceKind.jsearch: ("jsearch.json", QUERIES),
    SourceKind.adzuna: ("adzuna.json", QUERIES),
    SourceKind.kaggle: ("kaggle.json", {}),
    SourceKind.codeforces: ("codeforces.json", {}),
    SourceKind.mlh: ("mlh_data.html", {}),
    SourceKind.devfolio: ("devfolio.html", {}),
}
PAGE = "https://program.example/seasons/2027/events"


def test_every_kind_with_a_site_has_a_reader():
    assert set(READERS) == set(SourceKind) - {SourceKind.alert_email}
    assert set(READERS) == set(EVERY) | {SourceKind.unstop}


@pytest.mark.parametrize("kind", EVERY)
def test_reading_the_same_page_twice_gives_the_same_openings(kind):
    name, config = EVERY[kind]
    first, _ = read(kind, sample(name), url=PAGE, config=config)
    second, _ = read(kind, sample(name), url=PAGE, config=config)
    assert first.drafts == second.drafts
    ids = [draft.external_id for draft in first.drafts]
    assert ids and len(ids) == len(set(ids))


@pytest.mark.parametrize("kind", EVERY)
def test_every_draft_can_be_stored(kind):
    name, config = EVERY[kind]
    for draft in read(kind, sample(name), url=PAGE, config=config)[0].drafts:
        assert draft.role and draft.organisation
        assert web_link(draft.official_url) and web_link(draft.source_url)
        if draft.opening_date or draft.deadline:
            assert web_link(draft.dates_source_url)


@pytest.mark.parametrize("kind", EVERY)
@pytest.mark.parametrize(
    "broken",
    ["", "<html><body>Oops</body></html>", "null", "[1, null, []]", '{"jobs": 3}', "{" * 5000]
    + ['{"jobs": [1], "results": [2], "result": [3], "competitions": [4], "status": "OK"}'],
)
def test_broken_input_fails_plainly_or_finds_nothing(kind, broken):
    """Never a crash, and never an empty list that would close everything."""
    try:
        found, _ = read(kind, broken, url=PAGE, config=EVERY[kind][1])
    except ReadFailed as error:
        assert "http" not in str(error)
    else:
        assert not found.drafts
        assert not found.complete
