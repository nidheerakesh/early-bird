"""The only way the scan reaches the web.

One client lives for one scan. It reads each host's robots.txt once per scan, obeys it, leaves
time between requests, limits time and size, and never opens the sites that forbid it.
"""

import ipaddress
import json
import logging
import math
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from app import clock
from app.scanner.errors import NotAllowed, ReadFailed

# httpx logs full addresses, and some of ours carry keys.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)

NEVER_OPEN = ("linkedin.com", "naukri.com", "internshala.com", "devpost.com")

MAX_REDIRECTS = 5
MAX_BYTES = 8 * 1024 * 1024
# Lower for pages, because a parsed page takes many times its size in memory.
MAX_PAGE_BYTES = 3 * 1024 * 1024
MAX_ROBOTS_BYTES = 512 * 1024
MAX_SECONDS_PER_RESPONSE = 90
MAX_REQUESTS_PER_SOURCE = 80
# A site asking for more than this between requests does not want a daily reader.
MAX_CRAWL_DELAY = 120
RETRY_AFTER_SECONDS = 5
# One layer at most: a few KB compressed twice can unpack to more than the server's memory,
# before the size limit below sees any of it.
_ENCODINGS = {"identity", "gzip", "deflate"}
_REDIRECTS = {301, 302, 303, 307, 308}


