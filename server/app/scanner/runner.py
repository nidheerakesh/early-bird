"""Reads every enabled source, one at a time, and saves what it finds."""

from uuid import UUID

from app.enums import ScanTrigger


def run_scan(trigger: ScanTrigger) -> UUID:
    """Run one scan to the end and return its ScanRun id.

    One source failing never stops the others, and a failed source keeps its old openings.
    """
    raise NotImplementedError


def seed_sources() -> int:
    """Add the starting sources that are missing. Returns how many were added."""
    raise NotImplementedError
