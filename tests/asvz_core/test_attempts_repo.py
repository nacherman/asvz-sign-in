# ============================================================
# File:        tests/asvz_core/test_attempts_repo.py
# Version:     0.2.0
# Description: Unit tests for attempts repository (append-only log).
# Author:      Nils Achermann
# ============================================================

from datetime import datetime, timezone

from asvz_core.models.attempt import Attempt, AttemptOutcome
from asvz_core.models.lesson import Lesson, LessonStatus
from asvz_core.storage.db import Database
from asvz_core.storage.repos.attempts_repo import AttemptsRepo
from asvz_core.storage.repos.lessons_repo import LessonsRepo


def _seed_lesson(db: Database, lesson_id: int) -> None:
    """Insert a parent lesson row so attempts pass the FK check."""
    repo = LessonsRepo(db)
    now = datetime.now(tz=timezone.utc)
    lesson = Lesson(
        id=lesson_id,
        title="Test",
        sport_id=1,
        sport_name="Test",
        facility_id=1,
        facility_name="Test",
        start_at=now,
        end_at=now,
        enrollment_from=now,
        enrollment_until=now,
        status=LessonStatus.PENDING,
    )
    repo.upsert(lesson)


def test_attempts_repo_append_and_recent(tmp_path):
    """Test appending attempts and fetching recent ones."""
    db = Database(tmp_path / "test.db")
    _seed_lesson(db, 123)
    repo = AttemptsRepo(db)

    now = datetime.now(tz=timezone.utc)
    attempt = Attempt(
        id=None,
        lesson_id=123,
        fired_at=now,
        outcome=AttemptOutcome.SUCCESS,
        http_status=201,
        response_excerpt="",
        duration_ms=50,
    )

    attempt_id = repo.append(attempt)
    assert attempt_id > 0

    recent = repo.recent(limit=5)
    assert len(recent) >= 1
    assert recent[-1].lesson_id == 123


def test_attempts_repo_for_lesson(tmp_path):
    """Test fetching attempts for a specific lesson."""
    db = Database(tmp_path / "test.db")
    _seed_lesson(db, 123)
    repo = AttemptsRepo(db)

    now = datetime.now(tz=timezone.utc)

    for i in range(3):
        attempt = Attempt(
            id=None,
            lesson_id=123,
            fired_at=now,
            outcome=AttemptOutcome.FULL,
            http_status=422,
            response_excerpt="Full",
            duration_ms=10 + i,
        )
        repo.append(attempt)

    lesson_attempts = repo.for_lesson(123)
    assert len(lesson_attempts) == 3
    assert all(a.lesson_id == 123 for a in lesson_attempts)


def test_attempts_repo_outcome_roundtrip(tmp_path):
    """Test that AttemptOutcome enum survives round-trip."""
    db = Database(tmp_path / "test.db")
    _seed_lesson(db, 999)
    repo = AttemptsRepo(db)

    now = datetime.now(tz=timezone.utc)
    for outcome in AttemptOutcome:
        attempt = Attempt(
            id=None,
            lesson_id=999,
            fired_at=now,
            outcome=outcome,
            http_status=200,
            response_excerpt="",
            duration_ms=0,
        )
        repo.append(attempt)

    attempts = repo.for_lesson(999)
    assert len(attempts) == len(AttemptOutcome)
    for attempt in attempts:
        assert isinstance(attempt.outcome, AttemptOutcome)
