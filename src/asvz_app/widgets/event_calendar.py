# ============================================================
# File:        src/asvz_app/widgets/event_calendar.py
# Version:     0.3.0
# Description: Custom month-grid calendar with status-coloured cells.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import calendar
from datetime import date, datetime
from typing import TYPE_CHECKING

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QWidget,
    QGridLayout,
    QFrame,
    QLabel,
    QVBoxLayout,
)

if TYPE_CHECKING:
    from asvz_core.models.lesson import Lesson


class EventCalendar(QWidget):
    """7x6 grid month calendar with status-coloured cells and lesson chips."""

    day_clicked = pyqtSignal(date)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("eventCalendar")

        # Track lessons by date.
        self._lessons_by_date: dict[date, list[Lesson]] = {}
        self._current_year = datetime.now().year
        self._current_month = datetime.now().month

        self._grid_layout = QGridLayout()
        self.setLayout(self._grid_layout)

        self._build_calendar()

    def _build_calendar(self) -> None:
        """Build the 7x6 grid of cells."""
        # Clear existing.
        while self._grid_layout.count():
            item = self._grid_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        # Header row: Mon, Tue, ..., Sun.
        header_labels = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        for col, label_text in enumerate(header_labels):
            label = QLabel(label_text)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setStyleSheet("font-weight: bold;")
            self._grid_layout.addWidget(label, 0, col)

        # Days in month.
        cal = calendar.monthcalendar(self._current_year, self._current_month)
        for row, week in enumerate(cal, start=1):
            for col, day in enumerate(week):
                if day == 0:
                    # Empty cell from previous/next month.
                    empty = QFrame()
                    self._grid_layout.addWidget(empty, row, col)
                else:
                    # Create a cell for this day.
                    cell_date = date(self._current_year, self._current_month, day)
                    cell = self._create_cell(day, cell_date)
                    self._grid_layout.addWidget(cell, row, col)

    def _create_cell(self, day: int, cell_date: date) -> QFrame:
        """Create a single calendar cell."""
        cell = QFrame()
        cell.setObjectName("calendarCell")
        cell.setStyleSheet(
            """
            QFrame#calendarCell {
                border: 1px solid #ccc;
                background-color: #fafafa;
                border-radius: 4px;
            }
            QFrame#calendarCell:hover {
                background-color: #f0f0f0;
            }
            """
        )
        cell.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QVBoxLayout()
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(2)

        # Day number.
        day_label = QLabel(str(day))
        day_label.setStyleSheet("font-weight: bold; font-size: 12px;")
        layout.addWidget(day_label)

        # Lesson chips (simplified: just show a few).
        lessons = self._lessons_by_date.get(cell_date, [])
        for lesson in lessons[:2]:  # Show max 2 chips.
            chip = self._create_lesson_chip(lesson)
            layout.addWidget(chip)

        if len(lessons) > 2:
            more_label = QLabel(f"+{len(lessons) - 2} more")
            more_label.setStyleSheet("font-size: 9px; color: #666;")
            layout.addWidget(more_label)

        layout.addStretch()
        cell.setLayout(layout)

        # Connect click.
        cell.mousePressEvent = lambda e: self.day_clicked.emit(cell_date)

        return cell

    @staticmethod
    def _color_for(lesson: Lesson) -> tuple[str, str]:
        """Return (border_color, background_tint) for a lesson chip.

        Green   = will be signed in (auto-signin ON or already enrolled).
        Blue    = scheduled.
        Red     = signup failed.
        Grey    = lesson cancelled OR auto-signin OFF (manual only).
        """
        from asvz_core.models.lesson import LessonStatus

        if lesson.status == LessonStatus.FAILED:
            return ("#cf222e", "#fff4f4")
        if lesson.status == LessonStatus.CANCELLED or lesson.cancelled:
            return ("#999", "#f0f0f0")
        if lesson.status == LessonStatus.SIGNED_UP:
            return ("#2da44e", "#ecfdf3")
        if lesson.status == LessonStatus.SCHEDULED:
            return ("#1f6feb", "#eff6ff")
        if getattr(lesson, "auto_signin", False):
            return ("#2da44e", "#ecfdf3")  # PENDING + will sign in -> green
        return ("#999", "#f5f5f5")  # PENDING + manual -> grey

    def _create_lesson_chip(self, lesson: Lesson) -> QFrame:
        """Create a small lesson chip widget."""
        chip = QFrame()
        border_color, bg_color = self._color_for(lesson)
        chip.setStyleSheet(
            f"""
            QFrame {{
                border-left: 3px solid {border_color};
                padding: 2px 4px;
                background-color: {bg_color};
                border-radius: 2px;
            }}
            """
        )
        layout = QVBoxLayout()
        layout.setContentsMargins(2, 1, 2, 1)
        layout.setSpacing(0)
        title_label = QLabel(lesson.title)
        title_label.setStyleSheet("font-size: 9px; font-weight: bold;")
        layout.addWidget(title_label)
        chip.setLayout(layout)
        return chip

    def setMonth(self, year: int, month: int) -> None:
        """Change the displayed month."""
        self._current_year = year
        self._current_month = month
        self._build_calendar()

    def setLessons(self, lessons: list[Lesson]) -> None:
        """Update lessons and rebuild calendar.

        Lessons within the same day are sorted by ``start_at`` so the
        first two chips and the ``+N more`` count are deterministic
        regardless of incoming list order.
        """
        self._lessons_by_date.clear()
        for lesson in lessons:
            d = lesson.start_at.date()
            if d not in self._lessons_by_date:
                self._lessons_by_date[d] = []
            self._lessons_by_date[d].append(lesson)
        for bucket in self._lessons_by_date.values():
            bucket.sort(key=lambda lsn: lsn.start_at)
        self._build_calendar()
