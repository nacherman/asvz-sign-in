# ============================================================
# File:        tests/asvz_app/test_calendar_colors.py
# Version:     0.1.0
# Description: Calendar chip colors reflect auto-signin + status.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from PyQt6.QtWidgets import QApplication

from asvz_app.widgets.event_calendar import EventCalendar
from asvz_core.models.lesson import Lesson, LessonStatus


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _make(lid: int, *, status=LessonStatus.PENDING, auto=True, cancelled=False):
    now = datetime.now(timezone.utc)
    return Lesson(
        id=lid, title=f"L{lid}", sport_id=1, sport_name="Kondi",
        facility_id=1, facility_name="X",
        start_at=now, end_at=now + timedelta(hours=1),
        enrollment_from=now, enrollment_until=now + timedelta(hours=2),
        places_available=10, max_participants=20,
        is_enrolled=False, cancelled=cancelled,
        status=status, auto_signin=auto, raw={},
    )


def test_color_pending_auto_on_is_green(qapp):
    border, bg = EventCalendar._color_for(_make(1, auto=True))
    assert border == "#2da44e"


def test_color_pending_auto_off_is_grey(qapp):
    border, bg = EventCalendar._color_for(_make(2, auto=False))
    assert border == "#999"


def test_color_signed_up_is_green(qapp):
    border, bg = EventCalendar._color_for(_make(3, status=LessonStatus.SIGNED_UP))
    assert border == "#2da44e"


def test_color_failed_is_red(qapp):
    border, bg = EventCalendar._color_for(_make(4, status=LessonStatus.FAILED))
    assert border == "#cf222e"


def test_color_cancelled_status_is_grey(qapp):
    border, bg = EventCalendar._color_for(_make(5, status=LessonStatus.CANCELLED))
    assert border == "#999"


def test_color_lesson_cancelled_flag_overrides_to_grey(qapp):
    border, bg = EventCalendar._color_for(_make(6, auto=True, cancelled=True))
    assert border == "#999"


def test_color_scheduled_is_blue(qapp):
    border, bg = EventCalendar._color_for(_make(7, status=LessonStatus.SCHEDULED))
    assert border == "#1f6feb"
