"""The morning email."""

from datetime import date


def send_daily_digests(day: date) -> int:
    """Send each opted-in user at most one digest for ``day``. Returns how many were sent."""
    raise NotImplementedError


def alert_admin(subject: str, text: str) -> None:
    """Tell the admin address about a failed or missed scan. Does nothing if none is set."""
    raise NotImplementedError
