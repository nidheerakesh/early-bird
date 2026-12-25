import pytest

from app.tracking.links import link_hint, link_key

LEVER = "0a1b2c3d-1111-2222-3333-444455556666"

SAME = [
    [
        "https://boards.greenhouse.io/acme/jobs/4012345",
        "https://job-boards.greenhouse.io/acme/jobs/4012345?gh_src=abc",
        "https://job-boards.eu.greenhouse.io/acme/jobs/4012345/",
        "https://boards.greenhouse.io/acme/jobs/4012345/apply#app",
        "https://boards.greenhouse.io/acme/jobs/4012345/confirmation",
        "https://boards.greenhouse.io/embed/job_app?for=acme&token=4012345",
        "https://acme.example/careers/job?gh_jid=4012345",
        "https://boards.greenhouse.io/acme/jobs/4012345?gh_jid=4012345",
    ],
    [
        f"https://jobs.lever.co/acme/{LEVER}",
        f"https://jobs.lever.co/acme/{LEVER}/apply?lever-source=list",
        f"https://jobs.eu.lever.co/acme/{LEVER.upper()}/thanks",
    ],
    [
        "https://docs.google.com/forms/d/e/1FAIp-Q_x/viewform?usp=sf_link",
        "https://docs.google.com/forms/d/e/1FAIp-Q_x/formResponse",
        "https://docs.google.com/forms/u/0/d/e/1FAIp-Q_x/viewform",
    ],
    [
        "https://acme.example/jobs/1?b=2&a=1",
        "http://WWW.Acme.example:443/jobs/1/?a=1&utm_campaign=x&b=2&fbclid=q#top",
    ],
]


@pytest.mark.parametrize("group", SAME)
def test_addresses_of_one_page(group):
    assert len({link_key(url) for url in group}) == 1
    for url in group[1:]:
        assert link_hint(group[0]).lower() in url.lower()


@pytest.mark.parametrize(
    ("one", "two"),
    [
        ("https://boards.greenhouse.io/acme/jobs/1", "https://boards.greenhouse.io/acme/jobs/11"),
        ("https://boards.greenhouse.io/acme", "https://boards.greenhouse.io/other"),
        ("https://acme.example/jobs?id=1", "https://acme.example/jobs?id=2"),
        ("https://acme.example/jobs?ref=1", "https://acme.example/jobs?ref=2"),
        ("https://acme.example/jobs/apply", "https://acme.example/jobs"),
        ("https://acme.example/#/jobs/1", "https://acme.example/#/jobs/2"),
        ("https://acme.example:8443/a", "https://acme.example/a"),
        ("https://greenhouse.io.bad.example/acme/jobs/1", "https://greenhouse.io/acme/jobs/1"),
    ],
)
def test_different_pages(one, two):
    assert link_key(one) != link_key(two)


@pytest.mark.parametrize("url", ["", "https://", "https://[bad/x", "https://a.example:99999/x"])
def test_odd_links_do_not_fail(url):
    assert isinstance(link_key(url), str)
    assert isinstance(link_hint(url), str)
