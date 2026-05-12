# ============================================================
# File:        tests/asvz_core/test_lessons_repo_persistence.py
# Version:     0.1.0
# Description: LessonsRepo round-trip preserves all bool/count fields.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from asvz_core.models.lesson import Lesson, LessonStatus
from asvz_core.storage.db import Database
from asvz_core.storage.repos.lessons_repo import LessonsRepo


def _make(lid: int, *, cancelled=False, is_enrolled=False, places=10, mx=20) -> Lesson:
    now = datetime.now(timezone.utc)
    return Lesson(
        id=lid, title=f"L{lid}", sport_id=1, sport_name="Kondi",
        facility_id=1, facility_name="X",
        start_at=now, end_at=now + timedelta(hours=1),
        enrollment_from=now, enrollment_until=now + timedelta(hours=2),
        places_available=places, max_participants=mx,
        is_enrolled=is_enrolled, cancelled=cancelled,
        status=LessonStatus.PENDING, auto_signin=True, raw={},
    )


def test_cancelled_flag_round_trips(tmp_path):
    db = Database(path=tmp_path / "x.db")
    repo = LessonsRepo(db)
    repo.upsert(_make(1, cancelled=True))
    out = repo.get(1)
    assert out is not None
    assert out.cancelled is True


def test_is_enrolled_round_trips(tmp_path):
    db = Database(path=tmp_path / "x.db")
    repo = LessonsRepo(db)
    repo.upsert(_make(2, is_enrolled=True))
    out = repo.get(2)
    assert out.is_enrolled is True


def test_places_round_trip(tmp_path):
    db = Database(path=tmp_path / "x.db")
    repo = LessonsRepo(db)
    repo.upsert(_make(3, places=42, mx=100))
    out = repo.get(3)
    assert out.places_available == 42
    assert out.max_participants == 100


def test_defaults_when_falsy(tmp_path):
    db = Database(path=tmp_path / "x.db")
    repo = LessonsRepo(db)
    repo.upsert(_make(4))
    out = repo.get(4)
    assert out.cancelled is False
    assert out.is_enrolled is False
    assert out.places_available == 10
    assert out.max_participants == 20


def test_legacy_db_without_new_columns_still_reads(tmp_path):
    """Pre-0.2.0 DBs lacked the new columns; read should default rather than crash."""
    import sqlite3
    p = tmp_path / "old.db"
    c = sqlite3.connect(str(p))
    c.execute(
        "CREATE TABLE lessons ("
        " id INTEGER PRIMARY KEY,"
        " subscription_id INTEGER,"
        " sport_id INTEGER, sport_name TEXT,"
        " facility_id INTEGER, facility_name TEXT,"
        " start_at TEXT NOT NULL, end_at TEXT NOT NULL,"
        " enrollment_from TEXT NOT NULL, enrollment_until TEXT NOT NULL,"
        " status TEXT NOT NULL, auto_signin INTEGER NOT NULL DEFAULT 1,"
        " raw_json TEXT)"
    )
    now = datetime.now(timezone.utc).isoformat()
    c.execute(
        "INSERT INTO lessons VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (5, None, 1, "Kondi", 1, "X", now, now, now, now, "pending", 1, "{}"),
    )
    c.commit()
    c.close()

    # Now open via Database — migration adds the new columns with defaults
    db = Database(path=p)
    repo = LessonsRepo(db)
    out = repo.get(5)
    assert out is not None
    assert out.cancelled is False
    assert out.is_enrolled is False
    assert out.places_available == 0
    assert out.max_participants == 0
