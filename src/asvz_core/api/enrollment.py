# ============================================================
# File:        src/asvz_core/api/enrollment.py
# Version:     0.6.0
# Description: Enroll/cancel wrappers; full 422/429/5xx classifier with retry hints.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from enum import Enum

from asvz_core.api.client import ApiClient

log = logging.getLogger(__name__)


class EnrollmentStatus(str, Enum):
    SUCCESS = "success"
    NOT_YET = "not_yet"
    FULL = "full"
    CLOSED = "closed"
    CANCELLED = "cancelled"
    ALREADY_ENROLLED = "already_enrolled"
    UNAUTHORIZED = "unauthorized"
    RATE_LIMITED = "rate_limited"
    RETRYABLE_ERROR = "retryable_error"
    NOT_ELIGIBLE = "not_eligible"  # 422 permission/role failure — terminal
    ERROR = "error"


@dataclass
class EnrollmentResult:
    status: EnrollmentStatus
    http_status: int
    place_number: int | None = None
    message: str = ""
    retry_after: float = 0.0


_DEFAULT_RATE_LIMIT_COOLDOWN = 11.0


def classify_body(body_text: str) -> EnrollmentStatus | None:
    """Inspect a response body for known German/English keywords.

    Returns a terminal EnrollmentStatus when the body is unambiguous,
    or None when the body adds no new information.
    """
    t = (body_text or "").lower()
    if "bereits" in t or "already" in t and "enrolled" in t:
        return EnrollmentStatus.ALREADY_ENROLLED
    if "ausgebucht" in t or "voll" in t or "full" in t:
        return EnrollmentStatus.FULL
    if (
        "anmeldebeginn" in t
        or "noch nicht" in t
        or "zukunft" in t
        or "not yet" in t
        or "not_yet" in t
    ):
        return EnrollmentStatus.NOT_YET
    if "nicht mehr" in t or "vorbei" in t or "closed" in t or "expired" in t:
        return EnrollmentStatus.CLOSED
    if "abgesagt" in t or ("cancel" in t and "lation" not in t):
        return EnrollmentStatus.CANCELLED
    # Permission/eligibility-style messages: e.g. "Dieses Angebot ist
    # exklusiv Teilnehmenden der Seniorenuniversität UZH vorbehalten."
    # or "nur für Mitglieder", or English equivalents. These are
    # terminal for this user — no amount of retry helps.
    if (
        "exklusiv" in t
        or "vorbehalten" in t
        or "nur für mitglied" in t
        or "members only" in t
        or "exclusive" in t and "members" in t
        or "berechtigt" in t and "nicht" in t
    ):
        return EnrollmentStatus.NOT_ELIGIBLE
    return None


def classify_422(body_text: str) -> EnrollmentStatus:
    """Map a 422 response body to a status.

    Default for unrecognised 422s: ``NOT_ELIGIBLE`` (terminal). ASVZ
    uses 422 + ``errorStatus: ValidationFailure`` for a wide range of
    permanent permission failures (role-restricted lesson, missing
    membership, etc.); the previous default of ``ERROR`` made the
    runner retry forever and hammer the API. NOT_YET / FULL / CLOSED /
    CANCELLED still trump this default when their keywords appear.

    A genuine transient 422 we'd want to retry would have to look
    unlike any of those keywords — that hasn't been seen in 5+ months
    of empirical traffic.
    """
    classified = classify_body(body_text)
    if classified is not None:
        return classified
    if (body_text or "").lower().find("validationfailure") >= 0:
        return EnrollmentStatus.NOT_ELIGIBLE
    return EnrollmentStatus.NOT_ELIGIBLE  # safe default for any other 422 body


def parse_retry_after(body_text: str, header_value: str | None) -> float:
    """Parse a 429 retry-after hint. ASVZ puts seconds in the body
    (literal '10') with no header; we tolerate both."""
    candidates = []
    if header_value:
        candidates.append(header_value)
    if body_text:
        candidates.append(body_text)
    for raw in candidates:
        m = re.search(r"\d+", raw or "")
        if m:
            try:
                value = float(m.group(0))
                if value > 0:
                    return min(value, 60.0)  # safety cap
            except ValueError:
                continue
    return _DEFAULT_RATE_LIMIT_COOLDOWN


