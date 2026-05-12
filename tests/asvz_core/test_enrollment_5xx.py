# ============================================================
# File:        tests/asvz_core/test_enrollment_5xx.py
# Version:     0.1.0
# Description: 5xx classification, body inspection, and warn-logging contract.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
from unittest.mock import Mock

from asvz_core.api.client import ApiClient
from asvz_core.api.enrollment import (
    EnrollmentClient,
    EnrollmentStatus,
)


def _fake_api(status_code: int, text: str = "") -> Mock:
    """Return an ApiClient mock whose .post returns a canned response."""
    response = Mock()
    response.status_code = status_code
    response.text = text
    api = Mock(spec=ApiClient)
    api.post.return_value = response
    api.delete.return_value = response
    return api


def test_enrollment_500_classified_as_retryable():
    api = _fake_api(500, "")
    client = EnrollmentClient(api)
    result = client.enroll(731793)
    assert result.status is EnrollmentStatus.RETRYABLE_ERROR
    assert result.http_status == 500


def test_enrollment_502_classified_as_retryable():
    api = _fake_api(502, "Bad Gateway")
    client = EnrollmentClient(api)
    result = client.enroll(731793)
    assert result.status is EnrollmentStatus.RETRYABLE_ERROR
    assert result.http_status == 502


def test_enrollment_5xx_with_voll_body_classified_as_full():
    api = _fake_api(500, "Die Lektion ist voll.")
    client = EnrollmentClient(api)
    result = client.enroll(731793)
    assert result.status is EnrollmentStatus.FULL
    assert result.http_status == 500


def test_enrollment_5xx_with_bereits_body_classified_as_already_enrolled():
    api = _fake_api(500, "Du bist bereits angemeldet.")
    client = EnrollmentClient(api)
    result = client.enroll(731793)
    assert result.status is EnrollmentStatus.ALREADY_ENROLLED


def test_enrollment_logs_warning_on_unknown_status(caplog):
    api = _fake_api(418, "I am a teapot")
    client = EnrollmentClient(api)
    with caplog.at_level(logging.WARNING, logger="asvz_core.api.enrollment"):
        result = client.enroll(731793)
    assert result.status is EnrollmentStatus.ERROR
    assert result.http_status == 418
    assert any(
        "418" in rec.getMessage() and "unexpected" in rec.getMessage()
        for rec in caplog.records
    )


def test_enrollment_logs_warning_on_5xx(caplog):
    api = _fake_api(503, "")
    client = EnrollmentClient(api)
    with caplog.at_level(logging.WARNING, logger="asvz_core.api.enrollment"):
        client.enroll(731793)
    assert any(
        "503" in rec.getMessage() and "RETRYABLE" in rec.getMessage()
        for rec in caplog.records
    )


def test_enrollment_logs_422_body(caplog):
    api = _fake_api(422, "Anmeldung noch nicht moeglich")
    client = EnrollmentClient(api)
    with caplog.at_level(logging.WARNING, logger="asvz_core.api.enrollment"):
        result = client.enroll(731793)
    assert result.status is EnrollmentStatus.NOT_YET
    assert any(
        "noch nicht" in rec.getMessage() for rec in caplog.records
    )
