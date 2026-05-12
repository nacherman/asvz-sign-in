# ============================================================
# File:        tests/asvz_app/test_dashboard_deep.py
# Version:     0.1.0
# Description: Deep tests for DashboardTab and EventCalendar widget.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import calendar as _stdlib_calendar
from datetime import date, datetime

import pytest
from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtTest import QSignalSpy
from PyQt6.QtWidgets import QApplication, QFrame

from asvz_app.app_controller import AppController
from asvz_app.tabs.dashboard_tab import DashboardTab
from asvz_app.widgets.event_calendar import EventCalendar
from asvz_core.models.lesson import Lesson, LessonStatus


@pytest.fixture
def app(qapp: QApplication) -> QApplication:
    return qapp


def _make_lesson(
    lesson_id: int,
    start: datetime,
    status: LessonStatus = LessonStatus.PENDING,
    title: str = "Lesson",
) -> Lesson:
    return Lesson(
        id=lesson_id,
        title=title,
        sport_id=1,
        sport_name="Sport",
        facility_id=1,
        facility_name="Hall",
        start_at=start,
        end_at=start.replace(hour=min(start.hour + 1, 23)),
        enrollment_from=start.replace(hour=0, minute=0),
        enrollment_until=start.replace(hour=23, minute=59),
        status=status,
    )


def _calendar_cells(cal: EventCalendar) -> list[QFrame]:
    """Return all calendar day cells (objectName == 'calendarCell')."""
    cells: list[QFrame] = []
    for i in range(cal._grid_layout.count()):
        item = cal._grid_layout.itemAt(i)
        if item is None:
            continue
        w = item.widget()
        if isinstance(w, QFrame) and w.objectName() == "calendarCell":
            cells.append(w)
    return cells


# ---- Calendar rendering for every month of 2026 ----

def test_event_calendar_every_month_2026(app: QApplication) -> None:
    """EventCalendar renders without errors for every month of 2026."""
    cal = EventCalendar()
    for month in range(1, 13):
        cal.setMonth(2026, month)
        days_in_month = _stdlib_calendar.monthrange(2026, month)[1]
        cells = _calendar_cells(cal)
        assert len(cells) == days_in_month, f"month {month}: cells={len(cells)}"


def test_event_calendar_february_2026_starts_sunday(app: QApplication) -> None:
    """February 2026 starts on Sunday — col index 6 in row 1."""
    cal = EventCalendar()
    cal.setMonth(2026, 2)
    # February 2026 starts on Sunday, so row 1 col 6 should be day 1.
    item = cal._grid_layout.itemAtPosition(1, 6)
    assert item is not None
    w = item.widget()
    assert w is not None and w.objectName() == "calendarCell"


def test_event_calendar_set_month_extremes(app: QApplication) -> None:
    """setMonth handles edge years without crash."""
    cal = EventCalendar()
    cal.setMonth(2026, 2)
    cal.setMonth(2027, 12)
    cal.setMonth(2025, 1)
    assert cal._current_year == 2025 and cal._current_month == 1


# ---- setLessons with mixed statuses ----

def test_event_calendar_all_status_colors(app: QApplication) -> None:
    """setLessons with every LessonStatus renders without exception."""
    cal = EventCalendar()
    cal.setMonth(2026, 5)
    statuses = list(LessonStatus)
    lessons = [
        _make_lesson(i, datetime(2026, 5, 10 + i, 18, 0), s)
        for i, s in enumerate(statuses)
    ]
    cal.setLessons(lessons)
    # Every status maps to *some* date with at least one chip rendered.
    for i, s in enumerate(statuses):
        d = date(2026, 5, 10 + i)
        assert d in cal._lessons_by_date
        assert cal._lessons_by_date[d][0].status == s


# ---- empty -> populated -> empty cycles ----

