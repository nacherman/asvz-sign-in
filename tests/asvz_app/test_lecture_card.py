# ============================================================
# File:        tests/asvz_app/test_lecture_card.py
# Version:     0.1.0
# Description: Tests for the LectureCard widget.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import datetime, timedelta

from PyQt6.QtWidgets import QApplication

from asvz_core.models.lesson import Lesson, LessonStatus
from asvz_app.widgets.lecture_card import LectureCard


def test_lecture_card_renders_lesson(qtbot):
    """LectureCard renders lesson fields correctly."""
    card = LectureCard()
    qtbot.addWidget(card)

    now = datetime.now()
    lesson = Lesson(
        id=42,
        title="Volleyball",
        sport_id=1,
        sport_name="Volleyball",
        facility_id=10,
        facility_name="Polyterrasse",
        start_at=now,
        end_at=now + timedelta(hours=1),
        enrollment_from=now - timedelta(hours=1),
        enrollment_until=now + timedelta(hours=2),
        status=LessonStatus.PENDING,
        auto_signin=True,
    )

    card.setLesson(lesson)

    assert "Volleyball" in card._title_label.text()
    assert "Polyterrasse" in card._location_label.text()
    assert card._auto_switch.isChecked()


def test_lecture_card_status_pill_color(qtbot):
    """Status pill color changes based on lesson status."""
    card = LectureCard()
    qtbot.addWidget(card)

    now = datetime.now()
    lesson = Lesson(
        id=42,
        title="Test",
        sport_id=1,
        sport_name="Test",
        facility_id=1,
        facility_name="Test",
        start_at=now,
        end_at=now + timedelta(hours=1),
        enrollment_from=now,
        enrollment_until=now,
        status=LessonStatus.SIGNED_UP,
    )

    card.setLesson(lesson)
    assert "#2da44e" in card._status_pill.styleSheet()

    lesson.status = LessonStatus.FAILED
    card.setLesson(lesson)
    assert "#cf222e" in card._status_pill.styleSheet()


def test_lecture_card_emits_signals(qtbot):
    """LectureCard emits correct signals on button clicks."""
    card = LectureCard()
    qtbot.addWidget(card)

    now = datetime.now()
    lesson = Lesson(
        id=42,
        title="Test",
        sport_id=1,
        sport_name="Test",
        facility_id=1,
        facility_name="Test",
        start_at=now,
        end_at=now + timedelta(hours=1),
        enrollment_from=now,
        enrollment_until=now,
        status=LessonStatus.PENDING,
    )
    card.setLesson(lesson)

    with qtbot.waitSignal(card.signin_requested):
        card._action_button._button.click()

    lesson.status = LessonStatus.SIGNED_UP
    card.setLesson(lesson)
    with qtbot.waitSignal(card.cancel_requested):
        card._action_button._button.click()
