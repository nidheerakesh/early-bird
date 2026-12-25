"""Saved details and resumes, used by easy apply."""

from uuid import UUID

from fastapi import APIRouter, Form, HTTPException, Response, UploadFile

from app import schemas as s
from app.accounts import limits, profile, resumes
from app.config import get_settings
from app.deps import CallerDep, DesktopCaller, UserDb

# Room for the form around the file, and for the longest profile the schema allows.
_AROUND_THE_FILE = 1024 * 1024

router = APIRouter(
    tags=["profile"],
    route_class=limits.body_limit(
        lambda: get_settings().resume_max_bytes + _AROUND_THE_FILE,
        "This is too large to save. For a resume, choose a smaller file.",
    ),
)


@router.get("/profile")
def get_profile(caller: CallerDep, db: UserDb) -> s.ProfileData:
    return profile.load(db, caller.user_id)


@router.put("/profile")
def save_profile(body: s.ProfileData, caller: DesktopCaller, db: UserDb) -> s.ProfileData:
    return profile.save(db, caller.user_id, body)


@router.get("/resumes")
def list_resumes(caller: CallerDep, db: UserDb) -> list[s.ResumeOut]:
    return resumes.list_all(db)


@router.post("/resumes", status_code=201)
def upload_resume(
    file: UploadFile, caller: DesktopCaller, db: UserDb, label: str = Form(max_length=200)
) -> s.ResumeOut:
    limits.own_account("upload", caller.user_id, 40)
    profile.refuse_null_characters(label)
    return resumes.add(db, caller.user_id, file.file, file.filename or "", label)


@router.patch("/resumes/{resume_id}")
def update_resume(
    resume_id: UUID, body: s.UpdateResume, caller: DesktopCaller, db: UserDb
) -> s.ResumeOut:
    profile.refuse_null_characters(body.label)
    return resumes.change(db, caller.user_id, resume_id, body.label, body.is_default)


@router.delete("/resumes/{resume_id}", status_code=204)
def delete_resume(resume_id: UUID, caller: DesktopCaller, db: UserDb) -> None:
    resumes.remove(db, caller.user_id, resume_id)


@router.get("/resumes/{resume_id}/file", response_class=Response)
def download_resume(resume_id: UUID, caller: CallerDep, db: UserDb):
    resume = resumes.get(db, resume_id)
    try:
        data = resumes.read_file(resume)
    except resumes.MissingFile:
        raise HTTPException(
            404, "This file can't be read on the server any more. Upload it again."
        ) from None
    return Response(
        data,
        media_type=resume.content_type,
        headers={
            "Content-Disposition": resumes.disposition(resume.filename),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )
