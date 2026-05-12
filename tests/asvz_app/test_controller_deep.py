# ============================================================
# File:        tests/asvz_app/test_controller_deep.py
# Version:     0.1.0
# Description: Deep behavioural tests for AppController slots, signals, and wiring.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QApplication

from asvz_app.app_controller import AppController, _parse_lesson_url, _parse_timeframe
from asvz_core.models.lesson import Lesson, LessonStatus


@pytest.fixture
def app(qapp: QApplication) -> QApplication:
    """pytest-qt QApplication."""
    return qapp


@pytest.fixture
def controller(app: QApplication) -> AppController:
    """A bare AppController with no services wired."""
    return AppController()


@pytest.fixture
def wired(app: QApplication) -> tuple[AppController, SimpleNamespace]:
    """An AppController with all four collaborators replaced by MagicMocks."""
    ctrl = AppController()
    services = SimpleNamespace(
        signup=MagicMock(name="signup_service"),
        subscription=MagicMock(name="subscription_service"),
        lessons_repo=MagicMock(name="lessons_repo"),
        auth_login=MagicMock(name="auth_login"),
    )
    ctrl.attach_services(
        services.signup, services.subscription, services.lessons_repo, services.auth_login
    )
    return ctrl, services


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _make_lesson(lesson_id: int = 42, auto: bool = False) -> Lesson:
    now = datetime(2026, 5, 8, 18, 0, tzinfo=timezone.utc)
    return Lesson(
        id=lesson_id,
        title="Test Lesson",
        sport_id=1,
        sport_name="Yoga",
        facility_id=2,
        facility_name="Sport Center",
        start_at=now,
        end_at=now,
        enrollment_from=now,
        enrollment_until=now,
        status=LessonStatus.PENDING,
        auto_signin=auto,
        subscription_id=None,
        raw={},
    )


# ---------------------------------------------------------------------------
# pure helpers
# ---------------------------------------------------------------------------


def test_parse_lesson_url_typical() -> None:
    assert _parse_lesson_url("https://schalter.asvz.ch/tn/lessons/731793") == 731793


def test_parse_lesson_url_trailing_slash_or_query() -> None:
    assert _parse_lesson_url("https://schalter.asvz.ch/tn/lessons/12345/") == 12345
    assert _parse_lesson_url("https://schalter.asvz.ch/tn/lessons/9?x=1") == 9


def test_parse_lesson_url_returns_none_on_garbage() -> None:
    assert _parse_lesson_url("https://example.com/foo/bar") is None
    assert _parse_lesson_url("") is None


def test_parse_timeframe_weeks_and_iso() -> None:
    today = date(2026, 1, 1)
    assert _parse_timeframe("4 weeks", today=today) == date(2026, 1, 29)
    assert _parse_timeframe("2026-06-30") == date(2026, 6, 30)


# ---------------------------------------------------------------------------
# unwired warnings
# ---------------------------------------------------------------------------


def test_unwired_login_emits_failure_and_warns(
    controller: AppController, qtbot, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="asvz_app.app_controller")
    with qtbot.waitSignal(controller.auth_state_changed, timeout=1000) as blocker:
        controller.login("eth", "u", "p")
    assert blocker.args == [False]
    assert any("auth_login not wired" in r.message for r in caplog.records)


def test_unwired_add_subscription_warns(
    controller: AppController, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="asvz_app.app_controller")
    controller.add_subscription_from_link("https://schalter.asvz.ch/tn/lessons/1", "4 weeks")
    assert any("subscription_service not wired" in r.message for r in caplog.records)


def test_unwired_sign_up_now_warns(
    controller: AppController, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="asvz_app.app_controller")
    controller.sign_up_now(123)
    assert any("signup_service not wired" in r.message for r in caplog.records)


def test_unwired_cancel_signup_warns(
    controller: AppController, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="asvz_app.app_controller")
    controller.cancel_signup(123)
    assert any("signup_service not wired" in r.message for r in caplog.records)


def test_unwired_set_auto_signin_warns(
    controller: AppController, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="asvz_app.app_controller")
    controller.set_auto_signin(123, True)
    assert any("lessons_repo not wired" in r.message for r in caplog.records)


# ---------------------------------------------------------------------------
# wired slot dispatch
# ---------------------------------------------------------------------------