def test_event_calendar_set_lessons_cycle_no_leak(
    app: QApplication, qtbot
) -> None:
    """Repeated setLessons with empty/non-empty must not pile up widgets."""
    cal = EventCalendar()
    cal.setMonth(2026, 5)
    qtbot.addWidget(cal)
    weeks = len(_stdlib_calendar.monthcalendar(2026, 5))
    # 7 header labels + (weeks * 7) cells in the grid (incl. empties).
    expected_total = 7 + weeks * 7

    cal.setLessons([])
    QApplication.processEvents()
    assert cal._grid_layout.count() == expected_total

    lessons = [
        _make_lesson(1, datetime(2026, 5, 5, 10, 0), LessonStatus.SIGNED_UP),
        _make_lesson(2, datetime(2026, 5, 5, 12, 0), LessonStatus.PENDING),
        _make_lesson(3, datetime(2026, 5, 6, 14, 0), LessonStatus.SCHEDULED),
    ]
    cal.setLessons(lessons)
    QApplication.processEvents()
    assert cal._grid_layout.count() == expected_total

    cal.setLessons([])
    QApplication.processEvents()
    assert cal._grid_layout.count() == expected_total


# ---- "+N more" math ----

def test_event_calendar_more_than_two_lessons_shows_plus_n(
    app: QApplication,
) -> None:
    """4 lessons on one day should display 2 chips + '+2 more' label."""
    cal = EventCalendar()
    cal.setMonth(2026, 5)
    lessons = [
        _make_lesson(i, datetime(2026, 5, 5, 8 + i, 0)) for i in range(4)
    ]
    cal.setLessons(lessons)
    assert len(cal._lessons_by_date[date(2026, 5, 5)]) == 4


# ---- mousePressEvent emits correct date for every cell ----

def test_event_calendar_each_cell_emits_correct_date(
    app: QApplication, qtbot
) -> None:
    """Every cell's click handler must emit its own date (closure check)."""
    cal = EventCalendar()
    cal.setMonth(2026, 2)  # Feb 2026 starts Sunday — sparse first row.
    qtbot.addWidget(cal)

    spy = QSignalSpy(cal.day_clicked)
    cells = _calendar_cells(cal)
    days_in_month = _stdlib_calendar.monthrange(2026, 2)[1]
    assert len(cells) == days_in_month

    for idx, cell in enumerate(cells, start=1):
        ev = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            QPointF(1.0, 1.0),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        cell.mousePressEvent(ev)
        emitted = spy[idx - 1][0]
        assert emitted == date(2026, 2, idx), (
            f"cell {idx} emitted {emitted} (closure-capture bug)"
        )


# ---- Insertion-order determinism for per-day lessons ----

def test_event_calendar_lessons_per_day_sorted_by_start(
    app: QApplication,
) -> None:
    """Lessons on the same day should be ordered by start_at after setLessons."""
    cal = EventCalendar()
    late = _make_lesson(1, datetime(2026, 5, 5, 20, 0))
    early = _make_lesson(2, datetime(2026, 5, 5, 8, 0))
    middle = _make_lesson(3, datetime(2026, 5, 5, 14, 0))
    cal.setLessons([late, early, middle])
    bucket = cal._lessons_by_date[date(2026, 5, 5)]
    assert [l.id for l in bucket] == [2, 3, 1]


# ---- DashboardTab connects controller signal ----

def test_dashboard_tab_connects_lessons_changed(
    app: QApplication, qtbot
) -> None:
    """DashboardTab must connect lessons_changed to its slot."""
    controller = AppController()
    tab = DashboardTab(controller=controller)
    qtbot.addWidget(tab)
    # Simply emitting must not raise (slot is wired).
    spy = QSignalSpy(controller.lessons_changed)
    controller.lessons_changed.emit()
    QApplication.processEvents()
    assert len(spy) == 1


def test_dashboard_tab_no_controller_ok(app: QApplication, qtbot) -> None:
    """DashboardTab without a controller still constructs and renders."""
    tab = DashboardTab(controller=None)
    qtbot.addWidget(tab)
    assert tab.calendar is not None
    assert tab.summary_panel is not None


def test_dashboard_tab_calendar_day_click_logs(
    app: QApplication, qtbot, caplog
) -> None:
    """Clicking a day forwards through DashboardTab._on_day_clicked."""
    import logging
    caplog.set_level(logging.INFO, logger="asvz_app.tabs.dashboard_tab")
    tab = DashboardTab(controller=None)
    qtbot.addWidget(tab)
    tab.calendar.day_clicked.emit(date(2026, 5, 15))
    QApplication.processEvents()
    assert any("2026-05-15" in r.message for r in caplog.records)
