# ============================================================
# File:        tests/asvz_app/test_remote_controller_fetch.py
# Version:     0.1.0
# Description: Tests RemoteController.fetch_lesson against mocked HTTP.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests
from PyQt6.QtWidgets import QApplication

from asvz_app.remote_controller import RemoteController, _parse_lesson_id


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def controller(qapp) -> RemoteController:
    return RemoteController("https://server.example.com/", "tok-abc")


def _detail_payload(lesson_id: int = 731793) -> dict:
    return {
        "id": lesson_id,
        "sportId": 1,
        "sportName": "Krafttraining",
        "title": "Krafttraining",
        "starts": "2026-05-15T18:30:00+00:00",
        "ends": "2026-05-15T19:30:00+00:00",
        "enrollmentFrom": "2026-05-14T18:30:00+00:00",
        "enrollmentUntil": "2026-05-15T18:30:00+00:00",
        "facilities": [{"facilityId": 7, "name": "Polyterrasse"}],
        "participantsMax": 30,
        "participantCount": 5,
        "placesAvailable": 25,
    }


def test_remote_controller_has_fetch_signals(controller):
    """fetch_lesson + lesson_fetched + fetch_failed must mirror AppController."""
    assert hasattr(controller, "fetch_lesson")
    assert hasattr(controller, "lesson_fetched")
    assert hasattr(controller, "fetch_failed")


def test_fetch_lesson_emits_fetch_failed_on_unparseable_url(controller, qtbot):
    with qtbot.waitSignal(controller.fetch_failed, timeout=1000) as blocker:
        controller.fetch_lesson("not-a-lesson-url")
    assert "parse" in blocker.args[0].lower()


def test_fetch_lesson_emits_lesson_fetched_on_success(controller, qtbot):
    """Mock requests.get so the runnable returns a parseable payload."""
    payload = _detail_payload(731793)
    fake_resp = MagicMock()
    fake_resp.ok = True
    fake_resp.status_code = 200
    fake_resp.json.return_value = payload

    with patch(
        "asvz_app.remote_controller.requests.get", return_value=fake_resp,
    ) as mock_get:
        with qtbot.waitSignal(
            controller.lesson_fetched, timeout=2000
        ) as blocker:
            controller.fetch_lesson(
                "https://schalter.asvz.ch/tn/lessons/731793"
            )
    lesson = blocker.args[0]
    assert lesson is not None
    assert lesson.id == 731793
    # Verify URL hits the public ASVZ **JSON API** endpoint
    # (the /Lessons/<id> HTML page returns 406 for Accept: application/json,
    # so we use /tn-api/api/Lessons/<id> instead).
    call_url = mock_get.call_args[0][0]
    assert "schalter.asvz.ch/tn-api/api/Lessons/731793" in call_url


def test_fetch_lesson_emits_fetch_failed_on_http_error(controller, qtbot):
    fake_resp = MagicMock()
    fake_resp.ok = False
    fake_resp.status_code = 500

    with patch(
        "asvz_app.remote_controller.requests.get", return_value=fake_resp,
    ):
        with qtbot.waitSignal(
            controller.fetch_failed, timeout=2000
        ) as blocker:
            controller.fetch_lesson(
                "https://schalter.asvz.ch/tn/lessons/731793"
            )
    assert "500" in blocker.args[0] or "fetch lesson" in blocker.args[0].lower()


def test_fetch_lesson_emits_fetch_failed_on_network_error(controller, qtbot):
    with patch(
        "asvz_app.remote_controller.requests.get",
        side_effect=requests.ConnectionError("refused"),
    ):
        with qtbot.waitSignal(
            controller.fetch_failed, timeout=2000
        ) as blocker:
            controller.fetch_lesson(
                "https://schalter.asvz.ch/tn/lessons/731793"
            )
    assert "network" in blocker.args[0].lower() or "refused" in blocker.args[0]


def test_parse_lesson_id_helpers():
    assert _parse_lesson_id("https://schalter.asvz.ch/tn/lessons/731793") == 731793
    assert _parse_lesson_id("/Lessons/42") == 42
    assert _parse_lesson_id("") is None
    assert _parse_lesson_id("garbage") is None


def test_list_recent_attempts_returns_empty_in_interface_mode(controller):
    assert controller.list_recent_attempts() == []
    assert controller.list_recent_attempts(limit=50) == []
