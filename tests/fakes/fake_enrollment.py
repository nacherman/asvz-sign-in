# ============================================================
# File:        tests/fakes/fake_enrollment.py
# Version:     0.1.0
# Description: Injectable EnrollmentClient stand-in for unit tests; no HTTP.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import threading

from asvz_core.api.enrollment import EnrollmentResult, EnrollmentStatus


class FakeEnrollment:
    """Records enroll/cancel calls and replays canned EnrollmentResults."""

    def __init__(self, default_status: EnrollmentStatus = EnrollmentStatus.SUCCESS) -> None:
        self._default_status = default_status
        self._lock = threading.Lock()
        self.enroll_calls: list[int] = []
        self.cancel_calls: list[int] = []

    def returns(self, status: EnrollmentStatus) -> None:
        self._default_status = status

    def enroll(self, lesson_id: int) -> EnrollmentResult:
        with self._lock:
            self.enroll_calls.append(int(lesson_id))
        if self._default_status == EnrollmentStatus.SUCCESS:
            return EnrollmentResult(EnrollmentStatus.SUCCESS, 201, place_number=1)
        return EnrollmentResult(self._default_status, 422, message="fake")

    def cancel(self, lesson_id: int) -> EnrollmentResult:
        with self._lock:
            self.cancel_calls.append(int(lesson_id))
        return EnrollmentResult(EnrollmentStatus.SUCCESS, 200)
