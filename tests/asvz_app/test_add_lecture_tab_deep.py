# ============================================================
# File:        tests/asvz_app/test_add_lecture_tab_deep.py
# Version:     0.1.0
# Description: Deep behavioural tests for the AddLectureTab widget.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import datetime, time, timedelta

import pytest

from asvz_core.models.lesson import Lesson, LessonStatus
from asvz_core.models.subscription import LessonFilter
from asvz_app.tabs.add_lecture_tab import AddLectureTab


def _sample_lesson(start: datetime | None = None) -> Lesson:
    start = start or datetime(2026, 5, 11, 18, 0)  # Mon 18:00
    return Lesson(
        id=731793,
        title="Volleyball",
        sport_id=42,
        sport_name="Volleyball",
        facility_id=10,
        facility_name="Polyterrasse",
        start_at=start,
        end_at=start + timedelta(hours=1),
        enrollment_from=start - timedelta(hours=3),
        enrollment_until=start,
        status=LessonStatus.PENDING,
    )


def test_fetch_button_emits_signal_with_url(qtbot):
    tab = AddLectureTab()
    qtbot.addWidget(tab)
    url = "https://schalter.asvz.ch/tn/lessons/731793"
    tab._url_input.setText(url)

    with qtbot.waitSignal(tab.fetch_clicked, timeout=1000) as blocker:
        tab._fetch_button.click()
    assert blocker.args == [url]


def test_fetch_button_no_emit_for_empty_url(qtbot):
    tab = AddLectureTab()
    qtbot.addWidget(tab)
    tab._url_input.setText("   ")

    received: list[str] = []
    tab.fetch_clicked.connect(received.append)
    tab._fetch_button.click()
    assert received == []


def test_fetch_button_invalid_url_sets_status(qtbot):
    """Clicking Fetch with non-lesson URL should not emit and should warn."""
    tab = AddLectureTab()
    qtbot.addWidget(tab)
    tab._url_input.setText("https://schalter.asvz.ch/foo/bar")

    received: list[str] = []
    tab.fetch_clicked.connect(received.append)
    tab._fetch_button.click()
    assert received == []
    assert tab._status_label.text()  # non-empty warning


def test_extract_lesson_id_valid():
    tab = AddLectureTab()
    assert tab._extract_lesson_id(
        "https://schalter.asvz.ch/tn/lessons/731793"
    ) == 731793


def test_extract_lesson_id_invalid():
    tab = AddLectureTab()
    assert tab._extract_lesson_id("https://example.com/foo") is None
    assert tab._extract_lesson_id("") is None


def test_set_seed_lesson_populates_card_and_filter(qtbot):
    tab = AddLectureTab()
    qtbot.addWidget(tab)
    lesson = _sample_lesson()

    tab.setSeedLesson(lesson)

    # setVisible(True) called — Qt may not show until parent is shown,
    # but isHidden() reflects the explicit hide flag.
    assert not tab._preview_card.isHidden()
    assert "Volleyball" in tab._preview_card._title_label.text()
    # filter editor pre-filled with seed values
    assert tab._filter_editor._switches["sport_name"].isChecked()
    assert tab._filter_editor._switches["weekday"].isChecked()
    assert tab._filter_editor._switches["start_time"].isChecked()
    assert tab._filter_editor._switches["facility_name"].isChecked()


def test_toggling_filter_switch_updates_state_and_preview(qtbot):
    tab = AddLectureTab()
    qtbot.addWidget(tab)
    tab.setSeedLesson(_sample_lesson())

    # Initially preview is N/A; toggling triggers a preview update.
    initial = tab._preview_count_label.text()
    tab._filter_editor._switches["weekday"].setChecked(False)

    f = tab.getFilter()
    assert f.weekday is None
    assert f.sport_name == "Volleyball"
    # preview label changed in response to the toggle
    assert tab._preview_count_label.text() != initial


def test_add_subscription_no_seed_does_not_emit(qtbot):
    tab = AddLectureTab()
    qtbot.addWidget(tab)

    received: list[int] = []
    tab.added.connect(received.append)
    tab._add_button.click()

    assert received == []
    assert tab._status_label.text()  # error label populated


def test_add_subscription_with_seed_emits_added(qtbot):
    tab = AddLectureTab()
    qtbot.addWidget(tab)
    tab.setSeedLesson(_sample_lesson())

    with qtbot.waitSignal(tab.added, timeout=1000):
        tab._add_button.click()


def test_getters_return_form_state(qtbot):
    tab = AddLectureTab()
    qtbot.addWidget(tab)
    tab._timeframe_input.setText("8 weeks")
    tab._auto_switch.setChecked(False)
    tab.setSeedLesson(_sample_lesson())

    assert tab.getTimeframe() == "8 weeks"
    assert tab.getAutoSignin() is False
    f = tab.getFilter()
    assert isinstance(f, LessonFilter)
    assert f.sport_name == "Volleyball"


def test_full_flow_with_fake_controller(qtbot):
    """End-to-end: paste, fetch, set seed, toggle, add — no exceptions."""

    class FakeController:
        def __init__(self) -> None:
            self.fetched: list[str] = []
            self.added: list[tuple[str, str]] = []

        def add_subscription_from_link(self, url: str, timeframe: str,
                                       filter_obj=None, auto_signin=True) -> None:
            self.added.append((url, timeframe))

        # acts as 'fetch' — listens to fetch_clicked
        def fetch(self, url: str) -> None:
            self.fetched.append(url)

    ctrl = FakeController()
    tab = AddLectureTab(controller=ctrl)
    qtbot.addWidget(tab)
    tab.fetch_clicked.connect(ctrl.fetch)

    url = "https://schalter.asvz.ch/tn/lessons/731793"
    tab._url_input.setText(url)
    tab._fetch_button.click()
    assert ctrl.fetched == [url]

    # Simulate fetch result coming back
    tab.setSeedLesson(_sample_lesson())

    # Toggle a filter switch
    tab._filter_editor._switches["facility_name"].setChecked(False)
    assert tab.getFilter().facility_name is None

    # Add subscription
    received: list[int] = []
    tab.added.connect(received.append)
    tab._add_button.click()

    assert len(received) == 1
    # Tab should also have invoked controller.add_subscription_from_link
    # if it knows about that slot.
    assert len(ctrl.added) == 1
    assert ctrl.added[0][0] == url
