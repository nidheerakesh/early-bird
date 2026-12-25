"""The signed-in user's applications."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, UploadFile
from pydantic import EmailStr

from app import schemas as s
from app.deps import CallerDep, UserDb

router = APIRouter(tags=["applications"])


def _todo():
    raise HTTPException(501, "Not built yet")


@router.get("/applications")
def list_applications(caller: CallerDep, db: UserDb) -> list[s.ApplicationOut]:
    """All of them, most recently updated first."""
    _todo()


@router.post("/applications", status_code=201)
def add_application(body: s.AddApplication, caller: CallerDep, db: UserDb) -> s.ApplicationDetail:
    _todo()


@router.post("/applications/from-opening")
def track_opening(body: s.TrackOpening, caller: CallerDep, db: UserDb) -> s.ApplicationDetail:
    """Save an opening or mark it as applied. Repeating it updates the same application."""
    _todo()


@router.post("/applications/record-submission")
def record_submission(
    body: s.RecordSubmission, caller: CallerDep, db: UserDb
) -> s.ApplicationDetail:
    _todo()


@router.get("/applications/import-template", response_class=Response)
def import_template(caller: CallerDep):
    _todo()


@router.post("/applications/import")
def import_applications(file: UploadFile, caller: CallerDep, db: UserDb) -> s.ImportResult:
    _todo()


@router.get("/applications/{application_id}")
def get_application(application_id: UUID, caller: CallerDep, db: UserDb) -> s.ApplicationDetail:
    _todo()


@router.patch("/applications/{application_id}")
def update_application(
    application_id: UUID, body: s.UpdateApplication, caller: CallerDep, db: UserDb
) -> s.ApplicationDetail:
    _todo()


@router.delete("/applications/{application_id}", status_code=204)
def delete_application(application_id: UUID, caller: CallerDep, db: UserDb) -> None:
    _todo()


@router.get("/applications/{application_id}/email-draft", response_class=Response)
def email_draft(application_id: UUID, to: EmailStr, caller: CallerDep, db: UserDb):
    """An .eml file with the chosen resume attached, for the user to open, check and send."""
    _todo()
