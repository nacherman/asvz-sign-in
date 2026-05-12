# ============================================================
# File:        tests/asvz_core/test_scheduler_engine.py
# Version:     0.1.1
# Description: Deterministic tests for the scheduler engine.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import pytest

from asvz_core.config import Defaults
from asvz_core.scheduler.engine import SignupScheduler
from asvz_core.scheduler.worker import SignupOutcome, SignupRunner


def test_scheduler_add_and_start_stop() -> None:
    """Test basic start/stop lifecycle."""
    factory = Mock(return_value=Mock(spec=SignupRunner))
    scheduler = SignupScheduler(factory)

    assert scheduler._thread is None
    scheduler.start()
    assert scheduler._thread is not None

    time.sleep(0.1)
    scheduler.stop()
    assert scheduler._thread is None


def test_scheduler_add_lesson() -> None:
    """Test adding a lesson to the heap."""
    factory = Mock(return_value=Mock(spec=SignupRunner))
    scheduler = SignupScheduler(factory)

    t0 = datetime.now(tz=timezone.utc) + timedelta(seconds=10)
    lesson_id = 123

    scheduler.add(lesson_id, t0)

    with scheduler._lock:
        assert len(scheduler._heap) == 1
        start_time, lid, t0_stored = scheduler._heap[0]
        assert lid == lesson_id
        assert t0_stored == t0
        assert start_time == t0 - timedelta(
            seconds=scheduler._defaults.preheat_lead_seconds
        )


def test_scheduler_respects_max_concurrent() -> None:
    """Test that max_concurrent_runners is respected."""
    defaults = Defaults(max_concurrent_runners=2)

    def make_slow_runner(lesson_id: int) -> SignupRunner:
        runner = Mock(spec=SignupRunner)
        runner.lesson_id = lesson_id

        def run_slowly() -> SignupOutcome:
            time.sleep(0.5)
            return SignupOutcome.SUCCESS

        runner.run = run_slowly
        return runner

    scheduler = SignupScheduler(make_slow_runner, defaults)
    scheduler.start()

    now = datetime.now(tz=timezone.utc)
    for i in range(3):
        scheduler.add(100 + i, now + timedelta(seconds=0.1))

    time.sleep(0.3)

    with scheduler._lock:
        active_count = len(scheduler._active)
    assert active_count <= defaults.max_concurrent_runners

    scheduler.stop()


def test_scheduler_heap_ordering() -> None:
    """Test that the heap pops tasks in start-time order even when added out of order."""
    import heapq

    factory = Mock(return_value=Mock(spec=SignupRunner))
    scheduler = SignupScheduler(factory)

    base = datetime.now(tz=timezone.utc)
    # Add 5 lessons in reverse t0 order so insertion order != desired pop order.
    add_order = []
    for i in range(5):
        t0 = base + timedelta(seconds=10 - i)
        scheduler.add(100 + i, t0)
        add_order.append((100 + i, t0))

    # Reverse the input order so the earliest t0 was added LAST.
    assert add_order[0][1] > add_order[-1][1]

    # Pop everything from the heap; popped order must be by start_at ascending.
    popped_times = []
    popped_ids = []
    with scheduler._lock:
        while scheduler._heap:
            start_at, lid, _t0 = heapq.heappop(scheduler._heap)
            popped_times.append(start_at)
            popped_ids.append(lid)

    assert popped_times == sorted(popped_times)
    # And specifically, lesson 104 (added last, earliest t0) pops first.
    assert popped_ids[0] == 104
    assert popped_ids[-1] == 100
