# ============================================================
# File:        tests/asvz_app/test_remote_controller_deep.py
# Version:     0.2.0
# Description: Deep tests for RemoteController HTTP client + signals.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
import requests
from PyQt6.QtWidgets import QApplication

from asvz_app.remote_controller import RemoteController


def _mock_response(status_code: int = 200, json_data: dict | None = None,
                   raise_on_json: bool = False) -> MagicMock:
    r = MagicMock()
    r.status_code = status_code
    r.ok = 200 <= status_code < 400
    if raise_on_json:
        r.json.side_effect = ValueError("no json")
    else:
        r.json.return_value = json_data if json_data is not None else {}
    return r


@pytest.fixture
def controller(qapp: QApplication) -> RemoteController:
    c = RemoteController("https://server.example.com/", "tok-abc")
    c._sess = MagicMock()
    c._sess.headers = {"Authorization": "Bearer tok-abc"}
    return c


# --- construction ----------------------------------------------------------
def test_construct_does_not_touch_network(qapp: QApplication) -> None:
    c = RemoteController("https://x.example.com/", "tk")
    assert c._url == "https://x.example.com"  # trailing slash stripped
    assert c._sess.headers["Authorization"] == "Bearer tk"


def test_signal_interface_matches_app_controller(controller: RemoteController) -> None:
    for sig in ("lessons_changed", "subscription_added", "signup_finished",
                "auth_state_changed", "log_message"):
        assert hasattr(controller, sig)


# --- health() --------------------------------------------------------------
def test_health_returns_true_on_200_ok_payload(controller: RemoteController) -> None:
    controller._sess.get.return_value = _mock_response(200, {"ok": True})
    assert controller.health() is True
    controller._sess.get.assert_called_with(
        "https://server.example.com/api/health", timeout=3)


def test_health_returns_false_on_4xx(controller: RemoteController) -> None:
    controller._sess.get.return_value = _mock_response(503)
    assert controller.health() is False


def test_health_returns_false_on_connection_error(controller: RemoteController) -> None:
    controller._sess.get.side_effect = requests.ConnectionError("boom")
    assert controller.health() is False  # no exception leaks


def test_health_returns_false_when_ok_is_false(controller: RemoteController) -> None:
    controller._sess.get.return_value = _mock_response(200, {"ok": False})
    assert controller.health() is False


# --- add_subscription_from_link -------------------------------------------
def test_add_subscription_emits_and_posts_with_auth(
    controller: RemoteController, qtbot
) -> None:
    """The 2-arg form (URL + timeframe, no filter) emits subscription_added
    and POSTs with ``auto_signin=True`` by default. Filter is omitted from
    the JSON body when not supplied — server uses its empty-filter default.
    Timeout is 30 s (server's add_from_seed can take ~10 s with the public
    event_search fallback if /Lessons is slow).
    """
    controller._sess.post.return_value = _mock_response(200, {"id": 42})
    with qtbot.waitSignal(controller.subscription_added, timeout=1000) as blocker:
        controller.add_subscription_from_link("https://asvz/x", "next_week")
    assert blocker.args == [42]
    controller._sess.post.assert_called_once_with(
        "https://server.example.com/api/me/subscriptions",
        json={"url": "https://asvz/x", "timeframe": "next_week",
              "auto_signin": True},
        timeout=30,
    )
    # Authorization header is present on the session set in __init__
    assert controller._sess.headers["Authorization"].startswith("Bearer ")


def test_add_subscription_logs_on_failure(controller: RemoteController, qtbot) -> None:
    controller._sess.post.return_value = _mock_response(500)
    with qtbot.waitSignal(controller.log_message, timeout=1000) as blocker:
        controller.add_subscription_from_link("u", "tf")
    assert blocker.args[0] == "error"


# --- sign_up_now / cancel_signup ------------------------------------------
def test_sign_up_now_posts_correct_url_and_emits_outcome(
    controller: RemoteController, qtbot
) -> None:
    """RemoteController reads the server's ``outcome`` field directly.

    Server returns ``{"lesson_id": ..., "outcome": "success", "http_status": 201}``
    per `asvz_server.routes.lessons._result_to_payload`. Previously the
    desktop checked for ``queued``/``cancelled`` keys that don't exist,
    so the UI always showed "unknown" even on success.
    """
    controller._sess.post.return_value = _mock_response(
        200, {"lesson_id": 7, "outcome": "success", "http_status": 201},
    )
    with qtbot.waitSignal(controller.signup_finished, timeout=1000) as blocker:
        controller.sign_up_now(7)
    assert blocker.args == [7, "success"]
    controller._sess.post.assert_called_once_with(
        "https://server.example.com/api/me/lessons/7/signup", timeout=90)


