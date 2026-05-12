# ============================================================
# File:        tests/asvz_core/test_api_robust.py
# Version:     0.1.0
# Description: Robustness tests for asvz_core.api wrappers.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest
import requests

from asvz_core.api.client import ApiClient
from asvz_core.api.enrollment import (
    EnrollmentClient,
    EnrollmentResult,
    EnrollmentStatus,
    classify_422,
)
from asvz_core.api.lessons import LessonsClient
from asvz_core.api.sports import SportsCatalog
from asvz_core.auth.token_store import AuthSession


# ---------- helpers ----------

def _base_lesson_raw(**overrides) -> dict:
    """Minimal lesson body using the modern shape."""
    base = {
        "id": 42,
        "title": "Yoga",
        "sportId": 7,
        "sportName": "Yoga",
        "starts": "2026-05-08T17:00:00Z",
        "ends": "2026-05-08T18:00:00Z",
        "enrollmentFrom": "2026-05-08T15:00:00Z",
        "enrollmentUntil": "2026-05-08T17:00:00Z",
        "facilities": [{"facilityId": 3, "name": "Polyterrasse"}],
        "participantsMax": 20,
        "participantCount": 5,
        "isEnrolled": False,
    }
    base.update(overrides)
    return base


def _mock_response(status_code: int = 200, json_body=None, text: str = "") -> MagicMock:
    resp = MagicMock(spec=requests.Response)
    resp.status_code = status_code
    resp.text = text
    if json_body is _NO_JSON:
        resp.json.side_effect = ValueError("no body")
    else:
        resp.json.return_value = json_body
    if status_code >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(f"{status_code}")
    else:
        resp.raise_for_status.return_value = None
    return resp


_NO_JSON = object()


# ============================================================
# LessonsClient.detail — JSON shape variants
# ============================================================

def test_detail_outer_data_wrapper_present():
    api = MagicMock(spec=ApiClient)
    api.get.return_value = _mock_response(200, {"data": _base_lesson_raw()})
    lessons = LessonsClient(api)
    lesson = lessons.detail(42)
    assert lesson.id == 42
    assert lesson.title == "Yoga"
    assert lesson.facility_name == "Polyterrasse"


def test_detail_outer_wrapper_absent_raw_object():
    api = MagicMock(spec=ApiClient)
    api.get.return_value = _mock_response(200, _base_lesson_raw())
    lesson = LessonsClient(api).detail(42)
    assert lesson.id == 42
    assert lesson.sport_name == "Yoga"


def test_detail_starts_ends_modern_shape():
    raw = _base_lesson_raw()
    lesson = LessonsClient(MagicMock())._parse_lesson(raw)
    assert lesson.start_at.isoformat() == "2026-05-08T17:00:00+00:00"
    assert lesson.end_at.isoformat() == "2026-05-08T18:00:00+00:00"


def test_detail_startdate_enddate_legacy_shape():
    raw = _base_lesson_raw()
    raw.pop("starts")
    raw.pop("ends")
    raw["startDate"] = "2026-06-01T10:00:00Z"
    raw["endDate"] = "2026-06-01T11:00:00Z"
    lesson = LessonsClient(MagicMock())._parse_lesson(raw)
    assert lesson.start_at.isoformat() == "2026-06-01T10:00:00+00:00"
    assert lesson.end_at.isoformat() == "2026-06-01T11:00:00+00:00"


def test_detail_missing_facilities_falls_back_to_flat_fields():
    raw = _base_lesson_raw()
    raw.pop("facilities")
    raw["facilityId"] = 99
    raw["facilityName"] = "Hoenggerberg"
    lesson = LessonsClient(MagicMock())._parse_lesson(raw)
    assert lesson.facility_id == 99
    assert lesson.facility_name == "Hoenggerberg"


def test_detail_missing_cancellationDate_uses_cancelled_flag():
    raw = _base_lesson_raw(cancelled=True)
    lesson = LessonsClient(MagicMock())._parse_lesson(raw)
    assert lesson.cancelled is True


def test_detail_missing_both_cancel_fields_defaults_false():
    raw = _base_lesson_raw()
    assert "cancellationDate" not in raw
    assert "cancelled" not in raw
    lesson = LessonsClient(MagicMock())._parse_lesson(raw)
    assert lesson.cancelled is False


def test_detail_cancellationDate_present_means_cancelled():
    raw = _base_lesson_raw(cancellationDate="2026-05-07T12:00:00Z")
    lesson = LessonsClient(MagicMock())._parse_lesson(raw)
    assert lesson.cancelled is True


