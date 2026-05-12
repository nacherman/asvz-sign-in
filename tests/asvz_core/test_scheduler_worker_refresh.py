# ============================================================
# File:        tests/asvz_core/test_scheduler_worker_refresh.py
# Version:     0.1.0
# Description: SignupRunner refreshes auth on persistent 5xx and emits periodic logs.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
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
)


def _lesson(t0: datetime) -> Lesson:
    """Build a not-cancelled lesson whose enrollment opens at t0."""
    return Lesson(
        id=731793,
        title="Test",
        sport_id=1,
        sport_name="Volleyball",
        facility_id=2,
        facility_name="Polyterrasse",
        start_at=t0 + timedelta(hours=1),
        end_at=t0 + timedelta(hours=2),
        enrollment_from=t0,
        enrollment_until=t0 + timedelta(hours=3),
        cancelled=False,
    )


@pytest.fixture(autouse=True)
def _fast_sleep(monkeypatch):
    """Make time.sleep a no-op so polls do not stall the test."""
    monkeypatch.setattr("asvz_core.scheduler.worker.time.sleep", lambda *_: None)


def _deps(threshold: int = 5, max_refresh: int = 1) -> RunnerDeps:
    defaults = Defaults(
        poll_period_seconds=0.001,
        poll_period_critical_seconds=0.001,
        poll_period_hot_seconds=0.001,
        poll_window_seconds=2,
        attempt_log_every=20,
        auth_failure_streak_threshold=threshold,
        max_auth_refresh_attempts=max_refresh,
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


def test_signup_runner_refreshes_token_on_persistent_5xx() -> None:
    now = datetime.now(tz=timezone.utc)
    t0 = now + timedelta(seconds=0.001)
    deps = _deps(threshold=5, max_refresh=1)
    deps.lessons.detail.return_value = _lesson(t0)
    deps.enrollment.enroll.side_effect = [
        EnrollmentResult(EnrollmentStatus.RETRYABLE_ERROR, 500, message="")
        for _ in range(5)
    ] + [
        EnrollmentResult(EnrollmentStatus.SUCCESS, 201, place_number=7),
    ]

    outcome = SignupRunner(lesson_id=731793, t0_utc=t0, deps=deps).run()

    assert outcome is SignupOutcome.SUCCESS
    deps.refresh_token.assert_called_once()
    assert deps.enrollment.enroll.call_count == 6


def test_signup_runner_bails_after_refresh_still_fails() -> None:
    now = datetime.now(tz=timezone.utc)
    t0 = now + timedelta(seconds=0.001)
    deps = _deps(threshold=5, max_refresh=1)
    deps.lessons.detail.return_value = _lesson(t0)
    deps.enrollment.enroll.return_value = EnrollmentResult(
        EnrollmentStatus.RETRYABLE_ERROR, 500, message=""
    )

    outcome = SignupRunner(lesson_id=731793, t0_utc=t0, deps=deps).run()

    assert outcome is SignupOutcome.AUTH_FAILED
    deps.refresh_token.assert_called_once()


def test_signup_runner_resets_streak_on_not_yet() -> None:
    """A NOT_YET interleaved into a 5xx burst must reset the auth streak."""
    now = datetime.now(tz=timezone.utc)
    t0 = now + timedelta(seconds=0.001)
    deps = _deps(threshold=5, max_refresh=1)
    deps.lessons.detail.return_value = _lesson(t0)
    deps.enrollment.enroll.side_effect = (
        [EnrollmentResult(EnrollmentStatus.RETRYABLE_ERROR, 500, message="")] * 4
        + [EnrollmentResult(EnrollmentStatus.NOT_YET, 422, message="noch nicht")]
        + [EnrollmentResult(EnrollmentStatus.RETRYABLE_ERROR, 500, message="")] * 4
        + [EnrollmentResult(EnrollmentStatus.SUCCESS, 201, place_number=1)]
    )

    outcome = SignupRunner(lesson_id=731793, t0_utc=t0, deps=deps).run()

    assert outcome is SignupOutcome.SUCCESS
    deps.refresh_token.assert_not_called()


def test_signup_runner_logs_periodic_summary(caplog) -> None:
    now = datetime.now(tz=timezone.utc)
    t0 = now + timedelta(seconds=0.001)
    deps = _deps(threshold=999, max_refresh=0)  # never refresh in this test
    # Override attempt_log_every to make the test fast.
    deps = RunnerDeps(
        lessons=deps.lessons,
        enrollment=deps.enrollment,
        refresh_token=deps.refresh_token,
        defaults=Defaults(
            poll_period_seconds=0.001,
            poll_period_critical_seconds=0.001,
            poll_period_hot_seconds=0.001,
            poll_window_seconds=2,
            attempt_log_every=5,
            auth_failure_streak_threshold=999,
            max_auth_refresh_attempts=0,
        ),
    )
    deps.lessons.detail.return_value = _lesson(t0)
    # 5 NOT_YET so we trigger one periodic summary, then SUCCESS.
    deps.enrollment.enroll.side_effect = (
        [EnrollmentResult(EnrollmentStatus.NOT_YET, 422, message="noch nicht")] * 5
        + [EnrollmentResult(EnrollmentStatus.SUCCESS, 201, place_number=1)]
    )

    with caplog.at_level(logging.INFO, logger="asvz_core.scheduler.worker"):
        outcome = SignupRunner(lesson_id=731793, t0_utc=t0, deps=deps).run()

    assert outcome is SignupOutcome.SUCCESS
    msgs = [r.getMessage() for r in caplog.records]
    # First-attempt INFO line.
    assert any("attempt 1" in m and "not_yet" in m for m in msgs)
    # Periodic summary at attempt 5.
    assert any("attempt 5" in m and "last=422" in m for m in msgs)


def test_signup_runner_full_then_succeeds_when_capacity_frees() -> None:
    """A 5xx body containing 'voll' is reclassified to FULL; FULL retries
    (someone may cancel), so a subsequent SUCCESS terminates the runner."""
    now = datetime.now(tz=timezone.utc)
    t0 = now + timedelta(seconds=0.001)
    deps = _deps()
    deps.lessons.detail.return_value = _lesson(t0)
    deps.enrollment.enroll.side_effect = [
        EnrollmentResult(EnrollmentStatus.FULL, 500, message="Lektion ist voll"),
        EnrollmentResult(EnrollmentStatus.FULL, 422, message="ausgebucht"),
        EnrollmentResult(EnrollmentStatus.SUCCESS, 201, place_number=1),
    ]

    outcome = SignupRunner(lesson_id=731793, t0_utc=t0, deps=deps).run()

    assert outcome is SignupOutcome.SUCCESS
    assert deps.enrollment.enroll.call_count == 3
