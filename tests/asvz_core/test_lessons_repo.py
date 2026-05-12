# ============================================================
# File:        tests/asvz_core/test_lessons_repo.py
# Version:     0.2.0
# Description: Unit tests for lessons repository CRUD.
# Author:      Nils Achermann
# ============================================================

from datetime import date, datetime, timedelta, timezone

from asvz_core.models.lesson import Lesson, LessonStatus
from asvz_core.models.subscription import LessonFilter, Subscription
from asvz_core.storage.db import Database
from asvz_core.storage.repos.lessons_repo import LessonsRepo
from asvz_core.storage.repos.subscriptions_repo import SubscriptionsRepo


def _seed_subscription(db: Database) -> int:
    """Insert a parent subscription so child rows pass the FK check."""
    repo = SubscriptionsRepo(db)
    sub = Subscription(
        id=None,
        created_at=datetime.now(tz=timezone.utc),
        seed_lesson_id=None,
        filter=LessonFilter(),
        timeframe_end=date.today() + timedelta(weeks=4),
    )
    return repo.insert(sub)


def test_lessons_repo_upsert_and_get(tmp_path):
    """Test inserting and fetching a lesson."""
    db = Database(tmp_path / "test.db")
    repo = LessonsRepo(db)

    now = datetime.now(tz=timezone.utc)
    lesson = Lesson(
        id=123,
        title="Volleyball",
        sport_id=5,
        sport_name="Volleyball",
        facility_id=10,
        facility_name="Polyterrasse",
        start_at=now,
        end_at=now,
        enrollment_from=now,
        enrollment_until=now,
        status=LessonStatus.PENDING,
    )

    repo.upsert(lesson)
    fetched = repo.get(123)

    assert fetched is not None
    assert fetched.id == 123
    assert fetched.title == "Volleyball"
    assert fetched.sport_id == 5


def test_lessons_repo_list_for_subscription(tmp_path):
    """Test fetching lessons by subscription."""
    db = Database(tmp_path / "test.db")
    repo = LessonsRepo(db)
    sub_id = _seed_subscription(db)

    now = datetime.now(tz=timezone.utc)

    lesson1 = Lesson(
        id=1,
        title="Lesson 1",
        sport_id=5,
        sport_name="Volleyball",
        facility_id=10,
        facility_name="Poly",
        start_at=now,
        end_at=now,
        enrollment_from=now,
        enrollment_until=now,
        subscription_id=sub_id,
    )

    lesson2 = Lesson(
        id=2,
        title="Lesson 2",
        sport_id=5,
        sport_name="Volleyball",
        facility_id=10,
        facility_name="Poly",
        start_at=now,
        end_at=now,
        enrollment_from=now,
        enrollment_until=now,
        subscription_id=sub_id,
    )

    repo.upsert(lesson1)
    repo.upsert(lesson2)

    lessons = repo.list_for_subscription(sub_id)
    assert len(lessons) == 2
    assert lessons[0].id in [1, 2]


def test_lessons_repo_update_status(tmp_path):
    """Test updating lesson status."""
    db = Database(tmp_path / "test.db")
    repo = LessonsRepo(db)

    now = datetime.now(tz=timezone.utc)
    lesson = Lesson(
        id=123,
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
    repo.update_status(123, LessonStatus.SIGNED_UP)

    fetched = repo.get(123)
    assert fetched.status == LessonStatus.SIGNED_UP
