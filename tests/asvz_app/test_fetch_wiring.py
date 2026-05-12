# ============================================================
# File:        tests/asvz_app/test_fetch_wiring.py
# Version:     0.1.0
# Description: Verify AddLectureTab.fetch_clicked drives controller.fetch_lesson.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QApplication

from asvz_app.app_controller import AppController
from asvz_app.tabs.add_lecture_tab import AddLectureTab
from asvz_core.models.lesson import Lesson, LessonStatus


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def _make_lesson(lid: int = 725407) -> Lesson:
    now = datetime.now(timezone.utc)
    return Lesson(
        id=lid, title="Training", sport_id=1, sport_name="Kondi",
        facility_id=1, facility_name="Polyterrasse",
        start_at=now, end_at=now,
        enrollment_from=now, enrollment_until=now,
        places_available=120, max_participants=120,
        is_enrolled=False, cancelled=False,
        status=LessonStatus.PENDING, raw={},
    )


def test_fetch_clicked_calls_controller_fetch_lesson(qapp):
    ctrl = AppController()
    lc = MagicMock()
    lc.detail.return_value = _make_lesson()
    ctrl.attach_services(
        signup=None, subscription=None, lessons_repo=None,
        auth_login=lambda *a: None, lessons_client=lc,
    )
    tab = AddLectureTab(controller=ctrl)
    tab._url_input.setText("https://schalter.asvz.ch/tn/lessons/725407")
    tab._fetch_button.click()
    qapp.processEvents()
    ctrl.thread_pool.waitForDone(5000)
    qapp.processEvents()
    assert lc.detail.called, "controller.fetch_lesson should have called LessonsClient.detail"


def test_lesson_fetched_populates_preview(qapp):
    ctrl = AppController()
    tab = AddLectureTab(controller=ctrl)
    assert tab._seed_lesson is None
    ctrl.lesson_fetched.emit(_make_lesson(123))
    qapp.processEvents()
    assert tab._seed_lesson is not None
    assert tab._seed_lesson.id == 123


def test_fetch_failed_sets_status(qapp):
    ctrl = AppController()
    tab = AddLectureTab(controller=ctrl)
    ctrl.fetch_failed.emit("some error")
    qapp.processEvents()
    assert "some error" in tab._status_label.text()


def test_settings_listens_to_auth_state_changed(qapp):
    from asvz_app.tabs.settings_tab import SettingsTab
    ctrl = AppController()
    tab = SettingsTab(controller=ctrl)
    ctrl.auth_state_changed.emit(True)
    qapp.processEvents()
    assert "succeeded" in tab._signin_status.text().lower()
    ctrl.auth_state_changed.emit(False)
    qapp.processEvents()
    assert "failed" in tab._signin_status.text().lower()
