"""JSearch and Adzuna: search services with a free key and a request limit.

A search never shows everything, so nothing is closed because a search did not return it.
Links in the results are kept as they are and never opened.
"""

from typing import Any

from app.enums import OpeningType, WorkMode
from app.openings import classify
from app.openings.drafts import OpeningDraft
from app.scanner.client import is_never_open
from app.scanner.errors import NotDue, ReadFailed
from app.scanner.readers.base import Found, Reading
from app.scanner.readers.structured import first
from app.scanner.readers.text import plain, web_link
from app.scanner.state import Allowance

JSEARCH = "https://api.openwebninja.com/jsearch/search-v2"
# The free plan stops at 200 requests a month, counted from the day the key was made. Six a day
# stays under that for any 31 days, whenever the count starts.
JSEARCH_LIMIT = Allowance("jsearch", per_month=200, per_day=6)

ADZUNA = "https://api.adzuna.com/v1/api/jobs/in/search/1"
# Adzuna shows the limit only inside each account, so this stays far below any it has published.
ADZUNA_LIMIT = Allowance("adzuna", per_month=600, per_day=20)
ADZUNA_SPACING_SECONDS = 3

MAX_YEARS_ASKED = 2


def _queries(reading: Reading) -> list[str]:
    given = reading.config.get("queries")
    queries = [plain(q, 100) for q in given] if isinstance(given, list) else []
    queries = [q for q in dict.fromkeys(queries) if q]
    if not queries:
        raise ReadFailed("The source has no search terms in its “queries” setting")
    return queries


def _search(reading: Reading, limit: Allowance, searches: list[Any], run) -> Found:
    """Run today's part of the searches, going on where the last scan stopped."""
    drafts: dict[str, OpeningDraft] = {}
    done = unreadable = 0
    stopped = ""
    for _ in searches:
        turn = limit.take(reading.source_id, reading.sharing, reading.today)
        if turn is None:
            break
        try:
            jobs = run(searches[turn % len(searches)])
        except ReadFailed as error:
            if not done:
                raise
            # What the earlier searches found has been paid for, so it is kept.
            stopped = f". Then it stopped: {error}"
            break
        for job in jobs:
            if isinstance(job, OpeningDraft):
                drafts.setdefault(job.external_id, job)
            else:
                unreadable += 1
        done += 1
    if not done:
        raise NotDue("Today's share of the service's request limit is used")
    note = f"{done} of {len(searches)} searches today"
    if unreadable:
        note += f", {unreadable} results lacked a title, employer or link"
    return Found(list(drafts.values()), complete=False, note=note + stopped)


def read_jsearch(reading: Reading) -> Found:
    key = reading.settings.jsearch_api_key.get_secret_value()
    if not key:
        raise NotDue("No JSearch key is set on the server")
    queries = _queries(reading)
    searches = [{"query": f"{query} in India"} for query in queries]
    searches += [{"query": f"{query} remote", "work_from_home": "true"} for query in queries]

    def run(search: dict[str, str]) -> list[OpeningDraft | None]:
        # No second try: every request counts against the month.
        data = reading.client.get_json(
            JSEARCH,
            params={**search, "country": "in", "date_posted": "week", "num_pages": 1},
            headers={"x-api-key": key},
            retry=False,
        )
        found = data.get("data") if isinstance(data, dict) else None
        jobs = found.get("jobs") if isinstance(found, dict) else found
        if not isinstance(jobs, list):
            raise ReadFailed("JSearch did not send a list of jobs")
        good = [job for job in jobs if not (isinstance(job, dict) and _asks_for_years(job))]
        return [_jsearch_job(job) if isinstance(job, dict) else None for job in good]

    return _search(reading, JSEARCH_LIMIT, searches, run)


def _asks_for_years(job: dict[str, Any]) -> bool:
    years = job.get("required_experience_years")
    return isinstance(years, int | float) and years > MAX_YEARS_ASKED


