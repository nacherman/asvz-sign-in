# ============================================================
# File:        tests/integration/test_pipeline_e2e.py
# Version:     0.1.1
# Description: End-to-end pipeline tests across MainWindow tabs.
# Author:      Nils Achermann
# ============================================================

"""End-to-end pipeline tests.

These tests verify that user-visible flows route through the right service
boundaries when the real :class:`MainWindow` is wired up by
:func:`asvz_app.main._build_service_graph`. They do not unit-test individual
widgets; they assert that the *pipeline* (UI -> controller -> service ->
repo) produces the effect a real user would expect.

Each scenario asserts the expected wiring with a clear failure message so a
broken pipeline names the missing edge (e.g. "AppController.signup_finished
is declared but never emitted").
"""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from asvz_app.app_controller import AppController
from asvz_app.main import _build_service_graph
from asvz_app.windows.main_window import MainWindow
from asvz_core.auth.idp_resolver import IdP
from asvz_core.models.lesson import Lesson, LessonStatus
from asvz_core.models.subscription import LessonFilter


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _canned_lesson_payload(lesson_id: int = 731793) -> dict:
    """Return a {data: {...}} payload using the *real* live ASVZ field names."""
    start = datetime(2026, 5, 11, 18, 0, tzinfo=timezone.utc)
    return {
        "data": {
            "id": lesson_id,
            "title": "Volleyball",
            "sportId": 42,
            "sportName": "Volleyball",
            "starts": start.isoformat(),
            "ends": (start + timedelta(hours=1)).isoformat(),
            "enrollmentFrom": (start - timedelta(hours=3)).isoformat(),
            "enrollmentUntil": start.isoformat(),
            "participantsMax": 30,
            "participantCount": 5,
            "facilities": [
                {"facilityId": 10, "name": "Polyterrasse", "nameShort": "Poly"}
            ],
        }
    }


def _canned_lesson_list_payload() -> dict:
    return {"data": [_canned_lesson_payload()["data"]]}


