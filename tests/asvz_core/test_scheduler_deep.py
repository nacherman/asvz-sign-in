# ============================================================
# File:        tests/asvz_core/test_scheduler_deep.py
# Version:     0.1.0
# Description: Corner-case tests for SignupRunner + SignupScheduler.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import heapq
import threading
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

from asvz_core.api.enrollment import (
    EnrollmentClient, EnrollmentResult, EnrollmentStatus,
)
from asvz_core.api.lessons import LessonsClient
from asvz_core.config import Defaults
from asvz_core.models.lesson import Lesson
from asvz_core.scheduler.engine import SignupScheduler
from asvz_core.scheduler.worker import RunnerDeps, SignupOutcome, SignupRunner


def _lesson(t0: datetime, *, cancelled: bool = False) -> Lesson:
    return Lesson(
        id=123, title="T", sport_id=1, sport_name="V",
        facility_id=2, facility_name="P",
        start_at=t0 + timedelta(hours=1), end_at=t0 + timedelta(hours=2),
        enrollment_from=t0, enrollment_until=t0 + timedelta(hours=3),
        cancelled=cancelled,
    )


def _deps(window: float = 2.0) -> RunnerDeps:
    return RunnerDeps(
        lessons=Mock(spec=LessonsClient),
        enrollment=Mock(spec=EnrollmentClient),
        refresh_token=Mock(),
        defaults=Defaults(
            poll_period_seconds=0.01, poll_window_seconds=window,
            preheat_lead_seconds=60,
        ),
    )


_OK = EnrollmentResult(EnrollmentStatus.SUCCESS, 201, place_number=1)
_FULL = EnrollmentResult(EnrollmentStatus.FULL, 422)
_NOT_YET = EnrollmentResult(EnrollmentStatus.NOT_YET, 422)
_UNAUTH = EnrollmentResult(EnrollmentStatus.UNAUTHORIZED, 401)

def _past() -> datetime:
    return datetime.now(timezone.utc) - timedelta(seconds=1)

def _run(deps: RunnerDeps, t0: datetime) -> SignupOutcome:
    return SignupRunner(lesson_id=123, t0_utc=t0, deps=deps).run()


# --- Worker corner cases ---------------------------------------------------


def test_runner_t0_in_past_fires_immediately() -> None:
    deps = _deps()
    t0 = datetime.now(timezone.utc) - timedelta(seconds=5)
    deps.lessons.detail.return_value = _lesson(t0)
    deps.enrollment.enroll.return_value = _OK

    started = time.monotonic()
    outcome = _run(deps, t0)
    elapsed = time.monotonic() - started

    assert outcome == SignupOutcome.SUCCESS
    assert elapsed < 1.0, f"runner waited too long: {elapsed:.3f}s"
    deps.enrollment.enroll.assert_called_once_with(123)


def test_runner_cancelled_does_not_call_enroll() -> None:
    deps = _deps()
    t0 = _past()
    deps.lessons.detail.return_value = _lesson(t0, cancelled=True)
    assert _run(deps, t0) == SignupOutcome.CANCELLED
    deps.enrollment.enroll.assert_not_called()


def test_runner_full_then_success() -> None:
    deps = _deps()
    t0 = _past()
    deps.lessons.detail.return_value = _lesson(t0)
    deps.enrollment.enroll.side_effect = [_FULL, _FULL, _FULL, _OK]
    assert _run(deps, t0) == SignupOutcome.SUCCESS
    assert deps.enrollment.enroll.call_count == 4


def test_runner_not_yet_then_success() -> None:
    deps = _deps()
    t0 = _past()
    deps.lessons.detail.return_value = _lesson(t0)
    deps.enrollment.enroll.side_effect = [_NOT_YET, _NOT_YET, _OK]
    assert _run(deps, t0) == SignupOutcome.SUCCESS
    assert deps.enrollment.enroll.call_count == 3


def test_runner_unauthorized_twice_returns_auth_failed() -> None:
    deps = _deps()
    t0 = _past()
    deps.lessons.detail.return_value = _lesson(t0)
    deps.enrollment.enroll.return_value = _UNAUTH

    started = time.monotonic()
    outcome = _run(deps, t0)
    elapsed = time.monotonic() - started

    assert outcome == SignupOutcome.AUTH_FAILED
    assert deps.refresh_token.call_count == 1
    assert deps.enrollment.enroll.call_count == 2
    assert elapsed < 1.5


