"""Reading openings for one user."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import Opening


@dataclass(slots=True)
class DigestOpenings:
    new: list[Opening] = field(default_factory=list)  # Eligible or unclear, first seen since
    closing_soon: list[Opening] = field(default_factory=list)  # Deadline within 7 days


def openings_for_digest(session: Session, user_id: UUID, since: datetime) -> DigestOpenings:
    """Openings matched to the user's batch, branch and interests. Needs their user_session."""
    raise NotImplementedError
