"""The openings list, plus sources and corrections for admins."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query

from app import enums
from app import schemas as s
from app.deps import AdminCaller, AdminDb, CallerDep, UserDb

router = APIRouter(tags=["openings"])


def _todo():
    raise HTTPException(501, "Not built yet")


@router.get("/openings")
def list_openings(
    caller: CallerDep,
    db: UserDb,
    type: Annotated[list[enums.OpeningType] | None, Query()] = None,
    status: Annotated[list[enums.OpeningStatus] | None, Query()] = None,
    role_category: Annotated[list[enums.RoleCategory] | None, Query()] = None,
    work_mode: Annotated[list[enums.WorkMode] | None, Query()] = None,
    location: Annotated[str | None, Query(max_length=100)] = None,
    q: Annotated[str | None, Query(max_length=100, description="Organisation or role")] = None,
    deadline_before: date | None = None,
    show_all: Annotated[bool, Query(description="Include ones the user cannot apply to")] = False,
    sort: Literal["deadline", "newest"] = "deadline",
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> s.OpeningPage:
    """Without ``status``, closed openings are left out."""
    _todo()


@router.get("/openings/{opening_id}")
def get_opening(opening_id: UUID, caller: CallerDep, db: UserDb) -> s.OpeningOut:
    _todo()


@router.post("/source-suggestions", status_code=201)
def suggest_source(body: s.SuggestSource, caller: CallerDep, db: UserDb) -> s.SuggestionOut:
    _todo()


@router.patch("/admin/openings/{opening_id}")
def correct_opening(
    opening_id: UUID, body: s.CorrectOpening, admin: AdminCaller, db: AdminDb
) -> s.OpeningOut:
    _todo()


@router.get("/admin/sources")
def list_sources(admin: AdminCaller, db: AdminDb) -> list[s.SourceOut]:
    _todo()


@router.post("/admin/sources", status_code=201)
def add_source(body: s.AddSource, admin: AdminCaller, db: AdminDb) -> s.SourceOut:
    _todo()


@router.patch("/admin/sources/{source_id}")
def update_source(
    source_id: UUID, body: s.UpdateSource, admin: AdminCaller, db: AdminDb
) -> s.SourceOut:
    _todo()


@router.get("/admin/source-suggestions")
def list_suggestions(admin: AdminCaller, db: AdminDb) -> list[s.SuggestionOut]:
    _todo()


@router.patch("/admin/source-suggestions/{suggestion_id}")
def update_suggestion(
    suggestion_id: UUID, body: s.UpdateSuggestion, admin: AdminCaller, db: AdminDb
) -> s.SuggestionOut:
    _todo()
