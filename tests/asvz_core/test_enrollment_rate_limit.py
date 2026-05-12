# ============================================================
# File:        tests/asvz_core/test_enrollment_rate_limit.py
# Version:     0.1.0
# Description: Coverage for HTTP 429 classification and retry_after parsing.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from unittest.mock import Mock

from asvz_core.api.client import ApiClient
from asvz_core.api.enrollment import (
    EnrollmentClient,
    EnrollmentStatus,
    parse_retry_after,
)


def _fake_api(status_code: int, text: str = "", headers=None) -> Mock:
    response = Mock()
    response.status_code = status_code
    response.text = text
    response.headers = headers or {}
    api = Mock(spec=ApiClient)
    api.post.return_value = response
    api.delete.return_value = response
    return api


# -------- parse_retry_after ------------------------------------------------


def test_parse_retry_after_from_body_seconds():
    """ASVZ writes the retry seconds into the body literally as '10'."""
    assert parse_retry_after("10", None) == 10.0


def test_parse_retry_after_prefers_header():
    """Header beats body when both present."""
    assert parse_retry_after("10", "30") == 30.0


def test_parse_retry_after_extracts_digits_from_text():
    """Tolerates wrapped numbers in body text."""
    assert parse_retry_after("Retry after 7 seconds", None) == 7.0


def test_parse_retry_after_caps_at_60():
    """Safety cap so a malicious 9999s doesn't lock us out for hours."""
    assert parse_retry_after("9999", None) == 60.0


def test_parse_retry_after_default_when_no_signal():
    """No body, no header -> sensible default of ~11s."""
    assert parse_retry_after("", None) == 11.0
    assert parse_retry_after(None, None) == 11.0


# -------- EnrollmentClient 429 classification ------------------------------


def test_enroll_429_with_body_seconds_classified_as_rate_limited():
    api = _fake_api(429, text="10")
    res = EnrollmentClient(api).enroll(731793)
    assert res.status is EnrollmentStatus.RATE_LIMITED
    assert res.http_status == 429
    assert res.retry_after == 10.0


def test_enroll_429_with_retry_after_header():
    api = _fake_api(429, text="", headers={"Retry-After": "20"})
    res = EnrollmentClient(api).enroll(731793)
    assert res.status is EnrollmentStatus.RATE_LIMITED
    assert res.retry_after == 20.0


def test_cancel_429_classified_as_rate_limited():
    api = _fake_api(429, text="10")
    res = EnrollmentClient(api).cancel(731793)
    assert res.status is EnrollmentStatus.RATE_LIMITED
    assert res.retry_after == 10.0


# -------- EnrollmentClient 422 NOT_YET via Anmeldebeginn body --------------


def test_enroll_422_anmeldebeginn_zukunft_is_not_yet():
    """The exact wording ASVZ returns pre-T0."""
    api = _fake_api(422, text='{"errorStatus":"ValidationFailure","errors":[{"message":"Der Anmeldebeginn liegt in der Zukunft."}]}')
    res = EnrollmentClient(api).enroll(731793)
    assert res.status is EnrollmentStatus.NOT_YET


def test_enroll_422_ausgebucht_is_full():
    """The exact wording ASVZ returns when the lesson is full."""
    api = _fake_api(422, text='{"errors":[{"message":"Das Angebot ist schon ausgebucht."}]}')
    res = EnrollmentClient(api).enroll(731793)
    assert res.status is EnrollmentStatus.FULL


# -------- EnrollmentClient 200 path (some endpoints return 200 not 201) -----


def test_enroll_200_classified_as_success_with_place_number():
    response = Mock()
    response.status_code = 200
    response.text = '{"placeNumber": 7}'
    response.headers = {}
    response.json = lambda: {"placeNumber": 7}
    api = Mock(spec=ApiClient)
    api.post.return_value = response
    res = EnrollmentClient(api).enroll(731793)
    assert res.status is EnrollmentStatus.SUCCESS
    assert res.http_status == 200
    assert res.place_number == 7
