"""The signed-in user's applications."""

from uuid import UUID

from fastapi import APIRouter, Response, UploadFile
from pydantic import EmailStr

from app import schemas as s
from app.deps import CallerDep, UserDb
from app.tracking import csv_import, service
from app.tracking import email_draft as drafts

router = APIRouter(tags=["applications"])


@router.get("/applications")
def list_applications(caller: CallerDep, db: UserDb) -> list[s.ApplicationOut]:
    """All of them, most recently updated first."""
    return service.list_all(db, caller.user_id)


@router.post("/applications", status_code=201)
def add_application(body: s.AddApplication, caller: CallerDep, db: UserDb) -> s.ApplicationDetail:
    application_id = service.add(db, caller.user_id, body)
    db.commit()
    return service.detail(db, application_id)


@router.post("/applications/from-opening")
def track_opening(body: s.TrackOpening, caller: CallerDep, db: UserDb) -> s.ApplicationDetail:
    """Save an opening or mark it as applied. Repeating it updates the same application."""
    application_id = service.track(db, caller.user_id, body)
    db.commit()
    return service.detail(db, application_id)


@router.post("/applications/record-submission")
def record_submission(
    body: s.RecordSubmission, caller: CallerDep, db: UserDb
) -> s.ApplicationDetail:
    application_id = service.record_submission(db, caller.user_id, body)
    db.commit()
    return service.detail(db, application_id)


@router.get("/applications/import-template", response_class=Response)
def import_template(caller: CallerDep):
    return _download(csv_import.template(), "text/csv; charset=utf-8", "applications-template.csv")


@router.post("/applications/import")
def import_applications(file: UploadFile, caller: CallerDep, db: UserDb) -> s.ImportResult:
    # One byte over the limit is enough to know the file is too large.
    result = csv_import.import_file(db, caller.user_id, file.file.read(csv_import.MAX_BYTES + 1))
    db.commit()
    return result


@router.get("/applications/{application_id}")
def get_application(application_id: UUID, caller: CallerDep, db: UserDb) -> s.ApplicationDetail:
    return service.detail(db, application_id)


@router.patch("/applications/{application_id}")
def update_application(
    application_id: UUID, body: s.UpdateApplication, caller: CallerDep, db: UserDb
) -> s.ApplicationDetail:
    service.update(db, application_id, body)
    db.commit()
    return service.detail(db, application_id)


@router.delete("/applications/{application_id}", status_code=204)
def delete_application(application_id: UUID, caller: CallerDep, db: UserDb) -> None:
    service.delete(db, application_id)
    db.commit()


@router.get("/applications/{application_id}/email-draft", response_class=Response)
def email_draft(application_id: UUID, to: EmailStr, caller: CallerDep, db: UserDb):
    """An .eml file with the chosen resume attached, for the user to open, check and send."""
    content = drafts.build(db, caller.user_id, application_id, to)
    return _download(content, "message/rfc822", "email-draft.eml")


def _download(content: bytes, media_type: str, filename: str) -> Response:
    return Response(
        content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
