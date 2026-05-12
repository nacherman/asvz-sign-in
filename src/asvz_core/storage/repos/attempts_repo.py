# ============================================================
# File:        src/asvz_core/storage/repos/attempts_repo.py
# Version:     0.2.0
# Description: Append-only history of signup attempts.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import datetime

from asvz_core.models.attempt import Attempt, AttemptOutcome
from asvz_core.storage.db import Database


class AttemptsRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    def append(self, attempt: Attempt) -> int:
        cur = self._db.conn.cursor()
        cur.execute(
            "INSERT INTO attempts "
            "(lesson_id, fired_at, outcome, http_status, response_excerpt, duration_ms) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                attempt.lesson_id,
                attempt.fired_at.isoformat(),
                attempt.outcome.value,
                attempt.http_status,
                attempt.response_excerpt,
                attempt.duration_ms,
            ),
        )
        return int(cur.lastrowid)

    def for_lesson(self, lesson_id: int, limit: int = 50) -> list[Attempt]:
        rows = self._db.conn.execute(
            "SELECT * FROM attempts WHERE lesson_id = ? ORDER BY fired_at DESC LIMIT ?",
            (lesson_id, limit),
        ).fetchall()
        return [self._row_to_attempt(r) for r in rows]

    def recent(self, limit: int = 20) -> list[Attempt]:
        rows = self._db.conn.execute(
            "SELECT * FROM attempts ORDER BY fired_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [self._row_to_attempt(r) for r in rows]

    @staticmethod
    def _row_to_attempt(row) -> Attempt:
        return Attempt(
            id=row["id"],
            lesson_id=row["lesson_id"],
            fired_at=datetime.fromisoformat(row["fired_at"]),
            outcome=AttemptOutcome(row["outcome"]),
            http_status=row["http_status"],
            response_excerpt=row["response_excerpt"] or "",
            duration_ms=row["duration_ms"] or 0,
        )
