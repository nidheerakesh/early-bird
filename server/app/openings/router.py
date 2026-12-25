"""The openings list, plus sources and corrections for admins."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import case, func, select

from app import enums, ratelimit
from app import schemas as s
from app.db import user_session
from app.deps import AdminCaller, AdminDb, CallerDep, UserDb
from app.models import Source, SourceSuggestion
from app.openings import admin as admin_work
from app.openings import matching, service

router = APIRouter(tags=["openings"])

MAX_PENDING_SUGGESTIONS = 10
SUGGESTIONS_PER_DAY = 10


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
    # deadline_before includes that day and leaves out openings without a deadline.
    return service.list_for_user(
        db,
        caller.user_id,
        service.Filters(
            type=type,
            status=status,
            role_category=role_category,
            work_mode=work_mode,
            location=location,
            q=q,
            deadline_before=deadline_before,
        ),
        show_all=show_all,
        sort=sort,
        limit=limit,
        offset=offset,
    )


@router.get("/openings/{opening_id}")
def get_opening(opening_id: UUID, caller: CallerDep, db: UserDb) -> s.OpeningOut:
    opening = service.one_for_user(db, caller.user_id, opening_id)
    if opening is None:
        raise HTTPException(404, "This opening does not exist")
    return opening


@router.post("/source-suggestions", status_code=201)
def suggest_source(body: s.SuggestSource, caller: CallerDep, db: UserDb) -> s.SuggestionOut:
    ratelimit.check(f"suggest-source:{caller.user_id}", SUGGESTIONS_PER_DAY, 24 * 3600)
    pending = db.scalars(
        select(SourceSuggestion.url).where(
            SourceSuggestion.user_id == caller.user_id,
            SourceSuggestion.status == enums.SuggestionStatus.pending,
        )
    ).all()
    if matching.link_id(body.url) in {matching.link_id(url) for url in pending}:
        raise HTTPException(409, "You already suggested this site. An admin will look at it.")
    if len(pending) >= MAX_PENDING_SUGGESTIONS:
        raise HTTPException(
            409,
            f"You have {len(pending)} suggestions waiting. "
            "You can send more once an admin has looked at them.",
        )
    suggestion = SourceSuggestion(
        user_id=caller.user_id, name=body.name, url=body.url, note=body.note.strip()
    )
    db.add(suggestion)
    db.commit()
    db.refresh(suggestion)
    return s.SuggestionOut.model_validate(suggestion)


@router.patch("/admin/openings/{opening_id}")
def correct_opening(
    opening_id: UUID, body: s.CorrectOpening, admin: AdminCaller, db: AdminDb
) -> s.OpeningOut:
    admin_work.correct(db, opening_id, body)
    # Eligibility and tracking in the answer are the admin's own, so they need their own session.
    with user_session(admin.user_id) as own:
        opening = service.one_for_user(own, admin.user_id, opening_id)
    if opening is None:
        raise HTTPException(404, "This opening is not on the shared list")
    return opening


@router.get("/admin/sources")
def list_sources(admin: AdminCaller, db: AdminDb) -> list[s.SourceOut]:
    rows = db.scalars(select(Source).order_by(func.lower(Source.name)))
    return [s.SourceOut.model_validate(row) for row in rows]


@router.post("/admin/sources", status_code=201)
def add_source(body: s.AddSource, admin: AdminCaller, db: AdminDb) -> s.SourceOut:
    return s.SourceOut.model_validate(admin_work.add(db, body))


@router.patch("/admin/sources/{source_id}")
def update_source(
    source_id: UUID, body: s.UpdateSource, admin: AdminCaller, db: AdminDb
) -> s.SourceOut:
    return s.SourceOut.model_validate(admin_work.update(db, source_id, body))


@router.get("/admin/source-suggestions")
def list_suggestions(admin: AdminCaller, db: AdminDb) -> list[s.SuggestionOut]:
    waiting_first = case((SourceSuggestion.status == enums.SuggestionStatus.pending, 0), else_=1)
    rows = db.scalars(
        select(SourceSuggestion).order_by(waiting_first, SourceSuggestion.created_at.desc())
    )
    return [s.SuggestionOut.model_validate(row) for row in rows]


@router.patch("/admin/source-suggestions/{suggestion_id}")
def update_suggestion(
    suggestion_id: UUID, body: s.UpdateSuggestion, admin: AdminCaller, db: AdminDb
) -> s.SuggestionOut:
    suggestion = db.get(SourceSuggestion, suggestion_id)
    if suggestion is None:
        raise HTTPException(404, "This suggestion does not exist")
    suggestion.status = body.status.value
    db.commit()
    return s.SuggestionOut.model_validate(suggestion)
