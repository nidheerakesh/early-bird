"""Comparing web links, so one opening is recognised however its address is written."""

import re
from urllib.parse import parse_qsl, urlencode, urlsplit

# Only parameters that never choose a page. Names such as "ref" or "source" are kept, because on
# some sites they do.
_TRACKING = re.compile(r"utm_\w+|gh_src|gclid|dclid|fbclid|msclkid|igshid|mc_[ce]id|lever-\w+")

_GREENHOUSE_PATH = re.compile(r"/jobs/(\d+)(?:/|$)")
_LEVER_PATH = re.compile(r"/[^/]+/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})(?:/|$)", re.I)
_GOOGLE_FORM = re.compile(r"/forms/(?:u/\d+/)?d/(?:e/)?([\w-]+)")


def _on(host: str, domain: str) -> bool:
    return host == domain or host.endswith(f".{domain}")


def link_key(url: str) -> str:
    """The same text for every address of one page. Empty when there is no link.

    Greenhouse, Lever and Google Forms addresses are reduced to the id of the job or form. It is
    the same on the job's page, its /apply form, the page after sending, and a company's own site
    that shows a Greenhouse form (``gh_jid``).
    """
    url = url.strip()
    if not url:
        return ""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").removeprefix("www.")
        port = parts.port
    except ValueError:
        return url.lower()
    if not host:
        return ""
    query = parse_qsl(parts.query, keep_blank_values=True)
    values = dict(query)

    job = None
    if _on(host, "greenhouse.io"):
        found = _GREENHOUSE_PATH.search(parts.path)
        # The embedded form: /embed/job_app?for=<board>&token=<job id>
        job = found[1] if found else values.get("token")
    job = job or values.get("gh_jid")
    if job and re.fullmatch(r"[0-9]+", job):
        return f"greenhouse:{job}"
    if _on(host, "lever.co") and (found := _LEVER_PATH.match(parts.path)):
        return f"lever:{found[1].lower()}"
    if host == "docs.google.com" and (found := _GOOGLE_FORM.match(parts.path)):
        return f"google-form:{found[1]}"

    key = host
    if port and port not in (80, 443):
        key += f":{port}"
    key += parts.path.rstrip("/")
    kept = sorted((k, v) for k, v in query if not _TRACKING.fullmatch(k.lower()))
    if kept:
        key += f"?{urlencode(kept)}"
    # A fragment is a place on the page, except on sites that keep the page's address in it.
    if parts.fragment.startswith(("/", "!/")):
        key += f"#{parts.fragment.rstrip('/')}"
    return key


def link_hint(url: str) -> str:
    """Text found inside every address with the same key, to narrow a database search."""
    key = link_key(url)
    if key.startswith(("greenhouse:", "lever:", "google-form:")):
        return key.split(":", 1)[1]
    # The path only: a host may be written with or without its port.
    host, slash, path = re.split(r"[?#]", key, maxsplit=1)[0].partition("/")
    return slash + path or host
