"""Saved details and resumes, used by easy apply."""

from uuid import UUID

from fastapi import APIRouter, Form, HTTPException, Response, UploadFile

from app import schemas as s
from app.deps import CallerDep, DesktopCaller, UserDb

router = APIRouter(tags=["profile"])


def _todo():
    raise HTTPException(501, "Not built yet")


@router.get("/profile")
def get_profile(caller: CallerDep, db: UserDb) -> s.ProfileData:
    _todo()


@router.put("/profile")
def save_profile(body: s.ProfileData, caller: DesktopCaller, db: UserDb) -> s.ProfileData:
    _todo()


@router.get("/resumes")
def list_resumes(caller: CallerDep, db: UserDb) -> list[s.ResumeOut]:
    _todo()


@router.post("/resumes", status_code=201)
def upload_resume(
    file: UploadFile, caller: DesktopCaller, db: UserDb, label: str = Form(max_length=200)
) -> s.ResumeOut:
    _todo()


@router.patch("/resumes/{resume_id}")
def update_resume(
    resume_id: UUID, body: s.UpdateResume, caller: DesktopCaller, db: UserDb
) -> s.ResumeOut:
    _todo()


@router.delete("/resumes/{resume_id}", status_code=204)
def delete_resume(resume_id: UUID, caller: DesktopCaller, db: UserDb) -> None:
    _todo()


@router.get("/resumes/{resume_id}/file", response_class=Response)
def download_resume(resume_id: UUID, caller: CallerDep, db: UserDb):
    _todo()
