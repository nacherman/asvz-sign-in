# ============================================================
# File:        tests/asvz_core/test_signup_service.py
# Version:     0.2.0
# Description: Tests for the signup service facade.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from asvz_core.api.enrollment import (
    EnrollmentClient,
    EnrollmentResult,
    EnrollmentStatus,
)
from asvz_core.api.lessons import LessonsClient
from asvz_core.config import Defaults
from asvz_core.models.lesson import Lesson
from asvz_core.scheduler.engine import SignupScheduler
from asvz_core.services.signup_service import SignupService


@pytest.fixture
def deps():
    """Fixture: mocked service dependencies."""
    lessons_client = Mock(spec=LessonsClient)
    enrollment_client = Mock(spec=EnrollmentClient)

    def fake_runner_factory(lesson_id, t0):
        runner = Mock()
        runner.lesson_id = lesson_id
        return runner

    scheduler = SignupScheduler(fake_runner_factory)
    return lessons_client, enrollment_client, scheduler


def test_sign_up_now(deps) -> None:
    """Test immediate enrollment attempt."""
    lessons_client, enrollment_client, scheduler = deps

    enrollment_client.enroll.return_value = EnrollmentResult(
        status=EnrollmentStatus.SUCCESS, http_status=201, place_number=5
    )

    service = SignupService(
        lessons_client=lessons_client,
        enrollment_client=enrollment_client,
        refresh_token_fn=lambda: None,
        scheduler=scheduler,
    )

    result = service.sign_up_now(123)

    assert result.status == EnrollmentStatus.SUCCESS
    enrollment_client.enroll.assert_called_once_with(123)


def test_cancel(deps) -> None:
    """Test cancellation."""
    lessons_client, enrollment_client, scheduler = deps

    enrollment_client.cancel.return_value = EnrollmentResult(
        status=EnrollmentStatus.SUCCESS, http_status=200
    )

    service = SignupService(
        lessons_client=lessons_client,
        enrollment_client=enrollment_client,
        refresh_token_fn=lambda: None,
        scheduler=scheduler,
    )

    result = service.cancel(123)

    assert result.status == EnrollmentStatus.SUCCESS
    enrollment_client.cancel.assert_called_once_with(123)


def test_schedule_auto_signup(deps) -> None:
    """Test scheduling auto-signup with explicit t0."""
    lessons_client, enrollment_client, scheduler = deps

    t0 = datetime.now(tz=timezone.utc) + timedelta(hours=1)

    service = SignupService(
        lessons_client=lessons_client,
        enrollment_client=enrollment_client,
        refresh_token_fn=lambda: None,
        scheduler=scheduler,
    )

    service.schedule_auto_signup(123, t0)

    with scheduler._lock:
        assert len(scheduler._heap) == 1


def test_run_now_blocking(deps) -> None:
    """Test blocking runner (polling-based signup)."""
    lessons_client, enrollment_client, scheduler = deps

    now = datetime.now(tz=timezone.utc)
    lesson = Lesson(
        id=123,
        title="Test",
        sport_id=1,
        sport_name="Volleyball",
        facility_id=2,
        facility_name="Polyterrasse",
        start_at=now + timedelta(hours=1),
        end_at=now + timedelta(hours=2),
        enrollment_from=now + timedelta(seconds=0.1),
        enrollment_until=now + timedelta(hours=3),
    )

    lessons_client.detail.return_value = lesson
    enrollment_client.enroll.return_value = EnrollmentResult(
        status=EnrollmentStatus.SUCCESS, http_status=201, place_number=5
    )

    service = SignupService(
        lessons_client=lessons_client,
        enrollment_client=enrollment_client,
        refresh_token_fn=lambda: None,
        scheduler=scheduler,
        defaults=Defaults(poll_period_seconds=0.01, poll_window_seconds=2),
    )

    outcome = service.run_now_blocking(123)
    assert outcome.value == "success"
