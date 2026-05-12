# ============================================================
# File:        tests/asvz_core/test_scheduler_worker.py
# Version:     0.1.0
# Description: Tests for adaptive polling runner with mocked API.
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
from asvz_core.scheduler.worker import (
    RunnerDeps,
    SignupOutcome,
    SignupRunner,
    current_poll_period,
)


@pytest.fixture
def mock_deps() -> RunnerDeps:
    """Fixture: mocked runner dependencies."""
    defaults = Defaults(
        poll_period_seconds=0.01,
        poll_window_seconds=2,
        preheat_lead_seconds=60,
    )

    lessons_client = Mock(spec=LessonsClient)
    enrollment_client = Mock(spec=EnrollmentClient)
    refresh_token = Mock()

    return RunnerDeps(
        lessons=lessons_client,
        enrollment=enrollment_client,
        refresh_token=refresh_token,
        defaults=defaults,
    )


def test_runner_success(mock_deps: RunnerDeps) -> None:
    """Test successful enrollment."""
    now_utc = datetime.now(tz=timezone.utc)
    t0 = now_utc + timedelta(seconds=0.1)

    lesson = Lesson(
        id=123,
        title="Test",
        sport_id=1,
        sport_name="Volleyball",
        facility_id=2,
        facility_name="Polyterrasse",
        start_at=now_utc + timedelta(hours=1),
        end_at=now_utc + timedelta(hours=2),
        enrollment_from=t0,
        enrollment_until=now_utc + timedelta(hours=3),
        places_available=5,
        cancelled=False,
    )

    mock_deps.lessons.detail.return_value = lesson
    mock_deps.enrollment.enroll.return_value = EnrollmentResult(
        status=EnrollmentStatus.SUCCESS,
        http_status=201,
        place_number=5,
    )

    runner = SignupRunner(lesson_id=123, t0_utc=t0, deps=mock_deps)
    outcome = runner.run()

    assert outcome == SignupOutcome.SUCCESS
    mock_deps.enrollment.enroll.assert_called_once_with(123)


def test_runner_cancelled(mock_deps: RunnerDeps) -> None:
    """Test lesson is cancelled."""
    now_utc = datetime.now(tz=timezone.utc)
    t0 = now_utc + timedelta(seconds=0.1)

    lesson = Lesson(
        id=123,
        title="Test",
        sport_id=1,
        sport_name="Volleyball",
        facility_id=2,
        facility_name="Polyterrasse",
        start_at=now_utc + timedelta(hours=1),
        end_at=now_utc + timedelta(hours=2),
        enrollment_from=t0,
        enrollment_until=now_utc + timedelta(hours=3),
        cancelled=True,
    )

    mock_deps.lessons.detail.return_value = lesson

    runner = SignupRunner(lesson_id=123, t0_utc=t0, deps=mock_deps)
    outcome = runner.run()

    assert outcome == SignupOutcome.CANCELLED


def test_runner_closed(mock_deps: RunnerDeps) -> None:
    """Test enrollment is closed."""
    now_utc = datetime.now(tz=timezone.utc)
    t0 = now_utc + timedelta(seconds=0.01)

    lesson = Lesson(
        id=123,
        title="Test",
        sport_id=1,
        sport_name="Volleyball",
        facility_id=2,
        facility_name="Polyterrasse",
        start_at=now_utc + timedelta(hours=1),
        end_at=now_utc + timedelta(hours=2),
        enrollment_from=t0,
        enrollment_until=now_utc + timedelta(hours=3),
        cancelled=False,
    )

    mock_deps.lessons.detail.return_value = lesson
    mock_deps.enrollment.enroll.return_value = EnrollmentResult(
        status=EnrollmentStatus.CLOSED,
        http_status=422,
    )

    runner = SignupRunner(lesson_id=123, t0_utc=t0, deps=mock_deps)
    outcome = runner.run()

    assert outcome == SignupOutcome.CLOSED


def test_runner_timeout(mock_deps: RunnerDeps) -> None:
    """Test runner times out after polling window expires."""
    now_utc = datetime.now(tz=timezone.utc)
    t0 = now_utc + timedelta(seconds=10)

    lesson = Lesson(
        id=123,
        title="Test",
        sport_id=1,
        sport_name="Volleyball",
        facility_id=2,
        facility_name="Polyterrasse",
        start_at=now_utc + timedelta(hours=1),
        end_at=now_utc + timedelta(hours=2),
        enrollment_from=t0,
        enrollment_until=now_utc + timedelta(hours=3),
        cancelled=False,
    )

    mock_deps.lessons.detail.return_value = lesson
    mock_deps.enrollment.enroll.return_value = EnrollmentResult(
        status=EnrollmentStatus.FULL,
        http_status=422,
    )

    runner = SignupRunner(lesson_id=123, t0_utc=t0, deps=mock_deps)
    outcome = runner.run()

    assert outcome == SignupOutcome.TIMEOUT


def test_runner_auth_refresh(mock_deps: RunnerDeps) -> None:
    """Test token refresh on 401 then success."""
    now_utc = datetime.now(tz=timezone.utc)
    t0 = now_utc + timedelta(seconds=0.01)

    lesson = Lesson(
        id=123,
        title="Test",
        sport_id=1,
        sport_name="Volleyball",
        facility_id=2,
        facility_name="Polyterrasse",
        start_at=now_utc + timedelta(hours=1),
        end_at=now_utc + timedelta(hours=2),
        enrollment_from=t0,
        enrollment_until=now_utc + timedelta(hours=3),
        cancelled=False,
    )

    mock_deps.lessons.detail.return_value = lesson
    mock_deps.enrollment.enroll.side_effect = [
        EnrollmentResult(status=EnrollmentStatus.UNAUTHORIZED, http_status=401),
        EnrollmentResult(
            status=EnrollmentStatus.SUCCESS, http_status=201, place_number=5
        ),
    ]

    runner = SignupRunner(lesson_id=123, t0_utc=t0, deps=mock_deps)
    outcome = runner.run()

    assert outcome == SignupOutcome.SUCCESS
    mock_deps.refresh_token.assert_called_once()
    assert mock_deps.enrollment.enroll.call_count == 2


def test_current_poll_period_three_tiers() -> None:
    """Hot ±1s wins; critical ±60s wraps it; cold otherwise."""
    defaults = Defaults()
    t0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)

    cases = [
        (-120.0, defaults.poll_period_seconds),           # cold pre
        (-60.0, defaults.poll_period_critical_seconds),   # critical pre edge
        (-1.5, defaults.poll_period_critical_seconds),    # critical pre
        (-1.0, defaults.poll_period_hot_seconds),         # hot pre edge
        (-0.1, defaults.poll_period_hot_seconds),         # hot pre
        (0.0, defaults.poll_period_hot_seconds),          # T0
        (1.0, defaults.poll_period_hot_seconds),          # hot post edge
        (2.5, defaults.poll_period_critical_seconds),     # critical post
        (60.0, defaults.poll_period_critical_seconds),    # critical post edge
        (90.0, defaults.poll_period_seconds),             # cold post
    ]
    for delta_s, expected in cases:
        now = t0 + timedelta(seconds=delta_s)
        got = current_poll_period(now, t0, defaults)
        assert got == expected, f"delta={delta_s}s: expected {expected}, got {got}"