class EnrollmentClient:
    """POST /Lessons/{id}/Enrollment, DELETE for cancel."""

    def __init__(self, api: ApiClient) -> None:
        self._api = api

    def enroll(self, lesson_id: int) -> EnrollmentResult:
        try:
            r = self._api.post(f"/Lessons/{lesson_id}/Enrollment")
        except Exception as exc:
            log.exception("enroll request failed")
            return EnrollmentResult(EnrollmentStatus.ERROR, 0, message=str(exc))

        if r.status_code in (200, 201):
            try:
                body = r.json()
                place = body.get("placeNumber") if isinstance(body, dict) else None
            except ValueError:
                place = None
            return EnrollmentResult(
                EnrollmentStatus.SUCCESS, r.status_code, place_number=place
            )
        if r.status_code == 401:
            return EnrollmentResult(
                EnrollmentStatus.UNAUTHORIZED, 401, message=r.text[:200]
            )
        if r.status_code == 422:
            status = classify_422(r.text)
            log.warning(
                "enroll lesson_id=%s -> 422 (%s) body=%r",
                lesson_id, status.value, r.text[:120],
            )
            return EnrollmentResult(status, 422, message=r.text[:200])
        if r.status_code == 429:
            retry = parse_retry_after(r.text, r.headers.get("Retry-After"))
            log.warning(
                "rate-limited on enroll lesson_id=%s retry_after=%.1fs body=%r",
                lesson_id, retry, r.text[:80],
            )
            return EnrollmentResult(
                EnrollmentStatus.RATE_LIMITED,
                429,
                message=r.text[:200],
                retry_after=retry,
            )
        if 500 <= r.status_code < 600:
            # Sometimes the server wraps a 422-style failure in a 5xx body.
            body_status = classify_body(r.text)
            if body_status is not None and body_status not in (
                EnrollmentStatus.ERROR, EnrollmentStatus.RETRYABLE_ERROR
            ):
                log.warning(
                    "enroll lesson_id=%s -> %d but body says %s; reclassified",
                    lesson_id, r.status_code, body_status.value,
                )
                return EnrollmentResult(body_status, r.status_code, message=r.text[:200])
            log.warning(
                "enroll lesson_id=%s -> %d RETRYABLE body=%r",
                lesson_id, r.status_code, r.text[:120],
            )
            return EnrollmentResult(
                EnrollmentStatus.RETRYABLE_ERROR,
                r.status_code,
                message=r.text[:200],
            )
        log.warning(
            "enroll lesson_id=%s -> %d unexpected body=%r",
            lesson_id, r.status_code, r.text[:120],
        )
        return EnrollmentResult(
            EnrollmentStatus.ERROR, r.status_code, message=r.text[:200]
        )

    def cancel(self, lesson_id: int) -> EnrollmentResult:
        try:
            r = self._api.delete(f"/Lessons/{lesson_id}/Enrollment")
        except Exception as exc:
            log.exception("cancel request failed")
            return EnrollmentResult(EnrollmentStatus.ERROR, 0, message=str(exc))
        if r.status_code in (200, 204):
            return EnrollmentResult(EnrollmentStatus.SUCCESS, r.status_code)
        if r.status_code == 401:
            return EnrollmentResult(
                EnrollmentStatus.UNAUTHORIZED, 401, message=r.text[:200]
            )
        if r.status_code == 429:
            retry = parse_retry_after(r.text, r.headers.get("Retry-After"))
            return EnrollmentResult(
                EnrollmentStatus.RATE_LIMITED,
                429,
                message=r.text[:200],
                retry_after=retry,
            )
        return EnrollmentResult(
            EnrollmentStatus.ERROR, r.status_code, message=r.text[:200]
        )
