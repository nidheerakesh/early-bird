"""Scan history and a manual scan, for admins."""

from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import selectinload

from app import clock
from app import schemas as s
from app.deps import AdminCaller, AdminDb
from app.models import JobState, ScanResult, ScanRun
from app.scanner.runner import is_scanning

router = APIRouter(tags=["scan"])


@router.get("/admin/scan-runs")
def list_scan_runs(
    admin: AdminCaller, db: AdminDb, limit: Annotated[int, Query(ge=1, le=60)] = 14
) -> list[s.ScanRunOut]:
    """Newest first."""
    runs = db.scalars(
        select(ScanRun)
        .options(selectinload(ScanRun.results).joinedload(ScanResult.source))
        .order_by(ScanRun.started_at.desc())
        .limit(limit)
    )
    return [_run_out(run) for run in runs]


def _run_out(run: ScanRun) -> s.ScanRunOut:
    results = sorted(run.results, key=lambda result: result.source.name.lower())
    return s.ScanRunOut(
        id=run.id,
        trigger=run.trigger,
        run_date=run.run_date,
        started_at=run.started_at,
        finished_at=run.finished_at,
        results=[
            s.ScanResultOut(
                source_name=result.source.name,
                outcome=result.outcome,
                message=result.message,
                added=result.added,
                updated=result.updated,
                closed=result.closed,
                unchanged=result.unchanged,
            )
            for result in results
        ],
    )


@router.post("/admin/scan-runs", status_code=202)
def request_scan(admin: AdminCaller, db: AdminDb) -> s.Message:
    """Ask the worker for a scan. It starts within a minute."""
    # Imported here because the worker imports the scanner.
    from app.worker import SCAN_REQUEST

    if is_scanning(db):
        return s.Message(message="A scan is running now. Its results appear here when it ends.")
    asked = db.execute(
        insert(JobState)
        .values(key=SCAN_REQUEST, value={"requested_at": clock.now().isoformat()})
        .on_conflict_do_nothing()
        .returning(JobState.key)
    ).first()
    db.commit()
    if asked is None:
        return s.Message(message="A scan was already asked for. It starts within a minute.")
    return s.Message(message="The scan starts within a minute.")
