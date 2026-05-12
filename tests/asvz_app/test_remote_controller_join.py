# ============================================================
# File:        tests/asvz_app/test_remote_controller_join.py
# Version:     0.1.0
# Description: Tests for RemoteController.join + me + update_credentials.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests
from PyQt6.QtWidgets import QApplication

from asvz_app.remote_controller import RemoteController


def _mock_response(status_code: int = 200, json_data: dict | None = None,
                   text: str = "") -> MagicMock:
    r = MagicMock()
    r.status_code = status_code
    r.ok = 200 <= status_code < 400
    r.text = text
    r.json.return_value = json_data if json_data is not None else {}
    return r


@pytest.fixture
def fresh_controller(qapp: QApplication) -> RemoteController:
    """A controller with no bearer set yet."""
    c = RemoteController("", "")
    return c


# --- join() ----------------------------------------------------------------
@patch("asvz_app.remote_controller.requests.post")
def test_join_success_stores_bearer(mock_post, fresh_controller, qtbot):
    """A 201 response from /api/join must set the session bearer + url."""
    mock_post.return_value = _mock_response(
        201, {"bearer": "tok-XYZ", "user_id": 17, "is_admin": False}
    )

    with qtbot.waitSignal(fresh_controller.auth_state_changed, timeout=1000) as blk:
        ok = fresh_controller.join(
            "https://server.example.com/", "JOIN-CODE", "eth", "alice", "pw",
        )
    assert ok is True
    assert blk.args == [True]
    assert fresh_controller._url == "https://server.example.com"
    assert fresh_controller._sess.headers["Authorization"] == "Bearer tok-XYZ"
    mock_post.assert_called_once_with(
        "https://server.example.com/api/join",
        json={"join_code": "JOIN-CODE", "idp": "eth",
              "asvz_username": "alice", "asvz_password": "pw"},
        timeout=30,
    )


@patch("asvz_app.remote_controller.requests.post")
def test_join_rejected_returns_false_and_logs(mock_post, fresh_controller, qtbot):
    """A 401 from /api/join must return False and emit a log_message error."""
    mock_post.return_value = _mock_response(401, {"error": "invalid"}, text="invalid")
    with qtbot.waitSignal(fresh_controller.log_message, timeout=1000) as blk:
        ok = fresh_controller.join(
            "https://srv/", "BAD", "eth", "alice", "pw",
        )
    assert ok is False
    assert blk.args[0] == "error"
    assert "Authorization" not in fresh_controller._sess.headers


@patch("asvz_app.remote_controller.requests.post")
def test_join_network_error_returns_false(mock_post, fresh_controller, qtbot):
    mock_post.side_effect = requests.ConnectionError("refused")
    with qtbot.waitSignal(fresh_controller.log_message, timeout=1000) as blk:
        ok = fresh_controller.join("https://srv/", "C", "eth", "u", "p")
    assert ok is False
    assert blk.args[0] == "error"


@patch("asvz_app.remote_controller.requests.post")
def test_join_missing_bearer_in_response(mock_post, fresh_controller, qtbot):
    mock_post.return_value = _mock_response(201, {"user_id": 1})
    with qtbot.waitSignal(fresh_controller.log_message, timeout=1000):
        ok = fresh_controller.join("https://srv/", "C", "eth", "u", "p")
    assert ok is False


# --- me() after join -------------------------------------------------------
def test_me_uses_session_bearer_and_returns_dict(qapp: QApplication):
    """After join, me() should hit /api/me with the cached session."""
    c = RemoteController("https://srv.example.com", "tok-1")
    c._sess = MagicMock()
    c._sess.headers = {"Authorization": "Bearer tok-1"}
    c._sess.get.return_value = _mock_response(
        200, {"user_id": 9, "asvz_username": "alice", "is_admin": True}
    )
    out = c.me()
    assert out == {"user_id": 9, "asvz_username": "alice", "is_admin": True}
    c._sess.get.assert_called_once_with(
        "https://srv.example.com/api/me", timeout=10
    )


def test_me_returns_none_on_401(qapp: QApplication, qtbot):
    c = RemoteController("https://srv.example.com", "tok-1")
    c._sess = MagicMock()
    c._sess.headers = {"Authorization": "Bearer tok-1"}
    c._sess.get.return_value = _mock_response(401)
    with qtbot.waitSignal(c.auth_state_changed, timeout=1000) as blk:
        out = c.me()
    assert out is None
    assert blk.args == [False]


def test_me_returns_none_on_network_error(qapp: QApplication):
    c = RemoteController("https://srv.example.com", "tok-1")
    c._sess = MagicMock()
    c._sess.headers = {"Authorization": "Bearer tok-1"}
    c._sess.get.side_effect = requests.ConnectionError("boom")
    assert c.me() is None


# --- update_credentials ----------------------------------------------------
def test_update_credentials_puts_to_me_credentials(qapp: QApplication):
    c = RemoteController("https://srv.example.com", "tok-1")
    c._sess = MagicMock()
    c._sess.headers = {"Authorization": "Bearer tok-1"}
    c._sess.put.return_value = _mock_response(200, {"ok": True})
    assert c.update_credentials("eth", "newpw") is True
    c._sess.put.assert_called_once_with(
        "https://srv.example.com/api/me/credentials",
        json={"idp": "eth", "asvz_password": "newpw"},
        timeout=30,
    )


def test_update_credentials_returns_false_on_401(qapp: QApplication, qtbot):
    c = RemoteController("https://srv.example.com", "tok-1")
    c._sess = MagicMock()
    c._sess.headers = {"Authorization": "Bearer tok-1"}
    c._sess.put.return_value = _mock_response(401)
    with qtbot.waitSignal(c.auth_state_changed, timeout=1000) as blk:
        assert c.update_credentials("eth", "x") is False
    assert blk.args == [False]


# --- legacy login() now delegates -----------------------------------------
def test_login_warns_when_no_bearer(fresh_controller, qtbot):
    """Without a server bearer, login() must not POST anywhere."""
    with qtbot.waitSignal(fresh_controller.log_message, timeout=1000) as blk:
        fresh_controller.login("eth", "u", "p")
    assert blk.args[0] == "error"


def test_login_delegates_to_update_credentials_when_bearer_set(qapp: QApplication):
    c = RemoteController("https://srv.example.com", "tok-1")
    c._sess = MagicMock()
    c._sess.headers = {"Authorization": "Bearer tok-1"}
    c._sess.put.return_value = _mock_response(200, {"ok": True})
    c.login("eth", "alice", "newpw")
    c._sess.put.assert_called_once()
    called_url = c._sess.put.call_args[0][0]
    assert called_url.endswith("/api/me/credentials")
