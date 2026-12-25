"""Setting up forwarded job alerts."""

from uuid import UUID

from fastapi import APIRouter, HTTPException
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import ratelimit
from app import schemas as s
from app.alerts.address import address_for, mailbox_parts, new_token
from app.alerts.service import senders
from app.deps import DesktopCaller, UserDb
from app.models import AlertForwarding

router = APIRouter(tags=["alerts"])


@router.get("/alerts/forwarding")
def get_forwarding(caller: DesktopCaller, db: UserDb) -> s.ForwardingOut:
    """The user's own forwarding address. Made on first request."""
    if mailbox_parts() is None:
        return _describe(db, None)
    # Two requests at once must end up with the same address, so the first one wins.
    db.execute(
        insert(AlertForwarding)
        .values(user_id=caller.user_id, token=new_token())
        .on_conflict_do_nothing(index_elements=[AlertForwarding.user_id])
    )
    db.commit()
    return _describe(db, caller.user_id)


@router.post("/alerts/forwarding/reset")
def reset_forwarding(caller: DesktopCaller, db: UserDb) -> s.ForwardingOut:
    """Replace the address, so mail to the old one is ignored."""
    if mailbox_parts() is None:
        raise HTTPException(409, "This server has no mailbox for job alerts yet.")
    ratelimit.check(f"alert-reset:{caller.user_id}", 10, 3600)
    fresh = {
        "token": new_token(),
        "confirmation_code": None,
        "confirmation_url": None,
        "last_received_at": None,
    }
    db.execute(
        insert(AlertForwarding)
        .values(user_id=caller.user_id, **fresh)
        .on_conflict_do_update(index_elements=[AlertForwarding.user_id], set_=fresh)
    )
    db.commit()
    return _describe(db, caller.user_id)


def _describe(db: Session, user_id: UUID | None) -> s.ForwardingOut:
    row = db.get(AlertForwarding, user_id) if user_id else None
    return s.ForwardingOut(
        available=row is not None,
        address=address_for(row.token) if row else None,
        confirmation_code=row.confirmation_code if row else None,
        confirmation_url=row.confirmation_url if row else None,
        last_received_at=row.last_received_at if row else None,
        senders=[
            s.AlertSender(name=source.name, domains=domains)
            for source, domains in senders(db)
            if domains
        ],
    )
