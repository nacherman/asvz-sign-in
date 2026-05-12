# ============================================================
# File:        tests/asvz_app/test_event_calendar.py
# Version:     0.1.0
# Description: Tests for EventCalendar date math and signal emission.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import date, datetime

import pytest
from PyQt6.QtWidgets import QApplication

from asvz_app.widgets.event_calendar import EventCalendar
from asvz_core.models.lesson import Lesson, LessonStatus


@pytest.fixture
def app(qapp: QApplication) -> QApplication:
    """Fixture providing QApplication via pytest-qt."""
    return qapp


def test_event_calendar_instantiates(app: QApplication) -> None:
    """EventCalendar should instantiate without errors."""
    calendar = EventCalendar()
    assert calendar is not None
    assert calendar.objectName() == "eventCalendar"


def test_event_calendar_set_month(app: QApplication) -> None:
    """setMonth should update internal month."""
    calendar = EventCalendar()
    calendar.setMonth(2026, 6)
    assert calendar._current_year == 2026
    assert calendar._current_month == 6


def test_event_calendar_day_clicked_signal(app: QApplication, qtbot) -> None:
    """day_clicked signal should emit a date when triggered."""
    from PyQt6.QtTest import QSignalSpy

    calendar = EventCalendar()
    spy = QSignalSpy(calendar.day_clicked)

    test_date = date(2026, 5, 15)
    calendar.day_clicked.emit(test_date)

    assert len(spy) == 1
    assert spy[0][0] == test_date


def test_event_calendar_set_lessons(app: QApplication) -> None:
    """setLessons should populate lessons_by_date dict."""
    calendar = EventCalendar()

    lesson1 = Lesson(
        id=1,
        title="Volleyball",
        sport_id=10,
        sport_name="Volleyball",
        facility_id=1,
        facility_name="Polyterrasse",
        start_at=datetime(2026, 5, 15, 18, 0),
        end_at=datetime(2026, 5, 15, 19, 30),
        enrollment_from=datetime(2026, 5, 1, 12, 0),
        enrollment_until=datetime(2026, 5, 14, 23, 59),
        status=LessonStatus.SIGNED_UP,
    )

    lesson2 = Lesson(
        id=2,
        title="Basketball",
        sport_id=11,
        sport_name="Basketball",
        facility_id=2,
        facility_name="Halle",
        start_at=datetime(2026, 5, 16, 19, 0),
        end_at=datetime(2026, 5, 16, 20, 30),
        enrollment_from=datetime(2026, 5, 1, 12, 0),
        enrollment_until=datetime(2026, 5, 15, 23, 59),
        status=LessonStatus.PENDING,
    )

    calendar.setLessons([lesson1, lesson2])

    assert date(2026, 5, 15) in calendar._lessons_by_date
    assert date(2026, 5, 16) in calendar._lessons_by_date
    assert len(calendar._lessons_by_date[date(2026, 5, 15)]) == 1
    assert len(calendar._lessons_by_date[date(2026, 5, 16)]) == 1


def test_event_calendar_multiple_lessons_same_day(app: QApplication) -> None:
    """Calendar should handle multiple lessons on the same day."""
    calendar = EventCalendar()

    lesson1 = Lesson(
        id=1,
        title="Morning Volleyball",
        sport_id=10,
        sport_name="Volleyball",
        facility_id=1,
        facility_name="Polyterrasse",
        start_at=datetime(2026, 5, 15, 9, 0),
        end_at=datetime(2026, 5, 15, 10, 30),
        enrollment_from=datetime(2026, 5, 1, 12, 0),
        enrollment_until=datetime(2026, 5, 14, 23, 59),
        status=LessonStatus.SIGNED_UP,
    )

    lesson2 = Lesson(
        id=2,
        title="Evening Basketball",
        sport_id=11,
        sport_name="Basketball",
        facility_id=2,
        facility_name="Halle",
        start_at=datetime(2026, 5, 15, 18, 0),
        end_at=datetime(2026, 5, 15, 19, 30),
        enrollment_from=datetime(2026, 5, 1, 12, 0),
        enrollment_until=datetime(2026, 5, 14, 23, 59),
        status=LessonStatus.PENDING,
    )

    calendar.setLessons([lesson1, lesson2])

    assert len(calendar._lessons_by_date[date(2026, 5, 15)]) == 2
