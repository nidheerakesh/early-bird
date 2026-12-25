"""Titles, places, links and eligibility. No database needed."""

from datetime import date
from types import SimpleNamespace

import pytest

from app.enums import Eligibility, OpeningType, RoleCategory, WorkMode
from app.openings import classify, matching, places
from app.openings.eligibility import branch_allowed, check


@pytest.mark.parametrize(
    "title",
    [
        "Software Engineer",
        "Software Engineer I",
        "Software Engineer 1",
        "SDE-1",
        "SDE I/II",
        "Software Engineer I or II",
        "Member of Technical Staff",
        "Graduate Engineer Trainee",
        "Software Engineer, New Grad (2027 batch)",
        "Backend Developer (0-2 years)",
        "Developer 3 months contract",
        "Web3 Developer",
        "C++ Developer",
        "Junior Research Fellow",
        "Senior Data Science Intern",
        "Leading Edge Software Developer",
    ],
)
def test_entry_level_titles(title):
    assert classify.is_early_career(title)


@pytest.mark.parametrize(
    "title",
    [
        "SDE II",
        "SDE-II",
        "SDE 2",
        "SDE-2",
        "SDE2",
        "Software Engineer 2",
        "Software Engineer II, Payments",
        "Software Engineer III",
        "Software Engineer - 3",
        "Senior Software Engineer",
        "Sr. Data Scientist",
        "Staff Engineer",
        "Principal Member of Technical Staff",
        "Senior Member of Technical Staff",
        "Tech Lead",
        "Engineering Manager",
        "Data Architect",
        "Backend Engineer (3-5 years)",
        "Backend Engineer, 2+ yrs",
        "Developer with 4 years experience",
        "Software Engineer L5",
        "Engineer IC4",
        "Data Scientist Level 2",
        "Mid-Level Developer",
        "Postdoctoral Researcher",
        "Manager, Software Internships",
    ],
)
def test_senior_titles(title):
    assert not classify.is_early_career(title)


@pytest.mark.parametrize(
    ("title", "category"),
    [
        ("Machine Learning Engineer", RoleCategory.ml),
        ("GenAI Intern", RoleCategory.ml),
        ("Research Intern", RoleCategory.research),
        ("Data Analyst", RoleCategory.data),
        ("SDE Intern", RoleCategory.software),
        ("SDE-1", RoleCategory.software),
        ("Member of Technical Staff", RoleCategory.software),
        ("Software Engineer, Marketing Platform", RoleCategory.software),
        ("Python Intern", RoleCategory.software),
        ("Account Executive, AI", RoleCategory.other),
        ("Sales Engineer, Data", RoleCategory.other),
        ("Data Center Technician", RoleCategory.other),
        ("Data Entry Operator", RoleCategory.other),
        ("Market Research Intern", RoleCategory.other),
        ("Mechanical Design Intern", RoleCategory.other),
    ],
)
def test_role_category(title, category):
    assert classify.role_category(title) == category


def test_job_type():
    assert classify.job_type("Summer Internship 2027") == OpeningType.internship
    assert classify.job_type("Internal Tools Engineer") == OpeningType.job
    assert classify.job_type("Graduate Engineer Trainee") == OpeningType.job
    assert classify.job_type("Internship Program Manager") == OpeningType.job


@pytest.mark.parametrize(
    ("texts", "mode"),
    [
        (("Bengaluru (Hybrid)", ""), WorkMode.hybrid),
        (("Remote - India",), WorkMode.remote),
        (("Online",), WorkMode.remote),
        (("Pune", "Engineer, Online Services"), WorkMode.unknown),
        (("Pune, not remote",), WorkMode.onsite),
        (("On-site, Kochi",), WorkMode.onsite),
        (("Kochi",), WorkMode.unknown),
        (("Remote sensing lab",), WorkMode.unknown),
    ],
)
def test_work_mode(texts, mode):
    assert classify.work_mode(*texts) == mode


@pytest.mark.parametrize(
    ("location", "remote"),
    [
        ("Bengaluru, Karnataka, India", False),
        ("San Francisco, CA; Bangalore, India", False),
        ("Remote - India or US", True),
        ("Remote", True),
        ("", False),
        ("", True),
        ("Remote - Worldwide", True),
        ("Remote, APAC", True),
        ("Anywhere", True),
        ("Everywhere, Worldwide", True),
        ("Remote (EST hours)", True),
        ("Berlin; Remote", True),
        ("Multiple locations", False),
        ("Hosur, TN", False),
        ("IN", False),
        ("Remote, IN", True),
    ],
)
def test_places_open_to_india(location, remote):
    assert places.open_to_india(location, remote=remote)