def test_cancel_signup_posts_cancel_url(controller: RemoteController, qtbot) -> None:
    controller._sess.post.return_value = _mock_response(
        200, {"lesson_id": 11, "outcome": "cancelled", "http_status": 204},
    )
    with qtbot.waitSignal(controller.signup_finished, timeout=1000) as blocker:
        controller.cancel_signup(11)
    assert blocker.args == [11, "cancelled"]
    controller._sess.post.assert_called_once_with(
        "https://server.example.com/api/me/lessons/11/cancel", timeout=30)


def test_signup_unknown_outcome(controller: RemoteController, qtbot) -> None:
    """Server responds without an ``outcome`` field — UI shows 'unknown'."""
    controller._sess.post.return_value = _mock_response(200, {"other": 1})
    with qtbot.waitSignal(controller.signup_finished, timeout=1000) as blocker:
        controller.sign_up_now(3)
    assert blocker.args == [3, "unknown"]


def test_signup_success_emits_lessons_changed(
    controller: RemoteController, qtbot
) -> None:
    """On terminal positive outcome, the calendar/lectures refresh signal fires."""
    controller._sess.post.return_value = _mock_response(
        200, {"lesson_id": 9, "outcome": "success", "http_status": 201},
    )
    with qtbot.waitSignal(controller.lessons_changed, timeout=1000):
        controller.sign_up_now(9)


# --- set_auto_signin (interface mode: PUTs to server) ----------------------
def test_set_auto_signin_puts_to_server(controller: RemoteController, qtbot) -> None:
    """Slice-3+: the toggle PUTs to /api/me/lessons/<id>/auto_signin and
    emits lessons_changed so the calendar chip color re-paints."""
    controller._sess.put.return_value = _mock_response(
        200, {"lesson_id": 13, "auto_signin": True, "armed": True},
    )
    with qtbot.waitSignal(controller.lessons_changed, timeout=1000):
        controller.set_auto_signin(13, True)
    controller._sess.put.assert_called_once_with(
        "https://server.example.com/api/me/lessons/13/auto_signin",
        json={"enabled": True},
        timeout=8,
    )


def test_set_auto_signin_off_also_puts(controller: RemoteController, qtbot) -> None:
    """Toggling OFF must also reach the server (not be a no-op)."""
    controller._sess.put.return_value = _mock_response(
        200, {"lesson_id": 13, "auto_signin": False, "armed": False},
    )
    with qtbot.waitSignal(controller.lessons_changed, timeout=1000):
        controller.set_auto_signin(13, False)
    controller._sess.put.assert_called_once_with(
        "https://server.example.com/api/me/lessons/13/auto_signin",
        json={"enabled": False},
        timeout=8,
    )


# --- network failures ------------------------------------------------------
def test_connection_error_emits_log_not_crash(
    controller: RemoteController, qtbot
) -> None:
    controller._sess.post.side_effect = requests.ConnectionError("refused")
    with qtbot.waitSignal(controller.log_message, timeout=1000) as blocker:
        controller.add_subscription_from_link("u", "tf")
    assert blocker.args[0] == "error"


def test_signup_timeout_emits_error_outcome(
    controller: RemoteController, qtbot
) -> None:
    controller._sess.post.side_effect = requests.Timeout("slow")
    with qtbot.waitSignals(
        [controller.signup_finished, controller.log_message], timeout=1000
    ):
        controller.sign_up_now(5)


# --- 401 handling ----------------------------------------------------------
def test_401_on_signup_emits_auth_state_changed_false(
    controller: RemoteController, qtbot
) -> None:
    controller._sess.post.return_value = _mock_response(401)
    with qtbot.waitSignal(controller.auth_state_changed, timeout=1000) as blocker:
        controller.sign_up_now(2)
    assert blocker.args == [False]


def test_401_on_subscription_emits_auth_state_changed_false(
    controller: RemoteController, qtbot
) -> None:
    controller._sess.post.return_value = _mock_response(401)
    with qtbot.waitSignal(controller.auth_state_changed, timeout=1000) as blocker:
        controller.add_subscription_from_link("u", "tf")
    assert blocker.args == [False]


# --- attach_services no-op -------------------------------------------------
def test_attach_services_is_noop(controller: RemoteController) -> None:
    controller.attach_services(signup=None, subscription=None,
                               lessons_repo=None, auth_login=None)  # no raise
