# ============================================================
# File:        tests/asvz_app/test_attempts_wiring.py
# Version:     0.1.0
# Description: AppController.list_recent_attempts + dashboard attempts plumbing.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QApplication

from asvz_app.app_controller import AppController
from asvz_core.models.attempt import Attempt, AttemptOutcome


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def _make_attempt(lesson_id: int = 1, outcome=AttemptOutcome.SUCCESS) -> Attempt:
    return Attempt(
        id=None,
        lesson_id=lesson_id,
        fired_at=datetime.now(timezone.utc),
        outcome=outcome,
        http_status=201,
        response_excerpt="ok",
        duration_ms=387,
    )


def test_list_recent_attempts_returns_empty_when_no_repo(qapp):
    ctrl = AppController()
    assert ctrl.list_recent_attempts() == []


def test_list_recent_attempts_calls_repo_recent(qapp):
    ctrl = AppController()
    repo = MagicMock()
    repo.recent.return_value = [_make_attempt(101), _make_attempt(102)]
    ctrl.attach_services(
        signup=MagicMock(),
        subscription=MagicMock(),
        lessons_repo=MagicMock(),
        auth_login=MagicMock(),
        attempts_repo=repo,
    )
    out = ctrl.list_recent_attempts(limit=20)
    repo.recent.assert_called_once_with(limit=20)
    assert len(out) == 2


def test_list_recent_attempts_swallows_repo_exceptions(qapp):
    ctrl = AppController()
    repo = MagicMock()
    repo.recent.side_effect = RuntimeError("db locked")
    ctrl.attach_services(
        signup=MagicMock(),
        subscription=MagicMock(),
        lessons_repo=MagicMock(),
        auth_login=MagicMock(),
        attempts_repo=repo,
    )
    assert ctrl.list_recent_attempts() == []


def test_attach_services_accepts_attempts_repo_kwarg(qapp):
    ctrl = AppController()
    repo = MagicMock()
    ctrl.attach_services(
        signup=MagicMock(),
        subscription=MagicMock(),
        lessons_repo=MagicMock(),
        auth_login=MagicMock(),
        attempts_repo=repo,
    )
    assert ctrl._attempts_repo is repo


def test_remote_controller_list_recent_attempts_is_empty(qapp):
    from asvz_app.remote_controller import RemoteController
    rc = RemoteController("https://example.com", "tk")
    assert rc.list_recent_attempts() == []
    assert rc.list_recent_attempts(limit=42) == []
