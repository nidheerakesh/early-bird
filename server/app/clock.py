"""Time helpers. Dates shown to people are always in India."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def now() -> datetime:
    return datetime.now(UTC)


def today_ist() -> date:
    return now().astimezone(IST).date()
