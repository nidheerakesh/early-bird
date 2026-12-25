"""Request limits that last longer than one scan, kept in ``job_state``."""

import calendar
from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app import clock
from app.db import system_session
from app.models import JobState


class Allowance:
    """A service's monthly requests, spread over the days and shared by its sources.

    A request is counted before it is made, so a crash can waste one but never overspend.
    """

    def __init__(self, service: str, *, per_month: int, per_day: int) -> None:
        self.key = f"{service}_requests"
        self.per_month = per_month
        self.per_day = per_day

    def take(self, source_id: UUID, sharing: list[UUID], today: date) -> int | None:
        """Use one request. Returns the source's running count, or None when today's is used."""
        with system_session() as session:
            session.execute(
                insert(JobState).values(key=self.key, value={}).on_conflict_do_nothing()
            )
            row = session.scalar(select(JobState).where(JobState.key == self.key).with_for_update())
            state = row.value
            month, day, name = today.strftime("%Y-%m"), today.isoformat(), str(source_id)
            used = state.get("used", 0) if state.get("month") == month else 0
            today_by_source = state.get("today", {}) if state.get("day") == day else {}
            turns = state.get("turns", {})

            spent_today = sum(today_by_source.values())
            days_left = calendar.monthrange(today.year, today.month)[1] - today.day + 1
            left_this_morning = self.per_month - (used - spent_today)
            allowed = min(self.per_day, -(-left_this_morning // days_left))
            share = _share(allowed, source_id, sharing, today)
            if today_by_source.get(name, 0) >= share or used >= self.per_month:
                return None

            turn = turns.get(name, 0)
            row.value = {
                "month": month,
                "used": used + 1,
                "day": day,
                "today": {**today_by_source, name: today_by_source.get(name, 0) + 1},
                "turns": {**turns, name: turn + 1},
            }
            row.updated_at = clock.now()
            session.commit()
            return turn


def _share(allowed: int, source_id: UUID, sharing: list[UUID], today: date) -> int:
    """An equal part each. What is left over goes to different sources on different days."""
    names = sorted({*sharing, source_id})
    whole, extra = divmod(max(allowed, 0), len(names))
    place = (names.index(source_id) + today.toordinal()) % len(names)
    return whole + (1 if place < extra else 0)
