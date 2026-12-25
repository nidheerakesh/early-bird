"""Scan history and a manual scan, for admins."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app import schemas as s
from app.deps import AdminCaller, AdminDb

router = APIRouter(tags=["scan"])


def _todo():
    raise HTTPException(501, "Not built yet")


@router.get("/admin/scan-runs")
def list_scan_runs(
    admin: AdminCaller, db: AdminDb, limit: Annotated[int, Query(ge=1, le=60)] = 14
) -> list[s.ScanRunOut]:
    """Newest first."""
    _todo()


@router.post("/admin/scan-runs", status_code=202)
def request_scan(admin: AdminCaller, db: AdminDb) -> s.Message:
    """Ask the worker for a scan. It starts within a minute."""
    _todo()
