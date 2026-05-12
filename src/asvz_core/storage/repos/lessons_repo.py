# ============================================================
# File:        src/asvz_core/storage/repos/lessons_repo.py
# Version:     0.4.0
# Description: CRUD over the lessons table.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import json
from datetime import datetime

from asvz_core.models.lesson import Lesson, LessonStatus
from asvz_core.storage.db import Database


class LessonsRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    def upsert(self, lesson: Lesson) -> None:
        raw = dict(lesson.raw or {})
        raw.setdefault("title", lesson.title)
        raw_json = json.dumps(raw)
        self._db.conn.execute(
            "INSERT OR REPLACE INTO lessons "
            "(id, subscription_id, sport_id, sport_name, facility_id, "
            " facility_name, start_at, end_at, enrollment_from, enrollment_until, "
            " status, auto_signin, cancelled, is_enrolled, places_available, "
            " max_participants, raw_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                lesson.id,
                lesson.subscription_id,
                lesson.sport_id,
                lesson.sport_name,
                lesson.facility_id,
                lesson.facility_name,
                lesson.start_at.isoformat(),
                lesson.end_at.isoformat(),
                lesson.enrollment_from.isoformat(),
                lesson.enrollment_until.isoformat(),
                lesson.status.value,
                int(lesson.auto_signin),
                int(bool(lesson.cancelled)),
                int(bool(lesson.is_enrolled)),
                int(lesson.places_available or 0),
                int(lesson.max_participants or 0),
                raw_json,
            ),
        )

    def get(self, lesson_id: int):
        row = self._db.conn.execute(
            "SELECT * FROM lessons WHERE id = ?", (lesson_id,)
        ).fetchone()
        return self._row_to_lesson(row) if row else None

    def list_for_subscription(self, subscription_id: int) -> list[Lesson]:
        rows = self._db.conn.execute(
            "SELECT * FROM lessons WHERE subscription_id = ? ORDER BY start_at",
            (subscription_id,),
        ).fetchall()
        return [self._row_to_lesson(r) for r in rows]

    def list_all(self) -> list[Lesson]:
        """Return every lesson row, ordered by start_at."""
        rows = self._db.conn.execute(
            "SELECT * FROM lessons ORDER BY start_at"
        ).fetchall()
        return [self._row_to_lesson(r) for r in rows]

    def list_between(self, start_iso: str, end_iso: str) -> list[Lesson]:
        """Return lessons with start_at in the half-open [start, end) range."""
        rows = self._db.conn.execute(
            "SELECT * FROM lessons WHERE start_at >= ? AND start_at < ? "
            "ORDER BY start_at",
            (start_iso, end_iso),
        ).fetchall()
        return [self._row_to_lesson(r) for r in rows]

    def update_status(self, lesson_id: int, status: LessonStatus) -> None:
        self._db.conn.execute(
            "UPDATE lessons SET status = ? WHERE id = ?",
            (status.value, lesson_id),
        )

    def mark_enrolled(self, lesson_id: int) -> None:
        """Flip is_enrolled=True and status=SIGNED_UP on a successful signup.

        Called from SignupService when the runner reports SUCCESS or
        ALREADY_ENROLLED. Without this, the local row stays
        is_enrolled=False until the next 30-min sync, so calendar
        chips keep showing the green "auto-signin armed" colour
        instead of the blue "enrolled" colour.
        """
        self._db.conn.execute(
            "UPDATE lessons SET is_enrolled = 1, status = ? WHERE id = ?",
            (LessonStatus.SIGNED_UP.value, lesson_id),
        )

    def delete(self, lesson_id: int) -> None:
        """Remove a lesson row from local storage.

        Does NOT cancel the ASVZ-side enrollment — call
        ``EnrollmentClient.cancel`` first if the user is currently
        enrolled and wants to drop out. This is purely a local
        bookkeeping delete (e.g. user prunes their list).
        """
        self._db.conn.execute("DELETE FROM lessons WHERE id = ?", (lesson_id,))

    @staticmethod
    def _row_to_lesson(row):
        raw = json.loads(row["raw_json"]) if row["raw_json"] else {}
        keys = row.keys() if hasattr(row, "keys") else []
        cancelled = bool(row["cancelled"]) if "cancelled" in keys else False
        is_enrolled = bool(row["is_enrolled"]) if "is_enrolled" in keys else False
        places_available = int(row["places_available"]) if "places_available" in keys else 0
        max_participants = int(row["max_participants"]) if "max_participants" in keys else 0
        return Lesson(
            id=row["id"],
            title=raw.get("title", ""),
            sport_id=row["sport_id"],
            sport_name=row["sport_name"] or "",
            facility_id=row["facility_id"],
            facility_name=row["facility_name"] or "",
            start_at=datetime.fromisoformat(row["start_at"]),
            end_at=datetime.fromisoformat(row["end_at"]),
            enrollment_from=datetime.fromisoformat(row["enrollment_from"]),
            enrollment_until=datetime.fromisoformat(row["enrollment_until"]),
            status=LessonStatus(row["status"]),
            auto_signin=bool(row["auto_signin"]),
            cancelled=cancelled,
            is_enrolled=is_enrolled,
            places_available=places_available,
            max_participants=max_participants,
            subscription_id=row["subscription_id"],
            raw=raw,
        )
