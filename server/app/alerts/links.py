"""Recognises links to openings. Works on the address alone and never opens one."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from urllib.parse import SplitResult, parse_qsl, unquote, urlsplit

from app.alerts.sender import in_domain
from app.enums import OpeningType

_LONGEST_LINK = 8000
_LONGEST_RESULT = 1000
_MOST_UNWRAPS = 12

_UNSTOP_TYPES = {
    "hackathon": OpeningType.hackathon,
    "competition": OpeningType.competition,
    "quiz": OpeningType.competition,
    "internship": OpeningType.internship,
    "job": OpeningType.job,
}
# Devpost gives every hackathon its own subdomain. These ones are Devpost itself.
_DEVPOST_ITSELF = re.compile(
    r"(www|info|help|support|blog|secure|manage|api|assets|static|cdn|images?|go|t|l|e|em\d*|"
    r"links?|click|track(ing)?|url\d*|e?mail|notifications?|news|status|teams?|community)"
)
_OTHER_SITE = re.compile(
    r"/(?:[\w.~-]+/){0,3}(?P<kind>job|internship|career|opening|vacanc|opportunit|hackathon|"
    r"competition)[a-z-]*/(?:[\w.~-]+/){0,3}[\w.~-]*\d{4,}[\w.~-]*/?",
    re.I,
)


@dataclass(frozen=True, slots=True)
class OpeningLink:
    site: str
    external_id: str
    url: str  # Clean: a fixed address on the site, without tracking
    type: OpeningType | None = None  # None when only the title can tell


def recognise(link: str, sender_domain: str) -> OpeningLink | None:
    """The opening a link leads to, looking through tracking redirects that name their target."""
    for parts in _targets(link):
        found = _match(parts, sender_domain)
        if found and len(found.url) <= _LONGEST_RESULT:
            return found
    return None


def split_link(link: str) -> SplitResult | None:
    """Parse a web address, refusing forms that browsers and parsers read differently."""
    if len(link) > _LONGEST_LINK or "\\" in link or not link.isprintable() or " " in link:
        return None
    try:
        parts = urlsplit(link)
        usable = (
            parts.scheme in ("http", "https")
            and parts.hostname
            and parts.hostname.isascii()
            and "@" not in parts.netloc
            and parts.port in (None, 80, 443)
        )
    except ValueError:
        return None
    return parts if usable else None


def _targets(link: str) -> Iterator[SplitResult]:
    """The link itself, then every web address carried inside it."""
    waiting, seen = [link.strip()], 0
    while waiting and seen < _MOST_UNWRAPS:
        parts = split_link(waiting.pop(0))
        seen += 1
        if parts is None:
            continue
        yield parts
        try:
            values = [value for _, value in parse_qsl(parts.query, max_num_fields=50)]
        except ValueError:
            values = []
        # Some trackers put the target in the path instead, with its slashes encoded.
        values += parts.path.split("/")
        for value in values:
            for candidate in (value, unquote(value)):
                if candidate.lower().startswith(("https://", "http://")):
                    waiting.append(candidate)
                    break


def _match(parts: SplitResult, sender_domain: str) -> OpeningLink | None:
    host, path = parts.hostname or "", parts.path
    if in_domain(host, "linkedin.com"):
        found = re.fullmatch(r"/(?:comm/)?jobs/view/(?:[^/]*-)?(\d{6,20})/?", path)
        if found:
            url = f"https://www.linkedin.com/jobs/view/{found[1]}/"
            return OpeningLink("linkedin", found[1], url)
    elif in_domain(host, "naukri.com"):
        found = re.fullmatch(r"(/job-listings-(?:[\w.~%+-]*-)?(\d{6,20}))/?", path)
        if found:
            return OpeningLink("naukri", found[2], f"https://www.naukri.com{found[1]}")
    elif in_domain(host, "internshala.com"):
        # The number is glued to the end of the name, which can itself end in digits.
        found = re.fullmatch(r"(/(internship|job)/details?/([\w.~%+-]*?)(\d{7,10})?)/?", path)
        if found and (found[3] or found[4]):
            return OpeningLink(
                "internshala",
                found[4] or found[3],
                f"https://internshala.com{found[1]}",
                OpeningType.internship if found[2] == "internship" else OpeningType.job,
            )
    elif in_domain(host, "unstop.com"):
        found = re.fullmatch(
            r"(/(hackathon|competition|quiz|internship|job)(?:s|zes|es)?/(?:[\w.~%+-]*-)?(\d{3,12}))/?",
            path,
        )
        if found:
            url = f"https://unstop.com{found[1]}"
            return OpeningLink("unstop", found[3], url, _UNSTOP_TYPES[found[2]])
    elif in_domain(host, "devpost.com"):
        name = host.removesuffix(".devpost.com")
        if (
            re.fullmatch(r"[a-z0-9-]+", name)
            and not _DEVPOST_ITSELF.fullmatch(name)
            and path in ("", "/")
        ):
            return OpeningLink(
                "devpost", name, f"https://{name}.devpost.com/", OpeningType.hackathon
            )
    elif in_domain(host, sender_domain):
        # A sender an admin added later: accept only its own links that name a kind of opening
        # and carry a number.
        found = _OTHER_SITE.fullmatch(path)
        if found:
            kinds = {k: OpeningType[k] for k in ("internship", "hackathon", "competition")}
            return OpeningLink(
                sender_domain,
                path.strip("/"),
                f"https://{host}{path}",
                kinds.get(found["kind"].lower()),
            )
    return None
