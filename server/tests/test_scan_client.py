"""The polite client: robots.txt, spacing, limits, redirects and sites that are never opened."""

import httpx
import pytest

from app.scanner.client import MAX_PAGE_BYTES, PoliteClient, is_never_open
from app.scanner.errors import NotAllowed, ReadFailed

AGENT = "OpeningsTrackerBot/0.1"


class Web:
    """A made-up web. Pages are texts, responses, errors, or lists of those for each visit."""

    def __init__(self, pages):
        self.pages = pages
        self.requests: list[httpx.Request] = []
        self.sleeps: list[float] = []
        self.time = 0.0

    def __call__(self, request):
        self.requests.append(request)
        address = f"{request.url.host}{request.url.path}"
        page = self.pages.get(address, 404)
        if isinstance(page, list):
            page = page.pop(0) if len(page) > 1 else page[0]
        if isinstance(page, Exception):
            raise page
        if isinstance(page, int):
            return httpx.Response(page)
        return page if isinstance(page, httpx.Response) else httpx.Response(200, text=page)

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.time += seconds

    def client(self):
        return PoliteClient(
            AGENT,
            transport=httpx.MockTransport(self),
            sleep=self.sleep,
            monotonic=lambda: self.time,
        )

    def source(self, seconds=1):
        return self.client().for_source(seconds)

    @property
    def opened(self):
        return [f"{r.url.host}{r.url.path}" for r in self.requests]


def moved(to, status=302):
    return httpx.Response(status, headers={"location": to})


def test_reads_robots_first_and_names_itself():
    web = Web(
        {"site.example/robots.txt": "User-agent: *\nDisallow: /private", "site.example/a": "x"}
    )
    source = web.source()
    assert source.get_text("https://site.example/a") == "x"
    assert web.opened == ["site.example/robots.txt", "site.example/a"]
    assert {r.headers["user-agent"] for r in web.requests} == {AGENT}
    assert source.robots_allowed is True
    assert source.robots_checked_at


@pytest.mark.parametrize(
    "robots",
    [
        "User-agent: *\nDisallow: /a",
        "User-agent: OpeningsTrackerBot\nDisallow: /\n\nUser-agent: *\nAllow: /",
        "\ufeffUser-agent: *\nDisallow: /",
        "User-agent: *\r\nDisallow: /*.html$\r\nDisallow: /a*page",  # Needs wildcard support
        403,
        401,
    ],
)
def test_a_page_robots_disallows_is_not_opened(robots):
    web = Web({"site.example/robots.txt": robots, "site.example/a/page": "x"})
    source = web.source()
    with pytest.raises(NotAllowed):
        source.get_text("https://site.example/a/page")
    assert web.opened == ["site.example/robots.txt"]
    assert source.robots_allowed is False


@pytest.mark.parametrize(
    "robots",
    [404, 410, "", "User-agent: OtherBot\nDisallow: /", "User-agent: *\nDisallow: /\nAllow: /a"],
)
def test_a_page_robots_allows_is_opened(robots):
    web = Web({"site.example/robots.txt": robots, "site.example/a": "x"})
    assert web.source().get_text("https://site.example/a") == "x"


@pytest.mark.parametrize("robots", [500, 503, 429, httpx.ConnectError("no"), httpx.ReadTimeout("")])
def test_unknown_robots_fails_without_opening_the_page(robots):
    web = Web({"site.example/robots.txt": robots, "site.example/a": "x"})
    source = web.source()
    with pytest.raises(ReadFailed, match="robots.txt on site.example could not be read"):
        source.get_text("https://site.example/a")
    assert set(web.opened) == {"site.example/robots.txt"}
    assert source.robots_allowed is None


def test_robots_is_read_once_per_scan_and_again_in_the_next():
    web = Web(
        {"site.example/robots.txt": ["", "User-agent: *\nDisallow: /"], "site.example/a": "x"}
    )
    first = web.client()
    first.for_source(0).get_text("https://site.example/a")
    first.for_source(0).get_text("https://site.example/a")
    assert web.opened.count("site.example/robots.txt") == 1
    with pytest.raises(NotAllowed):
        web.client().for_source(0).get_text("https://site.example/a")


def test_requests_are_spaced_by_the_longer_of_setting_and_crawl_delay():
    robots = "User-agent: *\nCrawl-delay: 2.5"
    web = Web({"slow.example/robots.txt": robots, "slow.example/a": "x", "b.example/a": "x"})
    source = web.source(seconds=1)
    source.get_text("https://slow.example/a")
    source.get_text("https://slow.example/a")
    assert web.sleeps == [3, 3]
    web.sleeps.clear()
    source.get_text("https://b.example/a")
    assert web.sleeps == [1]


def test_sources_on_one_host_share_the_spacing():
    web = Web({"site.example/a": "x"})
    client = web.client()
    client.for_source(4).get_text("https://site.example/a")
    web.sleeps.clear()
    client.for_source(4).get_text("https://site.example/a")
    assert web.sleeps == [4]


def test_a_very_long_crawl_delay_fails_instead_of_blocking_the_scan():
    web = Web({"site.example/robots.txt": "User-agent: *\nCrawl-delay: 3600"})
    with pytest.raises(ReadFailed, match="3600 seconds"):
        web.source().get_text("https://site.example/a")