def test_detail_missing_participantsMax_defaults_sensibly():
    raw = _base_lesson_raw()
    raw.pop("participantsMax")
    raw.pop("participantCount")
    lesson = LessonsClient(MagicMock())._parse_lesson(raw)
    # No exception, sensible numeric defaults.
    assert lesson.max_participants == 0
    assert lesson.places_available == 0


def test_detail_uses_explicit_placesAvailable_when_present():
    raw = _base_lesson_raw(placesAvailable=8)
    lesson = LessonsClient(MagicMock())._parse_lesson(raw)
    assert lesson.places_available == 8


# ============================================================
# LessonsClient.search — variant container shapes
# ============================================================

def test_search_data_items_wrapper():
    api = MagicMock(spec=ApiClient)
    api.get.return_value = _mock_response(
        200, {"data": {"items": [_base_lesson_raw(id=1), _base_lesson_raw(id=2)]}}
    )
    out = LessonsClient(api).search()
    assert [l.id for l in out] == [1, 2]


def test_search_data_results_wrapper():
    api = MagicMock(spec=ApiClient)
    api.get.return_value = _mock_response(
        200, {"data": {"results": [_base_lesson_raw(id=11)]}}
    )
    out = LessonsClient(api).search()
    assert [l.id for l in out] == [11]


def test_search_raw_list():
    api = MagicMock(spec=ApiClient)
    api.get.return_value = _mock_response(
        200, [_base_lesson_raw(id=21), _base_lesson_raw(id=22)]
    )
    out = LessonsClient(api).search()
    assert [l.id for l in out] == [21, 22]


def test_search_skips_unparseable_items_and_warns():
    bad = {"id": "not-an-int-and-missing-everything"}
    api = MagicMock(spec=ApiClient)
    api.get.return_value = _mock_response(
        200, [_base_lesson_raw(id=31), bad, _base_lesson_raw(id=33)]
    )
    with patch("asvz_core.api.lessons.log") as mock_log:
        out = LessonsClient(api).search()
    assert sorted(l.id for l in out) == [31, 33]
    assert mock_log.warning.called


# ============================================================
# EnrollmentClient.enroll
# ============================================================

def test_enroll_201_no_body_success_no_place():
    api = MagicMock(spec=ApiClient)
    api.post.return_value = _mock_response(201, _NO_JSON, text="")
    res = EnrollmentClient(api).enroll(123)
    assert res.status == EnrollmentStatus.SUCCESS
    assert res.http_status == 201
    assert res.place_number is None


def test_enroll_201_with_place_number():
    api = MagicMock(spec=ApiClient)
    api.post.return_value = _mock_response(201, {"placeNumber": 5})
    res = EnrollmentClient(api).enroll(123)
    assert res.status == EnrollmentStatus.SUCCESS
    assert res.place_number == 5


def test_enroll_422_german_voll_full():
    api = MagicMock(spec=ApiClient)
    api.post.return_value = _mock_response(422, _NO_JSON, text="Die Lektion ist voll.")
    res = EnrollmentClient(api).enroll(1)
    assert res.status == EnrollmentStatus.FULL
    assert res.http_status == 422


def test_enroll_422_english_full():
    api = MagicMock(spec=ApiClient)
    api.post.return_value = _mock_response(422, _NO_JSON, text="Already full.")
    res = EnrollmentClient(api).enroll(1)
    assert res.status == EnrollmentStatus.FULL


def test_enroll_422_noch_nicht_moeglich_not_yet():
    api = MagicMock(spec=ApiClient)
    api.post.return_value = _mock_response(
        422, _NO_JSON, text="Anmeldung noch nicht möglich"
    )
    res = EnrollmentClient(api).enroll(1)
    assert res.status == EnrollmentStatus.NOT_YET


def test_enroll_422_nicht_mehr_moeglich_closed():
    api = MagicMock(spec=ApiClient)
    api.post.return_value = _mock_response(
        422, _NO_JSON, text="Anmeldung nicht mehr möglich"
    )
    res = EnrollmentClient(api).enroll(1)
    assert res.status == EnrollmentStatus.CLOSED


def test_enroll_422_abgesagt_cancelled():
    api = MagicMock(spec=ApiClient)
    api.post.return_value = _mock_response(
        422, _NO_JSON, text="Die Lektion wurde abgesagt"
    )
    res = EnrollmentClient(api).enroll(1)
    assert res.status == EnrollmentStatus.CANCELLED


