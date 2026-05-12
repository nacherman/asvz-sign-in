# ============================================================
# File:        tests/asvz_core/test_signup_service_skew.py
# Version:     0.1.0
# Description: SignupService injects per-run clock-skew into RunnerDeps.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

from asvz_core.api.enrollment import EnrollmentClient
from asvz_core.api.lessons import LessonsClient
from asvz_core.services.signup_service import SignupService


def test_make_runner_calls_skew_provider_each_time() -> None:
    """make_runner must invoke its skew_provider once per call."""
    lessons_client = Mock(spec=LessonsClient)
    enrollment_client = Mock(spec=EnrollmentClient)

    calls: list[None] = []

    def provider() -> float:
        calls.append(None)
        return 0.123

    service = SignupService(
        lessons_client=lessons_client,
        enrollment_client=enrollment_client,
        refresh_token_fn=lambda: None,
        skew_provider=provider,
    )

    t0 = datetime.now(timezone.utc) + timedelta(hours=1)
    runner_a = service.make_runner(99001, t0)
    runner_b = service.make_runner(99001, t0)
    assert runner_a.deps.skew_seconds == 0.123
    assert runner_b.deps.skew_seconds == 0.123
    assert len(calls) == 2


def test_make_runner_skew_defaults_to_zero_without_provider() -> None:
    """When no provider is supplied, skew_seconds stays at 0.0."""
    service = SignupService(
        lessons_client=Mock(spec=LessonsClient),
        enrollment_client=Mock(spec=EnrollmentClient),
        refresh_token_fn=lambda: None,
    )
    t0 = datetime.now(timezone.utc) + timedelta(hours=1)
    runner = service.make_runner(99002, t0)
    assert runner.deps.skew_seconds == 0.0


def test_make_runner_swallows_skew_provider_exceptions() -> None:
    """A failing provider must not break runner construction; fall back to 0."""
    service = SignupService(
        lessons_client=Mock(spec=LessonsClient),
        enrollment_client=Mock(spec=EnrollmentClient),
        refresh_token_fn=lambda: None,
        skew_provider=lambda: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    t0 = datetime.now(timezone.utc) + timedelta(hours=1)
    runner = service.make_runner(99003, t0)
    assert runner.deps.skew_seconds == 0.0
