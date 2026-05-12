# ============================================================
# File:        tests/asvz_core/test_subscription_service.py
# Version:     0.2.0
# Description: Tests for subscription service.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from asvz_core.api.lessons import LessonsClient
from asvz_core.models.lesson import Lesson
from asvz_core.models.subscription import LessonFilter, Subscription
from asvz_core.services.subscription_service import SubscriptionService


@pytest.fixture
def deps():
    """Fixture: mocked subscription service dependencies."""
    lessons_client = Mock(spec=LessonsClient)
    subs_repo = Mock()
    lessons_repo = Mock()
    return lessons_client, subs_repo, lessons_repo


def test_add_from_seed(deps) -> None:
    """Test creating a subscription from a seed lesson."""
    lessons_client, subs_repo, lessons_repo = deps

    now = datetime.now(tz=timezone.utc)
    seed_lesson = Lesson(
        id=123,
        title="Volleyball",
        sport_id=5,
        sport_name="Volleyball",
        facility_id=10,
        facility_name="Polyterrasse",
        start_at=now + timedelta(days=1),
        end_at=now + timedelta(days=1, hours=1),
        enrollment_from=now,
        enrollment_until=now + timedelta(days=2),
    )

    lessons_client.detail.return_value = seed_lesson
    lessons_client.search.return_value = [seed_lesson]
    subs_repo.insert.return_value = 1

    service = SubscriptionService(lessons_client, subs_repo, lessons_repo)
    filter_obj = LessonFilter(sport_id=5)
    timeframe_end = date.today() + timedelta(weeks=4)

    sub = service.add_from_seed(123, filter_obj, timeframe_end, auto_signin=True)

    assert sub.id == 1
    assert sub.filter == filter_obj
    assert sub.auto_signin is True
    subs_repo.insert.assert_called_once()
    lessons_client.search.assert_called_once()


def test_remove(deps) -> None:
    """Test removing a subscription."""
    lessons_client, subs_repo, lessons_repo = deps
    service = SubscriptionService(lessons_client, subs_repo, lessons_repo)
    service.remove(1)
    subs_repo.delete.assert_called_once_with(1)


def test_preview(deps) -> None:
    """Test preview of matching lessons."""
    lessons_client, subs_repo, lessons_repo = deps

    now = datetime.now(tz=timezone.utc)
    lessons = [
        Lesson(
            id=100 + i,
            title=f"Lesson {i}",
            sport_id=5,
            sport_name="Volleyball",
            facility_id=10,
            facility_name="Polyterrasse",
            start_at=now + timedelta(days=i),
            end_at=now + timedelta(days=i, hours=1),
            enrollment_from=now,
            enrollment_until=now + timedelta(days=10),
        )
        for i in range(3)
    ]
    lessons_client.search.return_value = lessons

    service = SubscriptionService(lessons_client, subs_repo, lessons_repo)
    filter_obj = LessonFilter(sport_id=5)
    timeframe_end = date.today() + timedelta(weeks=4)

    count = service.preview(filter_obj, timeframe_end)
    assert count == 3
    lessons_client.search.assert_called_once()


def test_recalibrate(deps) -> None:
    """Test recalibrating a subscription filter."""
    lessons_client, subs_repo, lessons_repo = deps

    now = datetime.now(tz=timezone.utc)
    existing_sub = Subscription(
        id=1,
        created_at=now,
        seed_lesson_id=123,
        filter=LessonFilter(sport_id=5),
        timeframe_end=date.today() + timedelta(weeks=4),
    )

    lesson = Lesson(
        id=123,
        title="Volleyball",
        sport_id=5,
        sport_name="Volleyball",
        facility_id=10,
        facility_name="Polyterrasse",
        start_at=now + timedelta(days=1),
        end_at=now + timedelta(days=1, hours=1),
        enrollment_from=now,
        enrollment_until=now + timedelta(days=2),
    )

    subs_repo.list_all.return_value = [existing_sub]
    lessons_client.search.return_value = [lesson]

    service = SubscriptionService(lessons_client, subs_repo, lessons_repo)
    new_filter = LessonFilter(sport_id=5, facility_id=10)
    result = service.recalibrate(1, new_filter)

    assert result.filter == new_filter
    assert len(result.matched_lesson_ids) == 1
