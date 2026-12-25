"""Greenhouse and Lever: the public job feed of one company."""

import re
from typing import Any

from app.enums import WorkMode
from app.openings import classify
from app.openings.drafts import OpeningDraft
from app.scanner.errors import ReadFailed
from app.scanner.readers.base import Found, Reading
from app.scanner.readers.text import day, plain, web_link

GREENHOUSE = "https://boards-api.greenhouse.io/v1/boards/{board}/jobs"
LEVER = "https://api.lever.co/v0/postings/{company}"
LEVER_PAGE = 100
LEVER_MAX_PAGES = 30


def _company(reading: Reading, setting: str) -> tuple[str, str]:
    """The company's id in its feed's address, and its name for people."""
    slug = reading.config.get(setting)
    if not isinstance(slug, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", slug):
        raise ReadFailed(f"The source's “{setting}” setting is missing or not valid")
    return slug, plain(reading.config.get("organisation")) or slug.replace("-", " ").title()


def _found(drafts: list[OpeningDraft], broken: int, whole: bool = True) -> Found:
    if broken and not drafts:
        raise ReadFailed("The feed's jobs no longer have the fields they should")
    # A job that could not be read must not look like one that was taken down.
    note = f"{broken} jobs could not be read" if broken else ""
    return Found(drafts, complete=whole and not broken, note=note)


def read_greenhouse(reading: Reading) -> Found:
    board, organisation = _company(reading, "board")
    # Without content=true the whole list is well under 1 MB even for a large company. With it,
    # every job carries its full description, which the small server would hold only to drop.
    data = reading.client.get_json(GREENHOUSE.format(board=board))
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        raise ReadFailed("The Greenhouse feed has no list of jobs")
    drafts: dict[str, OpeningDraft] = {}
    broken = 0
    for job in jobs:
        draft = _greenhouse_job(job, organisation) if isinstance(job, dict) else None
        if draft:
            drafts[draft.external_id] = draft
        else:
            broken += 1
    meta = data.get("meta")
    total = meta.get("total") if isinstance(meta, dict) else None
    whole = not isinstance(total, int) or total <= len(jobs)
    return _found(list(drafts.values()), broken, whole)


def _greenhouse_job(job: dict[str, Any], organisation: str) -> OpeningDraft | None:
    title, link = plain(job.get("title")), web_link(job.get("absolute_url"))
    if not (job.get("id") and title and link):
        return None
    place = job.get("location")
    location = plain(place.get("name")) if isinstance(place, dict) else ""
    published = day(job.get("first_published"))
    return OpeningDraft(
        external_id=str(job["id"]),
        type=classify.job_type(title),
        organisation=organisation,
        role=title,
        official_url=link,
        source_url=link,
        is_official=True,
        role_category=classify.role_category(title),
        location=location,
        work_mode=classify.work_mode(title, location),
        opening_date=published,
        dates_source_url=link if published else None,
    )


def read_lever(reading: Reading) -> Found:
    company, organisation = _company(reading, "company")
    drafts: dict[str, OpeningDraft] = {}
    seen: set[str] = set()
    broken = 0
    for page in range(LEVER_MAX_PAGES):
        jobs = reading.client.get_json(
            LEVER.format(company=company),
            params={"mode": "json", "skip": page * LEVER_PAGE, "limit": LEVER_PAGE},
        )
        if not isinstance(jobs, list):
            raise ReadFailed("The Lever feed is not a list of jobs")
        ids = {str(job["id"]) for job in jobs if isinstance(job, dict) and job.get("id")}
        if jobs and ids <= seen:
            # The same page again: paging does not work, so the end was never seen.
            return _found(list(drafts.values()), broken, whole=False)
        seen |= ids
        for job in jobs:
            draft = _lever_job(job, organisation) if isinstance(job, dict) else None
            if draft:
                drafts[draft.external_id] = draft
            else:
                broken += 1
        if len(jobs) < LEVER_PAGE:
            return _found(list(drafts.values()), broken)
    return _found(list(drafts.values()), broken, whole=False)


def _lever_job(job: dict[str, Any], organisation: str) -> OpeningDraft | None:
    title, link = plain(job.get("text")), web_link(job.get("hostedUrl"))
    if not (job.get("id") and title and link):
        return None
    groups = job.get("categories") if isinstance(job.get("categories"), dict) else {}
    places = groups.get("allLocations")
    if not isinstance(places, list) or not places:
        places = [groups.get("location")]
    location = "; ".join(place for place in (plain(p, 100) for p in places) if place)
    if job.get("country") == "IN" and not classify.in_india(location):
        location = f"{location}, India" if location else "India"
    modes = {"remote": WorkMode.remote, "hybrid": WorkMode.hybrid}
    modes |= {"onsite": WorkMode.onsite, "on-site": WorkMode.onsite}
    mode = modes.get(str(job.get("workplaceType")).lower(), classify.work_mode(title, location))
    commitment = plain(groups.get("commitment"))
    return OpeningDraft(
        external_id=str(job["id"]),
        type=classify.job_type(f"{title} {commitment}"),
        organisation=organisation,
        role=title,
        official_url=link,
        source_url=link,
        is_official=True,
        role_category=classify.role_category(title),
        location=location,
        work_mode=mode,
    )