def _jsearch_job(job: dict[str, Any]) -> OpeningDraft | None:
    title, employer = plain(job.get("job_title")), plain(job.get("employer_name"))
    link, is_official = _apply_link(job)
    if not (job.get("job_id") and title and employer and link):
        return None
    is_remote = job.get("job_is_remote") is True
    kinds = job.get("job_employment_types")
    kinds = kinds if isinstance(kinds, list) else [job.get("job_employment_type")]
    is_intern = any("intern" in str(kind).lower() for kind in kinds)
    location = _jsearch_place(job)
    return OpeningDraft(
        external_id=str(job["job_id"]),
        type=OpeningType.internship if is_intern else classify.job_type(title),
        organisation=employer,
        role=title,
        official_url=link,
        source_url=web_link(job.get("job_google_link")) or link,
        is_official=is_official,
        role_category=classify.role_category(title),
        location=location,
        work_mode=WorkMode.remote if is_remote else classify.work_mode(title, location),
        stipend=plain(job.get("job_salary_string")),
    )


def _apply_link(job: dict[str, Any]) -> tuple[str, bool]:
    """The employer's own link when there is one, and whether it is."""
    options = job.get("apply_options")
    options = [o for o in options if isinstance(o, dict)] if isinstance(options, list) else []
    main = web_link(job.get("job_apply_link"))
    links = [(main, job.get("job_apply_is_direct") is True)]
    links += [(web_link(o.get("apply_link")), o.get("is_direct") is True) for o in options]
    for link, is_direct in links:
        if link and is_direct and not is_never_open(link):
            return link, True
    return next(((link, False) for link, _ in links if link), ("", False))


def _jsearch_place(job: dict[str, Any]) -> str:
    country = plain(job.get("job_country"))
    country = "India" if country.upper() == "IN" else country
    parts = [plain(job.get("job_city")), plain(job.get("job_state"))]
    if not any(parts):
        parts = [plain(job.get("job_location"))]
    if country.lower() not in ", ".join(parts).lower():
        parts.append(country)
    return ", ".join(part for part in parts if part)


def read_adzuna(reading: Reading) -> Found:
    settings = reading.settings
    app_key = settings.adzuna_app_key.get_secret_value()
    if not (settings.adzuna_app_id and app_key):
        raise NotDue("No Adzuna key is set on the server")
    reading.client.at_least(ADZUNA_SPACING_SECONDS)

    def run(query: str) -> list[OpeningDraft | None]:
        data = reading.client.get_json(
            ADZUNA,
            params={
                "app_id": settings.adzuna_app_id,
                "app_key": app_key,
                "what": query,
                "results_per_page": 50,
                "max_days_old": 14,
                "sort_by": "date",
                "content-type": "application/json",
            },
            retry=False,
        )
        jobs = data.get("results") if isinstance(data, dict) else None
        if not isinstance(jobs, list):
            raise ReadFailed("Adzuna did not send a list of jobs")
        return [_adzuna_job(job) if isinstance(job, dict) else None for job in jobs]

    return _search(reading, ADZUNA_LIMIT, _queries(reading), run)


def _adzuna_job(job: dict[str, Any]) -> OpeningDraft | None:
    company, place = job.get("company"), job.get("location")
    title = plain(job.get("title"))
    employer = plain(company.get("display_name")) if isinstance(company, dict) else ""
    # Kept as Adzuna gives it. The API offers no other link to the ad.
    link = web_link(job.get("redirect_url"))
    if not (job.get("id") and title and employer and link):
        return None
    location = plain(first(place, "display_name")) if isinstance(place, dict) else ""
    # Only the India list is searched.
    if "india" not in location.lower():
        location = f"{location}, India" if location else "India"
    return OpeningDraft(
        external_id=str(job["id"]),
        type=classify.job_type(title),
        organisation=employer,
        role=title,
        official_url=link,
        source_url=link,
        role_category=classify.role_category(title),
        location=location,
        work_mode=classify.work_mode(title, location),
    )
