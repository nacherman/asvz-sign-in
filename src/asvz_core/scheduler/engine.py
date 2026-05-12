# ============================================================
# File:        src/asvz_core/scheduler/engine.py
# Version:     0.2.0
# Description: Schedules SignupRunners; starts each at preheat time.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import heapq
import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Callable

from asvz_core.config import Defaults
from asvz_core.scheduler.worker import SignupOutcome, SignupRunner

log = logging.getLogger(__name__)


class SignupScheduler:
    """Heap of pending runners keyed by start time (T0 - preheat_lead)."""

    def __init__(self, runner_factory, on_finished=None, defaults=None):
        self._defaults = defaults or Defaults()
        self._make_runner = runner_factory
        self._on_finished = on_finished
        self._heap = []
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = None
        self._active = {}

    def add(self, lesson_id, t0):
        """Schedule a runner to start at t0 - preheat_lead."""
        start = t0 - timedelta(seconds=self._defaults.preheat_lead_seconds)
        with self._lock:
            heapq.heappush(self._heap, (start, lesson_id, t0))
        self._wake.set()

    def start(self):
        if self._thread:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="signup-scheduler", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _loop(self):
        while not self._stop.is_set():
            with self._lock:
                head = self._heap[0] if self._heap else None
            if head is None:
                self._wake.wait(timeout=5.0)
                self._wake.clear()
                continue
            start_at, _lid, _t0 = head
            now = datetime.now(timezone.utc)
            if start_at > now:
                self._wake.wait(timeout=min((start_at - now).total_seconds(), 5.0))
                self._wake.clear()
                continue
            with self._lock:
                start_at, lesson_id, t0 = heapq.heappop(self._heap)
            if len(self._active) >= self._defaults.max_concurrent_runners:
                with self._lock:
                    heapq.heappush(self._heap, (start_at, lesson_id, t0))
                self._wake.wait(timeout=0.5)
                self._wake.clear()
                continue
            t = threading.Thread(
                target=self._run_and_callback,
                args=(lesson_id, t0),
                name=f"signup-runner-{lesson_id}",
                daemon=True,
            )
            self._active[lesson_id] = t
            t.start()

    def _run_and_callback(self, lesson_id, t0):
        try:
            runner = self._make_runner(lesson_id, t0)
            outcome = runner.run()
        except Exception:
            log.exception("runner crashed for lesson %s", lesson_id)
            outcome = SignupOutcome.ERROR
        finally:
            self._active.pop(lesson_id, None)
            self._wake.set()
        if self._on_finished is not None:
            try:
                self._on_finished(lesson_id, outcome)
            except Exception:
                log.exception("on_finished callback failed")