def host_of(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").rstrip(".").lower()
    except ValueError:
        return ""


def is_never_open(url: str) -> bool:
    host = host_of(url)
    return any(host == name or host.endswith(f".{name}") for name in NEVER_OPEN)


def _check_address(url: str) -> str:
    """The host, if this address may be opened at all."""
    host = host_of(url)
    if is_never_open(url):
        raise ReadFailed(f"{host} is on the list of sites that are never opened")
    try:
        parts = urlsplit(url)
        usual = parts.scheme == "https" and parts.port in (None, 443) and not parts.username
    except ValueError:
        usual = False
    if not usual or "." not in host or not host.isascii():
        raise ReadFailed("The address is not a public https address")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return host
    raise ReadFailed("The address is not a public https address")


class _Robots:
    def __init__(self, agent: str, text: str) -> None:
        self._agent = agent.split("/")[0]
        self._parser = RobotFileParser()
        # The parser drops delays such as "1.5", so they are rounded up first.
        whole = re.sub(
            r"(?im)^(\s*crawl-delay\s*:\s*)(\d*\.\d+)",
            lambda m: f"{m[1]}{math.ceil(float(m[2]))}",
            text.removeprefix("\ufeff"),
        )
        self._parser.parse(whole.splitlines())

    def allows(self, url: str) -> bool:
        return self._parser.can_fetch(self._agent, url)

    @property
    def delay(self) -> float:
        delay = float(self._parser.crawl_delay(self._agent) or 0)
        rate = self._parser.request_rate(self._agent)
        if rate and rate.requests:
            delay = max(delay, rate.seconds / rate.requests)
        return delay


@dataclass(slots=True)
class _Answer:
    status: int
    headers: httpx.Headers
    body: bytes
    encoding: str


class PoliteClient:
    def __init__(
        self,
        user_agent: str,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._agent = user_agent
        self._sleep = sleep
        self._monotonic = monotonic
        self._robots: dict[str, _Robots | Exception] = {}
        self._last_request: dict[str, float] = {}
        self._http = httpx.Client(
            transport=transport,
            headers={"User-Agent": user_agent, "Accept-Encoding": "gzip"},
            timeout=httpx.Timeout(20, connect=10),
            follow_redirects=False,
            limits=httpx.Limits(max_connections=2, max_keepalive_connections=1),
        )

    def __enter__(self) -> "PoliteClient":
        return self

    def __exit__(self, *_exc) -> None:
        self._http.close()

    def for_source(self, min_seconds: float) -> "SourceClient":
        return SourceClient(self, min_seconds)

    def robots_for(self, host: str, min_seconds: float) -> _Robots:
        """This scan's robots.txt for the host. Raises when it could not be read."""
        if host not in self._robots:
            try:
                self._robots[host] = self._read_robots(host, min_seconds)
            except (ReadFailed, NotAllowed) as error:
                self._robots[host] = error
        found = self._robots[host]
        if isinstance(found, Exception):
            raise type(found)(*found.args)
        return found

    def _read_robots(self, host: str, min_seconds: float) -> _Robots:
        unknown = ReadFailed(f"robots.txt on {host} could not be read, so nothing else was read")
        url = f"https://{host}/robots.txt"
        for _ in range(MAX_REDIRECTS + 1):
            current = _check_address(url)
            try:
                answer = self.send(
                    url, gap=min_seconds, host=current, max_bytes=MAX_ROBOTS_BYTES, cut=True
                )
            except ReadFailed:
                raise unknown from None
            if answer.status in _REDIRECTS and answer.headers.get("location"):
                url = urljoin(url, answer.headers["location"])
                continue
            if answer.status == 200:
                return _Robots(self._agent, answer.body.decode("utf-8", "replace"))
            if answer.status in (404, 410):
                return _Robots(self._agent, "")
            if answer.status in (401, 403):
                raise NotAllowed(f"{host} refuses to show its robots.txt")
            raise unknown
        raise unknown

    def send(
        self,
        url: str,
        *,
        host: str,
        gap: float,
        max_bytes: int = MAX_BYTES,
        cut: bool = False,
        retry: bool = True,
        **options: Any,
    ) -> _Answer:
        """One request, tried once more on a lost connection or a server error."""
        for attempt in (1, 2):
            last = attempt == 2 or not retry
            self._wait(host, gap)
            try:
                answer = self._receive(url, max_bytes, cut, options)
            except httpx.TimeoutException:
                problem = f"{host} took too long to answer"
            except httpx.TransportError:
                problem = f"{host} could not be reached"
            except (httpx.HTTPError, httpx.InvalidURL):
                # "from None" keeps the address, and any key in it, out of tracebacks.
                raise ReadFailed(f"{host} sent an answer that could not be read") from None
            else:
                if answer.status < 500 or last:
                    return answer
                problem = ""
            finally:
                self._last_request[host] = self._monotonic()
                self._http.cookies.clear()
            if last:
                raise ReadFailed(problem) from None
            self._sleep(RETRY_AFTER_SECONDS)
        raise AssertionError  # The second attempt always returns or raises.

    def _wait(self, host: str, gap: float) -> None:
        # Counted per host, because several sources can share one, such as Greenhouse.
        last = self._last_request.get(host)
        if last is not None and (left := gap - (self._monotonic() - last)) > 0:
            self._sleep(left)

    def _receive(self, url: str, max_bytes: int, cut: bool, options: dict[str, Any]) -> _Answer:
        started = self._monotonic()
        body = bytearray()
        with self._http.stream("GET", url, **options) as response:
            if response.headers.get("content-encoding", "identity").lower() not in _ENCODINGS:
                raise ReadFailed(f"{host_of(url)} sent an answer that could not be read")
            for chunk in response.iter_bytes(64 * 1024):
                body += chunk
                if len(body) > max_bytes:
                    if cut:
                        del body[max_bytes:]
                        break
                    raise ReadFailed(f"{host_of(url)} sent more than the size limit")
                if self._monotonic() - started > MAX_SECONDS_PER_RESPONSE:
                    raise ReadFailed(f"{host_of(url)} took too long to answer")
            return _Answer(
                response.status_code,
                response.headers,
                bytes(body),
                response.charset_encoding or "utf-8",
            )


class SourceClient:
    """What a reader gets: requests for one source, checked and spaced."""

    def __init__(self, client: PoliteClient, min_seconds: float) -> None:
        self._client = client
        self._min_seconds = min_seconds
        self._requests = 0
        self.robots_checked_at: datetime | None = None
        # None means robots.txt could not be read.
        self.robots_allowed: bool | None = None

    def at_least(self, seconds: float) -> None:
        """Raise the spacing to what the service asks for, whatever the source's setting says."""
        self._min_seconds = max(self._min_seconds, seconds)

    def get_text(self, url: str, **options: Any) -> str:
        answer = self._get(url, max_bytes=MAX_PAGE_BYTES, **options)
        try:
            return answer.body.decode(answer.encoding, "replace")
        except LookupError:
            return answer.body.decode("utf-8", "replace")

    def get_json(self, url: str, **options: Any) -> Any:
        answer = self._get(url, **options)
        try:
            return json.loads(answer.body)
        except (ValueError, RecursionError):
            raise ReadFailed(f"{host_of(url)} did not send the data it should") from None

    def _get(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        auth: tuple[str, str] | None = None,
        retry: bool = True,
        max_bytes: int = MAX_BYTES,
    ) -> _Answer:
        first_host = _check_address(url)
        if params:
            url = str(httpx.URL(url).copy_merge_params(params))
        for _ in range(MAX_REDIRECTS + 1):
            host = _check_address(url)
            gap = max(self._min_seconds, self._check_robots(host, url))
            self._requests += 1
            if self._requests > MAX_REQUESTS_PER_SOURCE:
                raise ReadFailed("The source needed more requests than one scan may make")
            # Keys go only to the host they are for.
            private = {"headers": headers, "auth": auth} if host == first_host else {}
            options = {name: value for name, value in private.items() if value}
            answer = self._client.send(
                url, host=host, gap=gap, retry=retry, max_bytes=max_bytes, **options
            )
            if answer.status in _REDIRECTS and answer.headers.get("location"):
                url = urljoin(url, answer.headers["location"])
                continue
            _check_status(host, answer.status, signed=bool(headers or auth))
            return answer
        raise ReadFailed(f"{first_host} redirected too many times")

    def _check_robots(self, host: str, url: str) -> float:
        """The spacing the host asks for. Raises when the page may not be read."""
        self.robots_checked_at = clock.now()
        try:
            robots = self._client.robots_for(host, self._min_seconds)
        except NotAllowed:
            self.robots_allowed = False
            raise
        except ReadFailed:
            self.robots_allowed = None
            raise
        if not robots.allows(url):
            self.robots_allowed = False
            raise NotAllowed(f"robots.txt on {host} does not allow this page to be read")
        self.robots_allowed = True
        if robots.delay > MAX_CRAWL_DELAY:
            raise ReadFailed(f"{host} asks for {robots.delay:.0f} seconds between requests")
        return robots.delay


def _check_status(host: str, status: int, *, signed: bool) -> None:
    if status == 200:
        return
    if status in (401, 403):
        raise ReadFailed(
            f"{host} did not accept the key" if signed else f"{host} refused the request"
        )
    if status in (404, 410):
        raise ReadFailed(f"The page was not found on {host}")
    if status == 429:
        raise ReadFailed(f"{host} says its request limit is used up")
    raise ReadFailed(f"{host} answered with error {status}")
