"""Gmail's email asking the new forwarding address to agree."""

import re
from email.message import Message

from app.alerts.links import split_link
from app.alerts.parser import plain_text
from app.alerts.sender import from_address, in_domain, signed_by

_SENDER = ("forwarding-noreply", "google.com")


def is_confirmation(message: Message) -> bool:
    return from_address(message) == _SENDER and signed_by(message, "google.com")


def read_confirmation(message: Message) -> tuple[str | None, str | None]:
    """The numeric code and the link that agrees, each only if it is there."""
    text = plain_text(message)
    # The subject starts with (#code) in every language. The body names it in the user's own.
    code = re.search(r"\(#(\d{6,12})\)", str(message.get("Subject", ""))) or re.search(
        r"code\s*:?\s*(\d{6,12})\b", text, re.I
    )
    links = (_confirming(link) for link in re.findall(r"https://[^\s<>\"']+", text))
    return code[1] if code else None, next(filter(None, links), None)


def _confirming(link: str) -> str | None:
    """The link if it is Google's own. The email also has one that cancels, at /mail/uf-."""
    link = link.rstrip(".,;)")
    parts = split_link(link)
    if parts is None or parts.scheme != "https" or len(link) > 2000:
        return None
    ours = in_domain(parts.hostname or "", "google.com") and parts.path.startswith("/mail/vf-")
    return link if ours else None
