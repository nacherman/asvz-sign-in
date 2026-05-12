# ============================================================
# File:        src/asvz_core/services/signup_service.py
# Version:     0.5.0
# Description: Sign-me-up-now facade orchestrating auth + api.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Callable

from asvz_core.api.enrollment import EnrollmentClient, EnrollmentResult, EnrollmentStatus
from asvz_core.api.lessons import LessonsClient
from asvz_core.config import Defaults
from asvz_core.models.attempt import Attempt, AttemptOutcome
from asvz_core.scheduler.engine import SignupScheduler
from asvz_core.scheduler.worker import RunnerDeps, SignupOutcome, SignupRunner
from asvz_core.storage.repos.attempts_repo import AttemptsRepo
from asvz_core.storage.repos.lessons_repo import LessonsRepo

log = logging.getLogger(__name__)


class SignupService:
    """High-level entry point used by the UI and the scheduler."""

    def __init__(
        self,
        lessons_client: LessonsClient | None = None,
        enrollment_client: EnrollmentClient | None = None,
        refresh_token_fn: Callable[[], None] | None = None,
        scheduler: SignupScheduler | None = None,
        attempts_repo: AttemptsRepo | None = None,
        defaults: Defaults | None = None,
        skew_provider: Callable[[], float] | None = None,
        lessons_repo: LessonsRepo | None = None,
    ) -> None:
        self._lessons = lessons_client
        self._enrollment = enrollment_client
        self._refresh = refresh_token_fn or (lambda: None)
        self._scheduler = scheduler
        self._attempts = attempts_repo
        self._defaults = defaults or Defaults()
        self._skew_provider = skew_provider
        self._lessons_repo = lessons_repo

    def sign_up_now(self, lesson_id: int) -> EnrollmentResult:
        """One-shot enroll attempt. Returns EnrollmentResult."""
        if self._enrollment is None:
            log.warning("enrollment client not wired")
            return EnrollmentResult(EnrollmentStatus.ERROR, 0, message="not wired")
        result = self._enrollment.enroll(lesson_id)
        self._record(lesson_id, result)
        self._maybe_mark_enrolled(lesson_id, result.status)
        return result

    def cancel(self, lesson_id: int) -> EnrollmentResult:
        if self._enrollment is None:
            log.warning("enrollment client not wired")
            return EnrollmentResult(EnrollmentStatus.ERROR, 0, message="not wired")
        return self._enrollment.cancel(lesson_id)

    def schedule_auto_signup(self, lesson_id: int, t0: datetime) -> None:
        if self._scheduler is None:
            log.warning("scheduler not wired")
            return
        self._scheduler.add(lesson_id, t0)

    def make_runner(self, lesson_id: int, t0: datetime) -> SignupRunner:
        """Used as the runner_factory for SignupScheduler.

        Re-measures clock skew on every invocation (if a provider was
        supplied) so the runner uses a fresh estimate rather than the
        one captured at app startup. Provider exceptions are swallowed
        and treated as `skew=0.0` so a probe failure can never block a
        scheduled run.
        """
        skew = 0.0
        if self._skew_provider is not None:
            try:
                skew = float(self._skew_provider())
            except Exception:
                log.exception("skew_provider raised; using skew=0.0")
                skew = 0.0
        deps = RunnerDeps(
            lessons=self._lessons,
            enrollment=self._enrollment,
            refresh_token=self._refresh,
            defaults=self._defaults,
            skew_seconds=skew,
        )
        return SignupRunner(lesson_id=lesson_id, t0_utc=t0, deps=deps)

    def run_now_blocking(self, lesson_id: int) -> SignupOutcome:
        """Inline runner against the lesson's enrollmentFrom (test/manual use)."""
        if self._lessons is None:
            return SignupOutcome.ERROR
        lesson = self._lessons.detail(lesson_id)
        runner = self.make_runner(lesson_id, lesson.enrollment_from)
        return runner.run()

    def _maybe_mark_enrolled(self, lesson_id: int, status: EnrollmentStatus) -> None:
        """Persist is_enrolled=True locally if the result is a terminal success.

        Without this, the dashboard calendar keeps showing the green
        "auto-signin armed" chip even after a successful POST, until
        the next 30-min sync round-trips the truth from the server.
        """
        if self._lessons_repo is None:
            return
        if status not in (
            EnrollmentStatus.SUCCESS, EnrollmentStatus.ALREADY_ENROLLED,
        ):
            return
        try:
            self._lessons_repo.mark_enrolled(lesson_id)
        except Exception:
            log.exception("mark_enrolled failed for lesson %s", lesson_id)

    def _record(self, lesson_id: int, result: EnrollmentResult) -> None:
        if self._attempts is None:
            return
        outcome_map = {
            EnrollmentStatus.SUCCESS: AttemptOutcome.SUCCESS,
            EnrollmentStatus.ALREADY_ENROLLED: AttemptOutcome.ALREADY_ENROLLED,
            EnrollmentStatus.NOT_YET: AttemptOutcome.NOT_YET,
            EnrollmentStatus.FULL: AttemptOutcome.FULL,
            EnrollmentStatus.CLOSED: AttemptOutcome.CLOSED,
            EnrollmentStatus.CANCELLED: AttemptOutcome.CANCELLED,
            EnrollmentStatus.RATE_LIMITED: AttemptOutcome.RATE_LIMITED,
            EnrollmentStatus.RETRYABLE_ERROR: AttemptOutcome.RETRYABLE_ERROR,
            EnrollmentStatus.UNAUTHORIZED: AttemptOutcome.AUTH_REFRESH_FAILED,
            EnrollmentStatus.NOT_ELIGIBLE: AttemptOutcome.NOT_ELIGIBLE,
            EnrollmentStatus.ERROR: AttemptOutcome.HTTP_ERROR,
        }
        attempt = Attempt(
            id=None,
            lesson_id=lesson_id,
            fired_at=datetime.now(timezone.utc),
            outcome=outcome_map.get(result.status, AttemptOutcome.HTTP_ERROR),
            http_status=result.http_status,
            response_excerpt=result.message[:500],
            duration_ms=0,
        )
        try:
            self._attempts.append(attempt)
        except Exception:
            log.exception("could not persist attempt for lesson %s", lesson_id)