def test_enroll_401_unauthorized():
    api = MagicMock(spec=ApiClient)
    api.post.return_value = _mock_response(401, _NO_JSON, text="bad token")
    res = EnrollmentClient(api).enroll(1)
    assert res.status == EnrollmentStatus.UNAUTHORIZED
    assert res.http_status == 401


def test_enroll_500_error_with_body_excerpt():
    body = "Internal Server Error: something exploded"
    api = MagicMock(spec=ApiClient)
    api.post.return_value = _mock_response(500, _NO_JSON, text=body)
    res = EnrollmentClient(api).enroll(1)
    # 5xx without a recognised body keyword is RETRYABLE_ERROR (retried by the
    # runner with a short sleep + auth-streak escalation).
    assert res.status == EnrollmentStatus.RETRYABLE_ERROR
    assert res.http_status == 500
    assert "exploded" in res.message


def test_enroll_timeout_does_not_crash():
    api = MagicMock(spec=ApiClient)
    api.post.side_effect = requests.exceptions.Timeout("read timed out")
    res = EnrollmentClient(api).enroll(1)
    assert res.status == EnrollmentStatus.ERROR
    assert res.http_status == 0
    assert "timed out" in res.message.lower() or "timeout" in res.message.lower()


# ============================================================
# EnrollmentClient.cancel
# ============================================================

def test_cancel_200_success():
    api = MagicMock(spec=ApiClient)
    api.delete.return_value = _mock_response(200, _NO_JSON, text="")
    res = EnrollmentClient(api).cancel(1)
    assert res.status == EnrollmentStatus.SUCCESS
    assert res.http_status == 200


def test_cancel_204_success():
    api = MagicMock(spec=ApiClient)
    api.delete.return_value = _mock_response(204, _NO_JSON, text="")
    res = EnrollmentClient(api).cancel(1)
    assert res.status == EnrollmentStatus.SUCCESS
    assert res.http_status == 204


def test_cancel_401_unauthorized():
    api = MagicMock(spec=ApiClient)
    api.delete.return_value = _mock_response(401, _NO_JSON, text="bad token")
    res = EnrollmentClient(api).cancel(1)
    assert res.status == EnrollmentStatus.UNAUTHORIZED


def test_cancel_404_error():
    api = MagicMock(spec=ApiClient)
    api.delete.return_value = _mock_response(404, _NO_JSON, text="not found")
    res = EnrollmentClient(api).cancel(1)
    assert res.status == EnrollmentStatus.ERROR
    assert res.http_status == 404


# ============================================================
# ApiClient.attach — cookie domain check
# ============================================================

def test_attach_cookies_use_asvz_domain():
    session = AuthSession(
        bearer="t",
        cookies={"AsvzAuth": "abc", "JSESSIONID": "xyz"},
    )
    client = ApiClient()
    client.attach(session)

    # Both cookies must be set on .asvz.ch
    found = {c.name: c for c in client._http.cookies}
    assert "AsvzAuth" in found
    assert "JSESSIONID" in found
    for name in ("AsvzAuth", "JSESSIONID"):
        assert found[name].domain == ".asvz.ch", (
            f"expected {name} on .asvz.ch, got {found[name].domain}"
        )


def test_attach_sets_bearer_header():
    session = AuthSession(bearer="zzz")
    client = ApiClient()
    client.attach(session)
    assert client._http.headers["Authorization"] == "Bearer zzz"


# ============================================================
# SportsCatalog — basic shape and graceful handling
# ============================================================

def test_sports_catalog_remember_and_lookup():
    cat = SportsCatalog()
    cat.remember(7, "Yoga")
    cat.remember(9, "Klettern")
    assert cat.name_for(7) == "Yoga"
    assert cat.id_for("yoga") == 7  # case-insensitive
    assert cat.id_for("Klettern") == 9
    assert cat.name_for(999) is None
    assert cat.id_for("unknown") is None


def test_sports_catalog_all_returns_copy():
    cat = SportsCatalog()
    cat.remember(1, "A")
    snap = cat.all()
    snap[2] = "Mutated"
    assert 2 not in cat.all(), "all() must return a copy"


def test_sports_catalog_does_not_make_http_calls_on_401():
    """SportsCatalog has no network surface; verify it has no HTTP attrs."""
    cat = SportsCatalog()
    # No http session, no get method - it's a pure in-memory cache
    assert not hasattr(cat, "_api")
    assert not hasattr(cat, "get")
    # Empty catalog yields empty mapping (no error).
    assert cat.all() == {}
