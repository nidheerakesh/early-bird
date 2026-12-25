"""The saved details that easy apply and eligibility use."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app import clock
from app import schemas as s
from app.models import Profile


def load(db: Session, user_id: UUID) -> s.ProfileData:
    row = db.get(Profile, user_id)
    if row is None:
        return s.ProfileData()
    return s.ProfileData(**{name: getattr(row, name) for name in s.ProfileData.model_fields})


def save(db: Session, user_id: UUID, data: s.ProfileData) -> s.ProfileData:
    values = data.model_dump(mode="json")
    refuse_null_characters(values)
    # An empty box means "not stated", which eligibility reads from null.
    values["branch"] = values["branch"] or None
    values["interests"] = list(dict.fromkeys(values["interests"]))
    row = db.get(Profile, user_id)
    if row is None:
        row = Profile(user_id=user_id)
        db.add(row)
    for name, value in values.items():
        setattr(row, name, value)
    row.updated_at = clock.now()
    db.commit()
    db.refresh(row)
    return load(db, user_id)


def refuse_null_characters(value: object) -> None:
    """Postgres cannot store them, and would answer with an error nobody can act on."""
    if isinstance(value, str):
        if "\x00" in value:
            raise HTTPException(400, "The text has a character that can't be saved. Retype it.")
    elif isinstance(value, dict):
        for item in value.values():
            refuse_null_characters(item)
    elif isinstance(value, list):
        for item in value:
            refuse_null_characters(item)
