"""Who really sent an email, going only by what the receiving server vouches for."""

import re
from email.message import Message
from email.utils import getaddresses

# Gmail writes this name in the Authentication-Results header it adds on arrival.
RECEIVING_SERVER = "mx.google.com"

_DOMAIN = re.compile(r"(?=.{1,253}$)[a-z0-9-]+(\.[a-z0-9-]+)+")


def in_domain(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def from_address(message: Message) -> tuple[str, str] | None:
    """Local part and domain of the one From address. Anything unusual counts as unknown."""
    headers = message.get_all("From", [])
    if len(headers) != 1:
        return None
    addresses = getaddresses([str(headers[0])])
    if len(addresses) != 1:
        return None
    local, _, domain = addresses[0][1].lower().rpartition("@")
    return (local, domain) if local and _DOMAIN.fullmatch(domain) else None


def signed_by(message: Message, domain: str) -> bool:
    """Whether a DKIM signature of ``domain`` or a subdomain passed when the email arrived.

    Forwarding keeps the site's own signature valid, so this holds for forwarded alerts and
    fails for a made-up From line. Headers travel with an email and each server adds its own on
    top, so only the topmost result counts: any below it could have been written by the sender.
    """
    results = message.get_all("Authentication-Results", [])
    if not results:
        return False
    server, *methods = _split_results(str(results[0]))
    if server.split()[:1] != [RECEIVING_SERVER]:
        return False
    return any(in_domain(signer, domain) for signer in map(_passing_signer, methods) if signer)


def _passing_signer(result: str) -> str | None:
    words = result.lower().split()
    if not words or not re.fullmatch(r"dkim(/1)?=pass", words[0]):
        return None
    properties = dict(word.split("=", 1) for word in words[1:] if "=" in word)
    signer = properties.get("header.d") or properties.get("header.i", "").rpartition("@")[2]
    return signer if _DOMAIN.fullmatch(signer) else None


def _split_results(value: str) -> list[str]:
    """Split on semicolons, leaving out comments and quoted text.

    Both can repeat text the sender chose, such as a return address of
    ``"; dkim=pass header.d=site.example"@evil.example``, which must not be read as a result.
    """
    parts, current = [], []
    depth, quoted, escaped = 0, False, False
    for char in value:
        if escaped:
            escaped = False
        elif char == "\\" and (quoted or depth):
            escaped = True
        elif quoted:
            quoted = char != '"'
        elif char == '"' and not depth:
            quoted = True
            current.append("?")
        elif char == "(":
            depth += 1
        elif char == ")" and depth:
            depth -= 1
        elif depth:
            continue
        elif char == ";":
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    if quoted or depth:
        return [""]  # Cut off or malformed, so nothing in it can be relied on
    return [*parts, "".join(current)]