@pytest.mark.parametrize("problem", [httpx.ConnectError("no"), httpx.ReadTimeout("no"), 502])
def test_tries_once_more_and_no_further(problem):
    web = Web({"site.example/a": [problem, "x"]})
    assert web.source().get_text("https://site.example/a") == "x"
    web = Web({"site.example/a": problem})
    with pytest.raises(ReadFailed):
        web.source().get_text("https://site.example/a")
    assert web.opened.count("site.example/a") == 2


@pytest.mark.parametrize("status", [400, 401, 403, 404, 429])
def test_does_not_retry_when_the_site_said_no(status):
    web = Web({"site.example/a": status})
    with pytest.raises(ReadFailed):
        web.source().get_text("https://site.example/a")
    assert web.opened.count("site.example/a") == 1


def test_too_large_a_page_is_dropped():
    web = Web({"site.example/a": "x" * (MAX_PAGE_BYTES + 1)})
    with pytest.raises(ReadFailed, match="size limit"):
        web.source().get_text("https://site.example/a")


@pytest.mark.parametrize(
    "url",
    [
        "https://linkedin.com/jobs",
        "https://in.LinkedIn.com./jobs",
        "https://www.naukri.com/",
        "https://internshala.com/x",
        "https://hack.devpost.com/",
    ],
)
def test_never_opens_the_sites_that_forbid_it(url):
    web = Web({})
    assert is_never_open(url)
    with pytest.raises(ReadFailed, match="never opened"):
        web.source().get_text(url)
    assert web.requests == []


def test_a_similar_name_is_not_the_forbidden_site():
    assert not is_never_open("https://notlinkedin.com/")
    assert not is_never_open("https://linkedin.com.example/")


@pytest.mark.parametrize(
    "url",
    [
        "http://site.example/a",
        "https://127.0.0.1/a",
        "https://[::1]/a",
        "https://localhost/a",
        "https://me:" + "x@site.example/a",
        "https://site.example:8443/a",
        "file:///etc/passwd",
    ],
)
def test_opens_only_public_https_addresses(url):
    web = Web({})
    with pytest.raises(ReadFailed):
        web.source().get_text(url)
    with pytest.raises(ReadFailed):
        Web({"site.example/go": moved(url)}).source().get_text("https://site.example/go")
    assert web.requests == []


def test_follows_a_redirect_after_checking_the_new_host():
    web = Web({"a.example/x": moved("https://b.example/y"), "b.example/y": "found"})
    assert web.source().get_text("https://a.example/x") == "found"
    assert web.opened == [
        "a.example/robots.txt",
        "a.example/x",
        "b.example/robots.txt",
        "b.example/y",
    ]


def test_a_redirect_cannot_lead_past_robots_or_to_a_forbidden_site():
    web = Web(
        {
            "a.example/x": moved("https://b.example/y"),
            "b.example/robots.txt": "User-agent: *\nDisallow: /y",
            "a.example/z": moved("https://www.linkedin.com/jobs/view/1"),
        }
    )
    source = web.source()
    with pytest.raises(NotAllowed):
        source.get_text("https://a.example/x")
    with pytest.raises(ReadFailed, match="never opened"):
        source.get_text("https://a.example/z")
    assert not any("linkedin" in address or address == "b.example/y" for address in web.opened)


def test_robots_itself_may_not_redirect_to_a_forbidden_site():
    web = Web({"a.example/robots.txt": moved("https://linkedin.com/robots.txt")})
    with pytest.raises(ReadFailed):
        web.source().get_text("https://a.example/x")
    assert web.opened == ["a.example/robots.txt"]


def test_endless_redirects_stop():
    web = Web({"a.example/x": moved("/x")})
    with pytest.raises(ReadFailed, match="too many times"):
        web.source().get_text("https://a.example/x")
    assert web.opened.count("a.example/x") == 6


def test_keys_stay_with_their_host_and_out_of_messages():
    web = Web({"a.example/x": moved("https://b.example/y"), "b.example/y": 403})
    with pytest.raises(ReadFailed) as error:
        web.source().get_text(
            "https://a.example/x",
            params={"app_key": "hidden-1"},
            headers={"x-api-key": "hidden-2"},
            auth=("me", "hidden-3"),
        )
    assert "hidden" not in str(error.value)
    there = [r for r in web.requests if r.url.host == "b.example"]
    assert there
    assert all("x-api-key" not in r.headers and "authorization" not in r.headers for r in there)


def test_cookies_are_not_kept():
    page = httpx.Response(200, text="x", headers={"set-cookie": "id=1"})
    web = Web({"a.example/x": page})
    source = web.source()
    source.get_text("https://a.example/x")
    web.pages["a.example/x"] = "x"
    source.get_text("https://a.example/x")
    assert not any("cookie" in r.headers for r in web.requests)


def test_broken_json_is_a_plain_failure():
    web = Web({"a.example/x": "<html>"})
    with pytest.raises(ReadFailed, match="did not send the data"):
        web.source().get_json("https://a.example/x")
