# ============================================================
# File:        src/asvz_core/storage/repos/subscriptions_repo.py
# Version:     0.2.0
# Description: CRUD over the subscriptions table.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date, datetime, time

from asvz_core.models.subscription import LessonFilter, Subscription
from asvz_core.storage.db import Database


class SubscriptionsRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    def insert(self, sub: Subscription) -> int:
        cur = self._db.conn.cursor()
        cur.execute(
            "INSERT INTO subscriptions "
            "(created_at, seed_lesson_id, filter_json, timeframe_end, auto_signin, notes) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                sub.created_at.isoformat(),
                sub.seed_lesson_id,
                _filter_to_json(sub.filter),
                sub.timeframe_end.isoformat(),
                int(sub.auto_signin),
                sub.notes,
            ),
        )
        return int(cur.lastrowid)

    def list_all(self) -> list[Subscription]:
        rows = self._db.conn.execute(
            "SELECT * FROM subscriptions ORDER BY created_at DESC"
        ).fetchall()
        return [self._row_to_sub(r) for r in rows]

    def delete(self, subscription_id: int) -> None:
        self._db.conn.execute(
            "DELETE FROM subscriptions WHERE id = ?", (subscription_id,)
        )

    @staticmethod
    def _row_to_sub(row):
        return Subscription(
            id=row["id"],
            created_at=datetime.fromisoformat(row["created_at"]),
            seed_lesson_id=row["seed_lesson_id"],
            filter=_filter_from_json(row["filter_json"]),
            timeframe_end=date.fromisoformat(row["timeframe_end"]),
            auto_signin=bool(row["auto_signin"]),
            notes=row["notes"] or "",
        )


def _filter_to_json(f: LessonFilter) -> str:
    data = asdict(f)
    if data.get("start_time") is not None:
        data["start_time"] = f.start_time.isoformat() if f.start_time else None
    return json.dumps(data)


def _filter_from_json(blob: str) -> LessonFilter:
    data = json.loads(blob) if blob else {}
    raw_time = data.get("start_time")
    if isinstance(raw_time, str):
        data["start_time"] = time.fromisoformat(raw_time)
    return LessonFilter(**data)