def test_runner_detail_error_swallowed_then_success() -> None:
    deps = _deps()
    t0 = _past()
    # 3 calls for the initial fetch-with-retry, then 1 more for the
    # pre-T0 connection pre-warm. The pre-warm raising is logged and
    # swallowed; the actual POST still goes out.
    deps.lessons.detail.side_effect = [
        ConnectionError("boom"), OSError("flaky"), _lesson(t0),
        _lesson(t0),
    ]
    deps.enrollment.enroll.return_value = _OK
    assert _run(deps, t0) == SignupOutcome.SUCCESS
    assert deps.lessons.detail.call_count == 4
    deps.enrollment.enroll.assert_called_once_with(123)


# --- Engine corner cases ---------------------------------------------------


def _quick_factory(outcome: SignupOutcome = SignupOutcome.SUCCESS):
    def factory(lesson_id, t0):
        r = Mock(spec=SignupRunner); r.run = lambda: outcome; return r
    return factory

def _blocking_factory(release: threading.Event):
    def factory(lesson_id, t0):
        r = Mock(spec=SignupRunner)
        r.run = lambda: release.wait(timeout=10.0) or SignupOutcome.SUCCESS
        return r
    return factory


def test_engine_add_then_start_invokes_on_finished() -> None:
    finished: list[tuple[int, SignupOutcome]] = []
    done = threading.Event()

    def cb(lid, outcome):
        finished.append((lid, outcome))
        done.set()

    sched = SignupScheduler(
        _quick_factory(), on_finished=cb,
        defaults=Defaults(preheat_lead_seconds=0),
    )
    sched.add(42, datetime.now(timezone.utc))
    sched.start()
    try:
        assert done.wait(timeout=2.0), "on_finished was not called"
    finally:
        sched.stop()

    assert finished == [(42, SignupOutcome.SUCCESS)]


def test_engine_max_concurrent_two_with_ten_runners() -> None:
    defaults = Defaults(max_concurrent_runners=2, preheat_lead_seconds=0)
    release = threading.Event()
    state = {"peak": 0, "fin": 0}
    fin_lock = threading.Lock()
    all_done = threading.Event()
    total = 10

    def cb(lid, outcome):
        with fin_lock:
            state["fin"] += 1
            if state["fin"] >= total:
                all_done.set()

    sched = SignupScheduler(
        _blocking_factory(release), on_finished=cb, defaults=defaults,
    )
    sched.start()
    try:
        now = datetime.now(timezone.utc)
        for i in range(total):
            sched.add(1000 + i, now)

        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline:
            with sched._lock:
                size = len(sched._active)
            if size > state["peak"]:
                state["peak"] = size
            time.sleep(0.01)

        assert state["peak"] <= defaults.max_concurrent_runners
        assert state["peak"] >= 1, "no runners ever became active"

        release.set()
        assert all_done.wait(timeout=5.0), "runners never drained"
    finally:
        release.set()
        sched.stop()


def test_engine_stop_while_runners_active_joins_promptly() -> None:
    release = threading.Event()
    sched = SignupScheduler(
        _blocking_factory(release),
        defaults=Defaults(max_concurrent_runners=4, preheat_lead_seconds=0),
    )
    sched.start()
    loop_thread = sched._thread
    assert loop_thread is not None

    now = datetime.now(timezone.utc)
    for i in range(3):
        sched.add(2000 + i, now)
    time.sleep(0.2)

    started = time.monotonic()
    sched.stop()
    elapsed = time.monotonic() - started
    release.set()

    assert elapsed < 3.0, f"stop() took too long: {elapsed:.3f}s"
    assert sched._thread is None
    assert not loop_thread.is_alive(), "loop thread did not exit"


def test_engine_heap_ordering_mixed_start_times() -> None:
    sched = SignupScheduler(_quick_factory())
    base = datetime.now(timezone.utc) + timedelta(days=1)
    for lid, off in [(501, 300), (502, 100), (503, 500), (504, 50), (505, 200)]:
        sched.add(lid, base + timedelta(seconds=off))

    popped: list[int] = []
    with sched._lock:
        while sched._heap:
            _s, lid, _t0 = heapq.heappop(sched._heap)
            popped.append(lid)

    assert popped == [504, 502, 505, 501, 503]