@pytest.mark.parametrize(
    ("location", "remote"),
    [
        ("San Francisco, California", False),
        ("New York, NY", False),
        ("Raleigh, NC", False),
        ("London", False),
        ("Hyderabad, Pakistan", False),
        ("Indianapolis, Indiana", False),
        ("Hybrid - Amsterdam", False),
        ("Remote - US only", True),
        ("Remote (US)", True),
        ("US Remote", True),
        ("Remote, U.S.", True),
        ("Remote in Canada", True),
        ("Remote - EMEA", True),
        ("United States", True),
        ("Remote, excluding India", True),
        ("Remote - outside India", True),
    ],
)
def test_places_closed_to_india(location, remote):
    assert not places.open_to_india(location, remote=remote)


@pytest.mark.parametrize(
    ("title", "rules", "is_open"),
    [
        ("Software Engineer (Remote, US)", "", False),
        ("Software Engineer - US Remote", "", False),
        ("Software Engineer", "Must be authorized to work in the United States.", False),
        ("Software Engineer", "You must be based in the UK", False),
        ("Hackathon", "Open to US residents only", False),
        ("Hackathon", "Only open to students in Canada", False),
        ("Software Engineer", "Contact us only by email. Work with us from anywhere.", True),
        ("Software Engineer", "Only for people who like working with us", True),
        ("Software Engineer", "Open to students in the US and India only", True),
        ("Hackathon", "Students inside and outside India may join", True),
        ("Hackathon", "Not open to India", False),
        ("Software Engineer", "Our customers are in the US", True),
    ],
)
def test_wording_that_ties_remote_work_to_a_country(title, rules, is_open):
    assert places.open_to_india("Remote", remote=True, title=title, rules=rules) is is_open


def test_cities_have_one_spelling():
    assert places.cities("Bangalore, Karnataka, India") == {"bengaluru"}
    assert places.cities("Gurgaon | Noida") == {"gurugram", "noida"}
    assert places.cities("India") == frozenset()
    assert places.cities("Remote - India") == {"remote"}
    assert places.cities("Hosur, Tamil Nadu") == {"hosur"}


@pytest.mark.parametrize(
    ("one", "two"),
    [
        ("https://Jobs.Example/a/1/", "http://www.jobs.example/a/1?utm_source=x&fbclid=2"),
        ("https://jobs.example/a?b=1&c=2", "https://jobs.example/a?c=2&b=1&ref=mail#apply"),
        ("https://boards.greenhouse.io/acme/jobs/123", "https://acme.example/careers?gh_jid=123"),
        (
            "https://boards.greenhouse.io/acme/jobs/123",
            "https://job-boards.greenhouse.io/acme/jobs/123?gh_src=abc",
        ),
        (
            "https://jobs.lever.co/acme/0a1b2c3d-0000-4000-8000-000000000001",
            "https://jobs.lever.co/acme/0a1b2c3d-0000-4000-8000-000000000001/apply?lever-source=x",
        ),
        (
            "https://www.linkedin.com/comm/jobs/view/99887766?trk=eml",
            "https://in.linkedin.com/jobs/view/sde-intern-at-acme-99887766",
        ),
        ("https://www.adzuna.in/land/ad/555?se=abc&v=1", "https://www.adzuna.in/details/555"),
    ],
)
def test_same_link(one, two):
    assert matching.link_id(one) == matching.link_id(two)


def test_different_links():
    assert matching.link_id("https://jobs.example/?id=1") != matching.link_id(
        "https://jobs.example/?id=2"
    )
    assert matching.link_id("https://jobs.example/#/job/1") != matching.link_id(
        "https://jobs.example/#/job/2"
    )
    assert not matching.is_web_link("javascript:alert(1)")
    assert not matching.is_web_link("https://[broken")
    matching.link_id("https://[broken")


def test_clean_link_keeps_what_the_page_needs():
    assert (
        matching.clean_link("https://Jobs.Example/View/?id=A%20b&utm_medium=x&source=feed#top")
        == "https://jobs.example/View/?id=A%20b&source=feed"
    )


def test_names_are_compared_loosely():
    assert matching.plain_organisation("Acme Technologies Pvt. Ltd.") == "acme technologies"
    assert matching.plain_organisation("The Acme India Private Limited") == "acme"
    assert matching.plain_organisation("India") == "india"
    assert matching.plain("C++ Engineer") != matching.plain("C# Engineer")
    assert matching.plain("Software Engineer – Intern") == matching.plain(
        "software engineer, intern"
    )


def test_key_parts():
    job = matching.identify(
        type="internship",
        organisation="Acme Inc",
        role="SDE Intern 2027",
        official_url="https://acme.example/jobs/1/",
    )
    assert job.key == "job|acme|sde intern 2027|2027|acme.example/jobs/1"
    event = matching.identify(
        type="hackathon",
        organisation="Acme",
        role="Hack Night",
        official_url="https://acme.example/hack",
        event_start=date(2027, 2, 1),
    )
    assert event.key == "event|acme|hack night|2027-02-01|"
    long = matching.identify(
        type="job", organisation="A", role="r", official_url="https://a.example/" + "x|" * 1500
    )
    assert len(long.key) < 500 and long.key.count("|") == 4


