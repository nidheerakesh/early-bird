"""Setting up forwarded job alerts."""

from fastapi import APIRouter, HTTPException

from app import schemas as s
from app.deps import DesktopCaller, UserDb

router = APIRouter(tags=["alerts"])


def _todo():
    raise HTTPException(501, "Not built yet")


@router.get("/alerts/forwarding")
def get_forwarding(caller: DesktopCaller, db: UserDb) -> s.ForwardingOut:
    """The user's own forwarding address. Made on first request."""
    _todo()


@router.post("/alerts/forwarding/reset")
def reset_forwarding(caller: DesktopCaller, db: UserDb) -> s.ForwardingOut:
    """Replace the address, so mail to the old one is ignored."""
    _todo()
