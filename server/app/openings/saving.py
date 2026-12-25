"""Saves openings: matches duplicates, updates changed rows and closes ones that are gone."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import Source
from app.openings.drafts import OpeningDraft, SaveResult


def save_openings(
    session: Session,
    source: Source,
    drafts: list[OpeningDraft],
    *,
    seen_at: datetime,
    complete: bool,
    owner_user_id: UUID | None = None,
) -> SaveResult:
    """Save everything one read of ``source`` found. The caller commits.

    ``complete`` means the drafts are the source's whole list, so openings it no longer has are
    closed once no other source lists them. Pass False for searches and alert emails.

    With ``owner_user_id`` the rows are private to that user, and ``session`` must be their
    ``user_session``. Otherwise ``session`` must be a ``system_session``.
    """
    raise NotImplementedError
