"""The sources a new server starts with.

The checks behind the notes used saved copies of the sites, so every source that reads a site
starts turned off. An admin repeats the check on the live site, enters the date and turns it on.
"""

from typing import Any

from app.enums import SourceKind

_REPEAT = "Checked on saved copies in October to December 2026. Repeat it before turning this on."


def _site(
    kind: SourceKind,
    name: str,
    url: str,
    note: str,
    *,
    config: dict[str, Any] | None = None,
    seconds: float = 2,
    credit: tuple[str, str] | None = None,
) -> dict[str, Any]:
    return {
        "kind": kind,
        "name": name,
        "url": url,
        "config": config or {},
        "enabled": False,
        "min_seconds_between_requests": seconds,
        "attribution_label": credit[0] if credit else None,
        "attribution_url": credit[1] if credit else None,
        "terms_note": f"{note} {_REPEAT}",
    }


def _alerts(name: str, url: str, domain: str, note: str) -> dict[str, Any]:
    """Alert emails that users forward. The site itself is never opened."""
    return {
        "kind": SourceKind.alert_email,
        "name": name,
        "url": url,
        "config": {"sender_domains": [domain]},
        "enabled": True,
        "terms_note": note,
    }


_NO_OPEN = "Its terms ban automated reading of the site, so only forwarded alert emails are read."
_GREENHOUSE = (
    "robots.txt allows the job feed. It is a public Greenhouse feed. The company's terms page "
    "could not be opened."
)
_LEVER = (
    "robots.txt allows everything, with 1 second between requests. Lever says published "
    "postings are public."
)
_JOB_SEARCHES = [
    "software engineer intern",
    "software developer fresher",
    "machine learning intern",
    "data science intern",
    "data analyst fresher",
    "research intern computer science",
]

