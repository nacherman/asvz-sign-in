# ============================================================
# File:        src/asvz_core/models/lesson.py
# Version:     0.1.0
# Description: Lesson dataclass and status enum.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class LessonStatus(str, Enum):
    PENDING = "pending"
    SCHEDULED = "scheduled"
    SIGNED_UP = "signed_up"
    FAILED = "failed"
    FULL = "full"
    CLOSED = "closed"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"


@dataclass
class Lesson:
    """One ASVZ lesson instance."""

    id: int
    title: str
    sport_id: int | None
    sport_name: str
    facility_id: int | None
    facility_name: str
    start_at: datetime
    end_at: datetime
    enrollment_from: datetime
    enrollment_until: datetime
    places_available: int = 0
    max_participants: int = 0
    is_enrolled: bool = False
    cancelled: bool = False
    status: LessonStatus = LessonStatus.PENDING
    auto_signin: bool = True
    subscription_id: int | None = None
    raw: dict = field(default_factory=dict)
