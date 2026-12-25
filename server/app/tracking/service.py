"""Rules for application statuses and their history."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session


def mark_no_response(session: Session, user_id: UUID, at: datetime) -> int:
    """Move applications silent for 30 days to "No response". Needs the user's user_session.

    Hackathons and competitions are left alone. Returns how many changed. The caller commits.
    """
    raise NotImplementedError
