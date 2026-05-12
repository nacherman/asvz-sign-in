# ============================================================
# File:        src/asvz_core/scheduler/worker.py
# Version:     0.6.0
# Description: Fire-at-T0 enrollment runner; auth-streak-aware retry policy.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Callable

from asvz_core.api.enrollment import EnrollmentClient, EnrollmentStatus
from asvz_core.api.lessons import LessonsClient
from asvz_core.config import Defaults

log = logging.getLogger(__name__)

_DETAIL_RETRY_LIMIT = 5
_DETAIL_RETRY_SLEEP_SECONDS = 0.05
# How long before T0 to issue the connection pre-warm GET. Must be small
# enough that ASVZ's keep-alive window (server-side close ~90 s idle)
# hasn't expired by fire time, but large enough that the pre-warm
# completes before fire (worst-case ~600 ms cold). 1.0 s is a safe middle.
_PREWARM_LEAD_SECONDS = 1.0


class SignupOutcome(str, Enum):
    SUCCESS = "success"
    FULL = "full"
    CLOSED = "closed"
    CANCELLED = "cancelled"
    NOT_ELIGIBLE = "not_eligible"  # 422 permission failure (terminal)
    TIMEOUT = "timeout"
    AUTH_FAILED = "auth_failed"
    ERROR = "error"


@dataclass
class RunnerDeps:
    """Dependencies for a SignupRunner; injected for testability.

    skew_seconds: server-clock-vs-local-clock offset measured by the
    caller (positive = server is ahead). The runner sleeps until
    t0_utc - skew_seconds on the local clock, so the POST hits at
    server-time T0. Default 0 = no skew correction (test-mode).
    """

    lessons: LessonsClient
    enrollment: EnrollmentClient
    refresh_token: Callable[[], None]
    defaults: Defaults
    skew_seconds: float = 0.0


def current_poll_period(
    now_utc: datetime, t0_utc: datetime, defaults: Defaults
) -> float:
    """Backward-compat helper: the legacy three-tier window selector.

    Retained because tests and callers still reference it; the new
    fire-at-T0 SignupRunner does not use it.
    """
    delta = (now_utc - t0_utc).total_seconds()
    if (
        -defaults.hot_window_pre_seconds
        <= delta
        <= defaults.hot_window_post_seconds
    ):
        return defaults.poll_period_hot_seconds
    if (
        -defaults.critical_window_pre_seconds
        <= delta
        <= defaults.critical_window_post_seconds
    ):
        return defaults.poll_period_critical_seconds
    return defaults.poll_period_seconds