STARTING_SOURCES: list[dict[str, Any]] = [
    _site(
        SourceKind.gsoc,
        "Google Summer of Code",
        "https://developers.google.com/open-source/gsoc/timeline",
        "robots.txt allows the page. Content is CC BY 4.0, which asks for credit.",
        credit=(
            "Google Summer of Code, CC BY 4.0",
            "https://developers.google.com/open-source/gsoc/timeline",
        ),
    ),
    _site(
        SourceKind.lfx,
        "LFX Mentorship",
        "https://www.linuxfoundation.org/about/mentorship-programs/",
        "robots.txt of the mentorship site allows everything. Content is CC BY 3.0, and no limit "
        "on automated access was found. The list of mentorships loads by script from an address "
        "that is not documented, so this reads the page that describes the terms instead. That "
        "page is on another host, whose robots.txt still needs a first check.",
        credit=(
            "The Linux Foundation, CC BY 3.0",
            "https://www.linuxfoundation.org/about/mentorship-programs/",
        ),
    ),
    _site(
        SourceKind.outreachy,
        "Outreachy",
        "https://www.outreachy.org/docs/applicant/",
        "robots.txt could not be read. Keep this off until it can. Content is CC BY 3.0. "
        "Students in India can join only the May to August cohort.",
        credit=("Outreachy, CC BY 3.0", "https://www.outreachy.org/"),
    ),
    _site(
        SourceKind.surge,
        "SURGE, IIT Kanpur",
        "https://surge.iitk.ac.in/important-dates",
        "robots.txt allows the page. No terms were found.",
        config={"more_pages": ["https://surge.iitk.ac.in/eligibility"]},
    ),
    _site(
        SourceKind.sure,
        "SURE, IIT Hyderabad",
        "https://iith.ac.in/research/SURE/",
        "robots.txt blocks no page. No terms were found. The dates are on a news page that is "
        "new each year: put its address in “more_pages” when a round is announced.",
        config={
            "more_pages": [
                "https://www.iith.ac.in/news/2026/02/27/Summer-Undergraduate-Research-Exposure/"
            ]
        },
    ),
    _site(
        SourceKind.srip,
        "SRIP, IIT Gandhinagar",
        "https://srip.iitgn.ac.in/info/guidelines/",
        "robots.txt allows everything, except bots that collect AI training data. No terms were "
        "found.",
    ),
    _site(
        SourceKind.greenhouse,
        "Rubrik",
        "https://boards.greenhouse.io/rubrik",
        _GREENHOUSE,
        config={"board": "rubrik", "organisation": "Rubrik"},
        seconds=1,
    ),
    _site(
        SourceKind.greenhouse,
        "Databricks",
        "https://boards.greenhouse.io/databricks",
        _GREENHOUSE,
        config={"board": "databricks", "organisation": "Databricks"},
        seconds=1,
    ),
    _site(
        SourceKind.lever,
        "Meesho",
        "https://jobs.lever.co/meesho",
        _LEVER,
        config={"company": "meesho", "organisation": "Meesho"},
        seconds=1,
    ),
    _site(
        SourceKind.lever,
        "CRED",
        "https://jobs.lever.co/cred",
        _LEVER,
        config={"company": "cred", "organisation": "CRED"},
        seconds=1,
    ),
    _site(
        SourceKind.jsearch,
        "JSearch",
        "https://www.openwebninja.com/api/jsearch",
        "Search service with a free key: 200 requests a month, up to 10 jobs each. India "
        "coverage needs a test.",
        config={"queries": _JOB_SEARCHES},
        seconds=1,
    ),
    _site(
        SourceKind.adzuna,
        "Adzuna",
        "https://www.adzuna.in",
        "Search service with a free key. Each listing must show the Adzuna label and link. Its "
        "terms, read on 25 December 2026, ask for a licence when listings are shown behind a "
        "sign-in, as this app does. Ask Adzuna before turning this on. India coverage and the "
        "free limit need a test.",
        config={"queries": _JOB_SEARCHES},
        seconds=3,
        credit=("Jobs by Adzuna", "https://www.adzuna.in"),
    ),
    _site(
        SourceKind.kaggle,
        "Kaggle",
        "https://www.kaggle.com/competitions",
        "Read through Kaggle's official API with a free account. Its terms still need a check.",
    ),
    _site(
        SourceKind.codeforces,
        "Codeforces",
        "https://codeforces.com/contests",
        "Public API without a key, at most one request every 2 seconds. Its terms still need a "
        "check.",
    ),
    _site(
        SourceKind.mlh,
        "MLH",
        "https://www.mlh.com/seasons/2027/events",
        "robots.txt allows the page. The terms still need a check. The year in the address "
        "follows the season by itself.",
    ),
    _site(
        SourceKind.devfolio,
        "Devfolio",
        "https://devfolio.co/hackathons/open",
        "robots.txt allows the page, and the terms do not mention automated reading.",
    ),
    _site(
        SourceKind.unstop,
        "Unstop",
        "https://unstop.com",
        "robots.txt allows the pages, but the terms could not be read. Keep this off until they "
        "are. There is no reader for the site yet.",
    ),
    _alerts("LinkedIn alerts", "https://www.linkedin.com/jobs/", "linkedin.com", _NO_OPEN),
    _alerts("Naukri alerts", "https://www.naukri.com/", "naukri.com", _NO_OPEN),
    _alerts("Internshala alerts", "https://internshala.com/", "internshala.com", _NO_OPEN),
    _alerts("Devpost alerts", "https://devpost.com/", "devpost.com", _NO_OPEN),
    _alerts(
        "Unstop alerts",
        "https://unstop.com/",
        "unstop.com",
        "Only forwarded alert emails are read.",
    ),
]

# The setting that tells two sources of one kind apart. Other kinds are added only once.
_TELLS_APART = {
    SourceKind.greenhouse: "board",
    SourceKind.lever: "company",
    SourceKind.alert_email: "sender_domains",
}


def identity(kind: str, config: dict[str, Any]) -> set[tuple[str, str]]:
    """What a source reads, so that one an admin renamed or edited is still recognised."""
    setting = _TELLS_APART.get(SourceKind(kind))
    if setting is None:
        return {(str(kind), "")}
    value = config.get(setting)
    values = value if isinstance(value, list) else [value]
    return {(str(kind), str(item).lower()) for item in values}
