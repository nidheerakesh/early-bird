"""Password checks that cannot use up the server's memory."""

import threading

from app import security

# Each hash takes 19 MiB. Without a gate, 40 requests at once would need most of a 1 GB server.
_gate = threading.BoundedSemaphore(2)

# Stored instead of a hash when nobody has proved they chose the password. It matches nothing.
UNSET = "!"


def hash_password(password: str) -> str:
    with _gate:
        return security.hash_password(password)


def matches(password: str, password_hash: str | None) -> bool:
    """Takes the same time whether or not there is anything to compare with."""
    with _gate:
        return security.verify_password(password, None if password_hash == UNSET else password_hash)
