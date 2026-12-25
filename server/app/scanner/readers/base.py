"""What every reader takes and gives back."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from uuid import UUID

from app.config import Settings
from app.openings.drafts import OpeningDraft
from app.scanner.client import SourceClient


@dataclass(slots=True)
class Reading:
    """One read of one source."""

    source_id: UUID
    url: str
    config: dict[str, Any]
    client: SourceClient
    settings: Settings
    now: datetime
    today: date  # In India
    # Enabled sources of the same kind, which share one key's request limit.
    sharing: list[UUID] = field(default_factory=list)


@dataclass(slots=True)
class Found:
    drafts: list[OpeningDraft]
    # True only when the drafts are the source's whole list. Missing ones are then closed.
    complete: bool
    note: str = ""


Reader = Callable[[Reading], Found]