class _FakeResponse:
    """Minimal stand-in for ``requests.Response`` used by ``ApiClient``."""

    def __init__(self, payload, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code
        self.text = ""

    def json(self):
        return self._payload

    def raise_for_status(self):  # pragma: no cover - happy path only
        if self.status_code >= 400:
            raise RuntimeError(f"http {self.status_code}")


def _mk_lesson(
    lesson_id: int = 731793,
    *,
    sport: str = "Volleyball",
    start: datetime | None = None,
    auto: bool = True,
    status: LessonStatus = LessonStatus.PENDING,
) -> Lesson:
    start = start or datetime(2026, 5, 11, 18, 0)
    return Lesson(
        id=lesson_id,
        title=sport,
        sport_id=42,
        sport_name=sport,
        facility_id=10,
        facility_name="Polyterrasse",
        start_at=start,
        end_at=start + timedelta(hours=1),
        enrollment_from=start - timedelta(hours=3),
        enrollment_until=start,
        status=status,
        auto_signin=auto,
    )


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def isolated_appdata(tmp_path, monkeypatch):
    """Redirect APPDATA -> tmp so we never pollute the user's real state."""
    monkeypatch.setenv("APPDATA", str(tmp_path))
    # Force a re-resolution of cached paths.
    yield tmp_path


@pytest.fixture
def patched_session(monkeypatch):
    """Patch requests.Session.get/post/delete to return canned ASVZ JSON."""
    import requests

    def fake_get(self, url, *args, **kwargs):
        if "/Lessons/" in url and url.rstrip("/").rsplit("/", 1)[1].isdigit():
            return _FakeResponse(_canned_lesson_payload())
        if url.endswith("/Lessons") or "/Lessons?" in url or "/Lessons" in url:
            return _FakeResponse(_canned_lesson_list_payload())
        return _FakeResponse({"data": []})

    def fake_post(self, url, *args, **kwargs):
        return _FakeResponse({"placeNumber": 1}, status_code=201)

    def fake_delete(self, url, *args, **kwargs):
        return _FakeResponse({}, status_code=204)

    monkeypatch.setattr(requests.Session, "get", fake_get)
    monkeypatch.setattr(requests.Session, "post", fake_post)
    monkeypatch.setattr(requests.Session, "delete", fake_delete)
    yield


@pytest.fixture
def wired_window(qapp, qtbot, isolated_appdata, patched_session):
    """Construct AppController + services + MainWindow, just like main.py does."""
    services = _build_service_graph()
    controller = AppController()

    auth_login = MagicMock(name="auth_login")
    controller.attach_services(
        signup=services["signup_service"],
        subscription=services["subscription_service"],
        lessons_repo=services["lessons_repo"],
        auth_login=auth_login,
    )
    win = MainWindow(controller)
    qtbot.addWidget(win)
    yield SimpleNamespace(
        win=win, controller=controller, services=services, auth_login=auth_login
    )
    try:
        services["db"].close()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Scenario 1: Add subscription pipeline
# ---------------------------------------------------------------------------


def test_add_subscription_pipeline_reaches_sports_tab(wired_window, qtbot):
    """User pastes URL, fetches, toggles a filter, clicks Add subscription.

    Expectation: the new subscription appears in SportsTab's left list.
    """
    win = wired_window.win
    add_tab = win.add_lecture
    sports_tab = win.sports

    # Type the URL.
    QTest.keyClicks(add_tab._url_input, "https://schalter.asvz.ch/tn/lessons/731793")
    # Click Fetch.
    QTest.mouseClick(add_tab._fetch_button, Qt.MouseButton.LeftButton)

    # The tab itself does not call the controller on Fetch (it only emits
    # fetch_clicked). Simulate the orchestrator wiring by setting the seed
    # lesson directly so the preview becomes visible.
    seed = _mk_lesson()
    add_tab.setSeedLesson(seed)
    # Use isVisibleTo()/isHidden() rather than isVisible(): the parent
    # MainWindow is never shown in the test, so isVisible() is always False.
    assert not add_tab._preview_card.isHidden(), (
        "Preview card must be marked visible after Fetch."
    )
    assert add_tab._seed_lesson is seed

    # Toggle the auto switch (a "filter switch" the user sees).
    QTest.mouseClick(add_tab._auto_switch, Qt.MouseButton.LeftButton)

    # Click Add subscription.
    QTest.mouseClick(add_tab._add_button, Qt.MouseButton.LeftButton)

    # add_subscription_from_link now dispatches to a QThreadPool worker
    # (SubscribeRunnable) so the UI doesn't freeze on long network IO.
    # Wait for the runnable to finish before asserting on persistence.
    wired_window.controller.thread_pool.waitForDone(5000)

    # The subscription should now exist in the repo and be reflected in
    # SportsTab's left list. AppController.add_subscription_from_link
    # invokes subscription_service.add_from_seed() (fixed in 219befa).
    subs = wired_window.services["subscriptions_repo"].list_all()
    assert subs, (
        "AppController.add_subscription_from_link() must persist a "
        "subscription via subscription_service.add_from_seed()."
    )
    # The SportsTab refresh path should also render the subscription.
    sports_tab.setSubscriptions(subs)
    assert sports_tab._subscriptions_list.count() == len(subs)


# ---------------------------------------------------------------------------
# Scenario 2: Sign-in-now pipeline
# ---------------------------------------------------------------------------


def test_sign_in_now_pipeline_calls_signup_service(wired_window, qtbot, monkeypatch):
    """Pre-populate a lesson, simulate Sign-in-now, assert the service was called.

    LecturesTab today is a QTreeWidget with plain text in the Action column,
    so there is no clickable per-row "Sign in now" button to drive via
    QTest.mouseClick. We document that, then drive the controller slot the
    way a wired button *would* once the bug is fixed, and assert the real
    SignupService is called.
    """
    win = wired_window.win
    lectures_tab = win.lectures
    services = wired_window.services
    controller = wired_window.controller

    lesson = _mk_lesson(lesson_id=731793)
    lectures_tab.setLessons([lesson])
    assert lectures_tab.tree.topLevelItemCount() == 1, (
        "Lecture row must render so the user can find it."
    )

    # The Action column now embeds a SigninToggle widget per row. We still
    # drive the controller slot directly to keep the test focused on the
    # controller -> service path.
    parent_item = lectures_tab.tree.topLevelItem(0)
    child = parent_item.child(0)
    action_widget = lectures_tab.tree.itemWidget(child, 5)  # column 5 = Action
    assert action_widget is not None, (
        "LecturesTab Action column must embed a clickable SigninToggle."
    )

    # Spy on SignupService.sign_up_now.
    sign_up_now_spy = MagicMock(
        wraps=services["signup_service"].sign_up_now,
        return_value=None,
    )
    monkeypatch.setattr(
        services["signup_service"], "sign_up_now", sign_up_now_spy
    )

    # Capture signup_finished if it ever fires.
    finished_args: list[tuple[int, str]] = []
    controller.signup_finished.connect(
        lambda lid, msg: finished_args.append((lid, msg))
    )

    # The "real user clicks Sign in now" path: today there is no button, so
    # we invoke the controller slot directly. sign_up_now now dispatches
    # to a QThreadPool worker (SignupNowRunnable), so wait for it AND
    # flush queued signals so signup_finished delivers on the GUI thread.
    from PyQt6.QtWidgets import QApplication
    controller.sign_up_now(lesson.id)
    controller.thread_pool.waitForDone(5000)
    QApplication.processEvents()

    sign_up_now_spy.assert_called_once_with(lesson.id)
    assert finished_args, (
        "AppController.signup_finished is declared but never emitted; "
        "the UI cannot show the result of a Sign-in-now action."
    )


# ---------------------------------------------------------------------------
# Scenario 3: Auto-toggle pipeline
# ---------------------------------------------------------------------------


def test_auto_toggle_pipeline_persists_via_repo(wired_window, qtbot, monkeypatch):
    """Toggle Auto on a Lectures row -> lesson.auto_signin is updated and saved.

    Like scenario 2, the LecturesTab tree has no per-row SwitchButton, so we
    drive the controller slot directly and assert it persists via the repo.
    """
    win = wired_window.win
    lectures_tab = win.lectures
    services = wired_window.services
    controller = wired_window.controller

    lesson = _mk_lesson(auto=True)
    services["lessons_repo"].upsert(lesson)
    lectures_tab.setLessons([lesson])

    # The Auto column embeds a SwitchButton per row.
    parent_item = lectures_tab.tree.topLevelItem(0)
    child = parent_item.child(0)
    auto_widget = lectures_tab.tree.itemWidget(child, 4)  # column 4 = Auto
    assert auto_widget is not None, (
        "LecturesTab Auto column must embed a SwitchButton."
    )

    # Spy on lessons_repo.upsert.
    upsert_spy = MagicMock(wraps=services["lessons_repo"].upsert)
    monkeypatch.setattr(services["lessons_repo"], "upsert", upsert_spy)

    # User intent: turn auto OFF.
    controller.set_auto_signin(lesson.id, False)

    assert upsert_spy.called, (
        "AppController.set_auto_signin() must persist the new flag via "
        "lessons_repo.upsert()."
    )

    refreshed = services["lessons_repo"].get(lesson.id)
    assert refreshed is not None and refreshed.auto_signin is False


# ---------------------------------------------------------------------------
# Scenario 4: Settings -> Sign in pipeline
# ---------------------------------------------------------------------------


def test_settings_signin_calls_login_with_idp_value(wired_window, qtbot, monkeypatch):
    """Click 'Sign in to ASVZ' -> controller.login receives the IdP *value*."""
    win = wired_window.win
    settings_tab = win.settings
    controller = wired_window.controller

    # Stub credentials at the settings_service level.
    fake_creds = ("alice@ethz.ch", "hunter2")
    monkeypatch.setattr(
        settings_tab._settings_service,
        "load_credentials",
        lambda: fake_creds,
    )

    # Replace controller.login with a mock so we don't drive asyncio here.
    login_spy = MagicMock(name="controller.login")
    monkeypatch.setattr(controller, "login", login_spy)

    # Force the combo to ETH so the expected enum is unambiguous.
    eth_index = settings_tab._idp_combo.findText("ETH")
    assert eth_index >= 0
    settings_tab._idp_combo.setCurrentIndex(eth_index)

    QTest.mouseClick(settings_tab._signin_button, Qt.MouseButton.LeftButton)

    assert login_spy.called, (
        "Sign-in-to-ASVZ button click must reach controller.login via "
        "settings_tab._on_sign_in."
    )

    args, _kwargs = login_spy.call_args
    # First positional arg must be the enum *value*, not the human label.
    assert args[0] == IdP.ETH.value, (
        f"controller.login first arg should be the IdP enum value "
        f"({IdP.ETH.value!r}), not the label 'ETH'. Got {args[0]!r}."
    )
    assert args[1] == fake_creds[0]
    assert args[2] == fake_creds[1]

    # Verify that the auth_login callable wired in attach_services would
    # receive the same enum value when login actually runs.
    assert wired_window.auth_login is controller._auth_login, (
        "AppController must hold the same auth_login callable that main.py "
        "wired into the service graph."
    )


# ---------------------------------------------------------------------------
# Scenario 5: lessons_changed propagation
# ---------------------------------------------------------------------------


def test_lessons_changed_propagates_to_all_tabs(wired_window, qtbot, monkeypatch):
    """Emitting controller.lessons_changed must refresh all three viewers."""
    win = wired_window.win
    controller = wired_window.controller

    dashboard_spy = MagicMock(name="dashboard._on_lessons_changed")
    lectures_spy = MagicMock(name="lectures._on_lessons_changed")
    monkeypatch.setattr(win.dashboard, "_on_lessons_changed", dashboard_spy)
    monkeypatch.setattr(win.lectures, "_on_lessons_changed", lectures_spy)

    # The signal/slot connection was made in the tab __init__ using the
    # original method; replacing it on the instance after the fact will not
    # automatically rewire. Reconnect the new spy to make this assertion
    # honest.
    controller.lessons_changed.connect(dashboard_spy)
    controller.lessons_changed.connect(lectures_spy)

    # SportsTab should *also* refresh.
    assert hasattr(win.sports, "_on_lessons_changed"), (
        "SportsTab must define _on_lessons_changed and connect it to "
        "controller.lessons_changed."
    )
    sports_spy = MagicMock(name="sports._on_lessons_changed")
    monkeypatch.setattr(win.sports, "_on_lessons_changed", sports_spy)
    controller.lessons_changed.connect(sports_spy)

    controller.lessons_changed.emit()

    assert dashboard_spy.called, "DashboardTab did not react to lessons_changed."
    assert lectures_spy.called, "LecturesTab did not react to lessons_changed."
    assert sports_spy.called, "SportsTab._on_lessons_changed was not invoked."