# --- Eligibility --------------------------------------------------------------


def rules(**kwargs):
    return SimpleNamespace(
        **{
            "eligible_batches": [],
            "eligible_branches": [],
            "eligible_semesters": [],
            "min_cpi": None,
            "eligibility_text": "",
            **kwargs,
        }
    )


def student(**kwargs):
    return SimpleNamespace(
        **{"batch_year": 2028, "branch": "CSE", "semester": 5, "cpi": 8.2, **kwargs}
    )


EMPTY = student(batch_year=None, branch=None, semester=None, cpi=None)


@pytest.mark.parametrize(
    ("opening", "who", "answer", "reason"),
    [
        (rules(), student(), "unclear", "Doesn't say who can apply"),
        (
            rules(eligibility_text="Any student"),
            student(),
            "unclear",
            "Read who can apply to check this",
        ),
        (rules(eligible_batches=[2028]), student(), "eligible", "Open to the 2028 batch"),
        (
            rules(eligible_batches=[2027]),
            student(),
            "ineligible",
            "For the 2027 batch; you are 2028",
        ),
        (
            rules(eligible_batches=[2027, 2026]),
            student(),
            "ineligible",
            "For the 2026 and 2027 batches; you are 2028",
        ),
        (
            rules(eligible_batches=[2028]),
            EMPTY,
            "unclear",
            "Add your batch year in your profile to check this",
        ),
        (
            rules(eligible_batches=[2028]),
            None,
            "unclear",
            "Add your batch year in your profile to check this",
        ),
        (
            rules(eligible_semesters=[5, 6], min_cpi=6),
            EMPTY,
            "unclear",
            "Add your semester and CPI in your profile to check this",
        ),
        (rules(eligible_semesters=[5, 6], min_cpi=6), student(), "eligible", "Open to semester 5"),
        (
            rules(eligible_semesters=[3]),
            student(),
            "ineligible",
            "For semester 3; you are in semester 5",
        ),
        (
            rules(eligible_batches=[2028], min_cpi=8.5),
            student(),
            "ineligible",
            "Needs a CPI of 8.5 or more; yours is 8.2",
        ),
        (rules(eligible_batches=[2028], min_cpi=8.2), student(), "eligible", None),
        (
            rules(eligible_batches=[2028], eligible_branches=["ECE", "EEE"]),
            student(),
            "ineligible",
            "For ECE and EEE; you are CSE",
        ),
        # A rule that is not met settles it, even when the profile lacks something else.
        (rules(eligible_batches=[2027], min_cpi=7), student(cpi=None), "ineligible", None),
        # The branch fits, but nothing says which year.
        (
            rules(eligible_branches=["CSE"]),
            student(),
            "unclear",
            "Doesn't say which batch can apply",
        ),
        (
            rules(eligible_batches=[2028], eligible_branches=["Non-CS branches"]),
            student(),
            "unclear",
            None,
        ),
    ],
)
def test_eligibility(opening, who, answer, reason):
    got, why = check(opening, who)
    assert got == Eligibility(answer)
    assert why
    if reason:
        assert why == reason


@pytest.mark.parametrize(
    ("allowed", "branch", "answer"),
    [
        (["Computer Science and Engineering"], "CSE", True),
        (["CS"], "Computer Science & Engineering", True),
        (["Computer Science"], "cse", True),
        (["CS/IT"], "Information Technology", True),
        (["Electronics and Communication Engineering"], "ECE", True),
        (["Electronics & Telecommunication"], "ECE", True),
        (["ECE"], "CSE", False),
        (["Electrical and Electronics Engineering"], "ECE", False),
        (["Mechanical", "Civil"], "CSE", False),
        (["All branches"], "ECE", True),
        (["Any engineering discipline"], "Chemical", True),
        (["B.Tech"], "ECE", True),
        (["Circuital branches"], "ECE", True),
        (["Circuital branches"], "Civil", False),
        (["CSE"], "CSE (Cyber Security)", True),
        (["CSE"], "AI and Data Science", None),
        (["CSE"], "IT", False),
        (["CS or related fields"], "CSE", True),
        (["CS or related fields"], "ECE", None),
        (["All branches except Civil"], "Civil", None),
        (["Something New"], "CSE", None),
        (["CSE"], "Something New", None),
        (["Something New"], "something new", True),
    ],
)
def test_branches(allowed, branch, answer):
    assert branch_allowed(allowed, branch) is answer
