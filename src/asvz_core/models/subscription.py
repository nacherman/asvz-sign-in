# ============================================================
# File:        src/asvz_core/models/subscription.py
# Version:     0.1.0
# Description: Subscription and LessonFilter dataclasses.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time


@dataclass
class LessonFilter:
    """User-defined match criteria. None = 'any' for that field."""

    sport_id: int | None = None
    sport_name: str | None = None
    weekday: int | None = None       # 0 = Monday
    start_time: time | None = None   # exact match
    facility_id: int | None = None
    facility_name: str | None = None
    instructor: str | None = None    # contains
    title_contains: str | None = None

    def is_empty(self) -> bool:
        return all(getattr(self, f.name) is None for f in self.__dataclass_fields__.values())


@dataclass
class Subscription:
    """A user's "give me Sport X every Mon 18:00 for the next N weeks"."""

    id: int | None
    created_at: datetime
    seed_lesson_id: int | None
    filter: LessonFilter
    timeframe_end: date
    auto_signin: bool = True
    notes: str = ""
    matched_lesson_ids: list[int] = field(default_factory=list)
