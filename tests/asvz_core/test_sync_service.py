# ============================================================
# File:        tests/asvz_core/test_sync_service.py
# Version:     0.2.0
# Description: Tests for the sync service.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from asvz_core.api.lessons import LessonsClient
from asvz_core.models.lesson import Lesson
from asvz_core.models.subscription import LessonFilter, Subscription
from asvz_core.services.sync_service import SyncService


@pytest.fixture
def deps():
    """Fixture: mocked sync service dependencies."""
    lessons_client = Mock(spec=LessonsClient)
    subs_repo = Mock()
    lessons_repo = Mock()
    return lessons_client, subs_repo, lessons_repo


def test_refresh_one(deps) -> None:
    """Test refreshing a single subscription."""
    lessons_client, subs_repo, lessons_repo = deps

    now = datetime.now(tz=timezone.utc)
    sub = Subscription(
        id=1,
        created_at=now,
        seed_lesson_id=123,
        filter=LessonFilter(sport_id=5),
        timeframe_end=date.today() + timedelta(weeks=4),
    )

    lessons = [
        Lesson(
            id=100 + i,
            title=f"Lesson {i}",
            sport_id=5,
            sport_name="Volleyball",
            facility_id=10,
            facility_name="Polyterrasse",
            start_at=now + timedelta(days=i + 1),
            end_at=now + timedelta(days=i + 1, hours=1),
            enrollment_from=now,
            enrollment_until=now + timedelta(days=10),
        )
        for i in range(3)
    ]

    subs_repo.list_all.return_value = [sub]
    lessons_client.search.return_value = lessons

    service = SyncService(lessons_client, subs_repo, lessons_repo)
    count = service.refresh_one(1)

    assert count == 3
    assert lessons_repo.upsert.call_count == 3


def test_refresh_all_subscriptions(deps) -> None:
    """Test refreshing all subscriptions."""
    lessons_client, subs_repo, lessons_repo = deps

    now = datetime.now(tz=timezone.utc)
    subs = [
        Subscription(
            id=i,
            created_at=now,
            seed_lesson_id=100 + i,
            filter=LessonFilter(sport_id=5),
            timeframe_end=date.today() + timedelta(weeks=4),
        )
        for i in range(1, 3)
    ]

    lessons = [
        Lesson(
            id=200 + j,
            title=f"Lesson {j}",
            sport_id=5,
            sport_name="Volleyball",
            facility_id=10,
            facility_name="Polyterrasse",
            start_at=now + timedelta(days=j + 1),
            end_at=now + timedelta(days=j + 1, hours=1),
            enrollment_from=now,
            enrollment_until=now + timedelta(days=10),
        )
        for j in range(2)
    ]

    subs_repo.list_all.return_value = subs
    lessons_client.search.return_value = lessons

    service = SyncService(lessons_client, subs_repo, lessons_repo)
    total = service.refresh_all_subscriptions()

    assert total == 4
    assert lessons_repo.upsert.call_count == 4


def test_refresh_one_not_found(deps) -> None:
    """Test refreshing a non-existent subscription."""
    lessons_client, subs_repo, lessons_repo = deps
    subs_repo.list_all.return_value = []

    service = SyncService(lessons_client, subs_repo, lessons_repo)
    with pytest.raises(ValueError, match="not found"):
        service.refresh_one(999)
