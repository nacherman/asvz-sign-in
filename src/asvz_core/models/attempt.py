# ============================================================
# File:        src/asvz_core/models/attempt.py
# Version:     0.2.0
# Description: Signup attempt record (audit log entry).
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class AttemptOutcome(str, Enum):
    SUCCESS = "success"
    ALREADY_ENROLLED = "already_enrolled"
    NOT_YET = "not_yet"
    FULL = "full"
    CLOSED = "closed"
    CANCELLED = "cancelled"
    RATE_LIMITED = "rate_limited"
    RETRYABLE_ERROR = "retryable_error"
    NOT_ELIGIBLE = "not_eligible"  # 422 permission failure, terminal
    HTTP_ERROR = "http_error"
    TIMEOUT = "timeout"
    AUTH_REFRESH_FAILED = "auth_refresh_failed"


@dataclass
class Attempt:
    """One HTTP attempt against the enrollment endpoint."""

    id: int | None
    lesson_id: int
    fired_at: datetime
    outcome: AttemptOutcome
    http_status: int | None
    response_excerpt: str
    duration_ms: int
