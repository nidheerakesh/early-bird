"""The private address each user forwards alerts to: mailbox+token@host."""

import re
import secrets
import string
from email.message import Message

from app.config import get_settings

_LETTERS = string.ascii_lowercase + string.digits
# About 82 bits: far too many to guess, and short enough to type if copying fails.
TOKEN_LENGTH = 16
_LONGEST_LOCAL_PART = 64

# Where a server on the way writes the address it delivered to, the most reliable first.
_RECIPIENT_HEADERS = (
    "Delivered-To",
    "X-Forwarded-To",
    "X-Original-To",
    "Envelope-To",
    "To",
    "Cc",
)


def new_token() -> str:
    return "".join(secrets.choice(_LETTERS) for _ in range(TOKEN_LENGTH))


def mailbox_parts() -> tuple[str, str] | None:
    """Local part and host of the shared mailbox, or nothing when it cannot take alerts."""
    local, _, host = get_settings().alert_mailbox.strip().lower().rpartition("@")
    fits = len(local) + 1 + TOKEN_LENGTH <= _LONGEST_LOCAL_PART
    return (local, host) if local and host and "+" not in local and fits else None


def address_for(token: str) -> str | None:
    parts = mailbox_parts()
    return f"{parts[0]}+{token}@{parts[1]}" if parts else None


def token_in(message: Message) -> str | None:
    """The token in the address an email was delivered to."""
    parts = mailbox_parts()
    if parts is None:
        return None
    local, host = map(re.escape, parts)
    pattern = re.compile(
        rf"(?<![\w.+-]){local}\+([a-z0-9]{{{TOKEN_LENGTH}}})@{host}(?![\w-]|\.\w)", re.I
    )
    for name in _RECIPIENT_HEADERS:
        for value in message.get_all(name, []):
            if found := pattern.search(str(value)):
                return found[1].lower()
    return None