def test_sign_up_now_calls_service_and_emits_outcome(wired, qtbot) -> None:
    ctrl, svc = wired
    result = SimpleNamespace(status=SimpleNamespace(value="success"))
    svc.signup.sign_up_now.return_value = result
    with qtbot.waitSignal(ctrl.signup_finished, timeout=1000) as blocker:
        ctrl.sign_up_now(731793)
    svc.signup.sign_up_now.assert_called_once_with(731793)
    assert blocker.args == [731793, "success"]


def test_sign_up_now_handles_service_exception(wired, qtbot) -> None:
    ctrl, svc = wired
    svc.signup.sign_up_now.side_effect = RuntimeError("boom")
    with qtbot.waitSignal(ctrl.signup_finished, timeout=1000) as blocker:
        ctrl.sign_up_now(7)
    assert blocker.args == [7, "error"]


def test_cancel_signup_calls_service(wired) -> None:
    ctrl, svc = wired
    ctrl.cancel_signup(99)
    svc.signup.cancel.assert_called_once_with(99)


def test_set_auto_signin_updates_lesson_via_repo(wired, qtbot) -> None:
    ctrl, svc = wired
    lesson = _make_lesson(lesson_id=42, auto=False)
    svc.lessons_repo.get.return_value = lesson
    with qtbot.waitSignal(ctrl.lessons_changed, timeout=1000):
        ctrl.set_auto_signin(42, True)
    svc.lessons_repo.get.assert_called_once_with(42)
    assert lesson.auto_signin is True
    svc.lessons_repo.upsert.assert_called_once_with(lesson)


def test_set_auto_signin_lesson_missing_no_upsert(wired) -> None:
    ctrl, svc = wired
    svc.lessons_repo.get.return_value = None
    ctrl.set_auto_signin(404, True)
    svc.lessons_repo.upsert.assert_not_called()


def test_add_subscription_from_link_dispatches(wired, qtbot) -> None:
    ctrl, svc = wired
    fake_sub = SimpleNamespace(id=17)
    svc.subscription.add_from_seed.return_value = fake_sub
    url = "https://schalter.asvz.ch/tn/lessons/731793"
    with qtbot.waitSignal(ctrl.subscription_added, timeout=1000) as blocker:
        ctrl.add_subscription_from_link(url, "4 weeks")
    svc.subscription.add_from_seed.assert_called_once()
    args, _kwargs = svc.subscription.add_from_seed.call_args
    seed_id, filter_obj, timeframe_end = args
    assert seed_id == 731793
    # Default empty filter, parsed date.
    assert filter_obj.is_empty()
    assert isinstance(timeframe_end, date)
    assert blocker.args == [17]


def test_add_subscription_from_link_bad_url(wired, caplog: pytest.LogCaptureFixture) -> None:
    ctrl, svc = wired
    caplog.set_level(logging.WARNING, logger="asvz_app.app_controller")
    ctrl.add_subscription_from_link("https://example.com/notalesson", "4 weeks")
    svc.subscription.add_from_seed.assert_not_called()
    assert any("could not parse lesson id" in r.message for r in caplog.records)


def test_add_subscription_from_link_bad_timeframe(
    wired, caplog: pytest.LogCaptureFixture
) -> None:
    ctrl, svc = wired
    caplog.set_level(logging.WARNING, logger="asvz_app.app_controller")
    ctrl.add_subscription_from_link("https://schalter.asvz.ch/tn/lessons/1", "nonsense")
    svc.subscription.add_from_seed.assert_not_called()
    assert any("bad timeframe" in r.message for r in caplog.records)


# ---------------------------------------------------------------------------
# login dispatches to worker
# ---------------------------------------------------------------------------


def test_login_dispatches_auth_login_on_worker(wired, qtbot) -> None:
    ctrl, svc = wired
    svc.auth_login.return_value = None
    with qtbot.waitSignal(ctrl.auth_state_changed, timeout=2000) as blocker:
        ctrl.login("eth", "alice", "pw")
    # Drained from the QThreadPool by the time the signal arrived.
    svc.auth_login.assert_called_once_with("eth", "alice", "pw")
    assert blocker.args == [True]


def test_login_failure_emits_false(wired, qtbot) -> None:
    ctrl, svc = wired
    svc.auth_login.side_effect = RuntimeError("bad credentials")
    with qtbot.waitSignal(ctrl.auth_state_changed, timeout=2000) as blocker:
        ctrl.login("eth", "alice", "pw")
    assert blocker.args == [False]