@dataclass
class SignupRunner:
    """Fire-at-T0 enrollment runner for a single lesson.

    Strategy:
      1. Fetch lesson detail once (with transient-error retries).
         Refuse to fire if the lesson is cancelled.
      2. Sleep on the local clock until target = t0_utc - skew_seconds.
      3. Fire POST /Lessons/{id}/Enrollment and classify the response.
         Retry per the policy table in ``EnrollmentStatus``.
      4. Stop on terminal outcomes (SUCCESS/CLOSED/CANCELLED/AUTH_FAILED)
         or when the 5-minute budget expires (TIMEOUT).
    """

    lesson_id: int
    t0_utc: datetime
    deps: RunnerDeps

    def run(self) -> SignupOutcome:
        detail = self._fetch_detail_with_retry()
        if detail is None:
            return SignupOutcome.ERROR
        if detail.cancelled:
            return SignupOutcome.CANCELLED

        self._sleep_until_prewarm()
        self._prewarm_connection()
        self._sleep_until_t0()
        return self._fire_loop()

    # ------------------------------------------------------------------ helpers

    def _fetch_detail_with_retry(self):
        last_exc = None
        for attempt in range(_DETAIL_RETRY_LIMIT):
            try:
                return self.deps.lessons.detail(self.lesson_id)
            except Exception as exc:  # transient: network, 5xx, parse
                last_exc = exc
                log.warning(
                    "detail fetch %d/%d for lesson %s failed: %s",
                    attempt + 1, _DETAIL_RETRY_LIMIT, self.lesson_id, exc,
                )
                time.sleep(_DETAIL_RETRY_SLEEP_SECONDS)
        log.error(
            "giving up on detail fetch for lesson %s after %d retries: %s",
            self.lesson_id, _DETAIL_RETRY_LIMIT, last_exc,
        )
        return None

    def _sleep_until_prewarm(self) -> None:
        """Sleep until ~1 s before T0 so we can pre-warm the TCP+TLS pool.

        Empirically (direct measurement against /Lessons): a warm
        ``requests.Session`` reuses the connection and shaves ~330 ms
        off a cold POST from the laptop, because ASVZ does honour
        keep-alive even though urllib3's default emits ``Connection:
        close`` headers. After 4+ minutes idle the server closes the
        pool, so we re-establish the connection close to fire time.
        """
        target_local = (
            self.t0_utc
            - timedelta(seconds=self.deps.skew_seconds)
            - timedelta(seconds=_PREWARM_LEAD_SECONDS)
        )
        while True:
            now = datetime.now(timezone.utc)
            delta = (target_local - now).total_seconds()
            if delta <= 0.002:
                return
            time.sleep(min(0.5, delta))

    def _prewarm_connection(self) -> None:
        """Cheap GET so the TCP+TLS handshake is paid before T0, not after.

        Reuses the same ``ApiClient`` (and therefore the same
        ``requests.Session``) the enroll POST will use, so the pool
        connection stays hot through the remaining < 1 s window.
        Failures are logged but ignored — the worst case is we pay
        cold-handshake on fire, which is the pre-fix status quo.
        """
        try:
            self.deps.lessons.detail(self.lesson_id)
        except Exception:
            log.warning("prewarm GET failed; falling back to cold fire", exc_info=True)

    def _sleep_until_t0(self) -> None:
        target_local = self.t0_utc - timedelta(seconds=self.deps.skew_seconds)
        while True:
            now = datetime.now(timezone.utc)
            delta = (target_local - now).total_seconds()
            if delta <= 0.002:
                return
            time.sleep(min(0.5, delta))

    def _fire_loop(self) -> SignupOutcome:
        anchor = max(datetime.now(timezone.utc), self.t0_utc)
        deadline = anchor + timedelta(seconds=self.deps.defaults.poll_window_seconds)

        auth_streak = 0
        refresh_count = 0
        attempts = 0

        while datetime.now(timezone.utc) < deadline:
            attempts += 1
            try:
                result = self.deps.enrollment.enroll(self.lesson_id)
            except Exception as exc:
                log.warning("enroll attempt %d transport error: %s", attempts, exc)
                time.sleep(self.deps.defaults.generic_error_sleep_seconds)
                continue

            self._maybe_log(attempts, result)

            if result.status != EnrollmentStatus.RETRYABLE_ERROR:
                auth_streak = 0

            if result.status == EnrollmentStatus.SUCCESS:
                return SignupOutcome.SUCCESS
            if result.status == EnrollmentStatus.ALREADY_ENROLLED:
                return SignupOutcome.SUCCESS
            if result.status == EnrollmentStatus.CLOSED:
                return SignupOutcome.CLOSED
            if result.status == EnrollmentStatus.CANCELLED:
                return SignupOutcome.CANCELLED
            if result.status == EnrollmentStatus.NOT_ELIGIBLE:
                # Permanent permission rejection (e.g. "lesson restricted
                # to Seniorenuniversität members"). No amount of retry
                # will help; surface as a terminal outcome so the
                # scheduler stops firing and the UI can show why.
                log.warning(
                    "lesson %s: not eligible (terminal); message=%r",
                    self.lesson_id, result.message[:140],
                )
                return SignupOutcome.NOT_ELIGIBLE

            if result.status == EnrollmentStatus.UNAUTHORIZED:
                if not self._try_refresh(refresh_count):
                    return SignupOutcome.AUTH_FAILED
                refresh_count += 1
                continue

            if result.status == EnrollmentStatus.RETRYABLE_ERROR:
                auth_streak += 1
                if auth_streak >= self.deps.defaults.auth_failure_streak_threshold:
                    if not self._try_refresh(refresh_count):
                        return SignupOutcome.AUTH_FAILED
                    refresh_count += 1
                    auth_streak = 0
                    continue
                time.sleep(self.deps.defaults.retryable_error_sleep_seconds)
                continue

            if result.status == EnrollmentStatus.RATE_LIMITED:
                cooldown = (
                    result.retry_after
                    or self.deps.defaults.rate_limit_default_cooldown_seconds
                )
                time.sleep(cooldown)
                continue

            if result.status == EnrollmentStatus.NOT_YET:
                time.sleep(self.deps.defaults.not_yet_retry_seconds)
                continue

            if result.status == EnrollmentStatus.FULL:
                # Capacity could free up if someone cancels; keep trying.
                time.sleep(self.deps.defaults.not_yet_retry_seconds)
                continue

            time.sleep(self.deps.defaults.generic_error_sleep_seconds)

        return SignupOutcome.TIMEOUT

    def _try_refresh(self, refresh_count: int) -> bool:
        if refresh_count >= self.deps.defaults.max_auth_refresh_attempts:
            return False
        try:
            self.deps.refresh_token()
            return True
        except Exception:
            log.exception("token refresh failed for lesson %s", self.lesson_id)
            return False

    def _maybe_log(self, attempts: int, result) -> None:
        every = max(1, self.deps.defaults.attempt_log_every)
        if attempts == 1:
            log.info(
                "attempt 1 status=%s http=%d body=%r",
                result.status.value, result.http_status, result.message[:60],
            )
        elif attempts % every == 0:
            log.info(
                "attempt %d last=%d status=%s",
                attempts, result.http_status, result.status.value,
            )
