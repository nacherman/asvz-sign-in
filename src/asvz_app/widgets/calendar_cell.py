# ============================================================
# File:        src/asvz_app/widgets/calendar_cell.py
# Version:     0.1.0
# Description: Calendar lesson chip + month grid with status colours.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import calendar as _stdlib_calendar
from datetime import date, datetime, timezone
from enum import Enum
from typing import TYPE_CHECKING, Iterable
from zoneinfo import ZoneInfo

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

if TYPE_CHECKING:
    from asvz_core.models.lesson import Lesson


_LOCAL_TZ = ZoneInfo("Europe/Zurich")


class CalendarColor(str, Enum):
    """Colour classes for calendar lesson chips."""

    GREEN = "green"   # auto-signin armed and pending
    BLUE = "blue"     # already enrolled
    RED = "red"       # signup failed
    GREY = "grey"     # cancelled, past, or auto-signin off


COLOR_HEX: dict[CalendarColor, tuple[str, str]] = {
    CalendarColor.GREEN: ("#2da44e", "#ecfdf3"),
    CalendarColor.BLUE: ("#1f6feb", "#eff6ff"),
    CalendarColor.RED: ("#cf222e", "#fff4f4"),
    CalendarColor.GREY: ("#999999", "#f0f0f0"),
}


def classify_lesson(lesson: Lesson, *, now: datetime | None = None) -> CalendarColor:
    """Return the calendar colour class for ``lesson``.

    Precedence: FAILED > enrolled > cancelled / past / auto-off > green.
    """
    from asvz_core.models.lesson import LessonStatus

    if lesson.status == LessonStatus.FAILED:
        return CalendarColor.RED
    if getattr(lesson, "is_enrolled", False):
        return CalendarColor.BLUE
    if lesson.cancelled or lesson.status == LessonStatus.CANCELLED:
        return CalendarColor.GREY
    if now is None:
        now = datetime.now(timezone.utc)
    start = lesson.start_at
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    if start < now:
        return CalendarColor.GREY
    if not getattr(lesson, "auto_signin", False):
        return CalendarColor.GREY
    return CalendarColor.GREEN


def local_date(lesson: Lesson) -> date:
    """Local-time (Europe/Zurich) date of a lesson's ``start_at``."""
    sa = lesson.start_at
    if sa.tzinfo is None:
        return sa.date()
    return sa.astimezone(_LOCAL_TZ).date()


def lessons_by_day(lessons: Iterable[Lesson]) -> dict[date, list[Lesson]]:
    """Bucket lessons by local-time start date, sorted within each bucket."""
    buckets: dict[date, list[Lesson]] = {}
    for l in lessons:
        d = local_date(l)
        buckets.setdefault(d, []).append(l)
    for bucket in buckets.values():
        bucket.sort(key=lambda lsn: lsn.start_at)
    return buckets


class LessonChip(QFrame):
    """Small clickable chip representing one lesson inside a calendar cell."""

    clicked = pyqtSignal(int)  # lesson_id

    def __init__(self, lesson: Lesson, parent=None) -> None:
        super().__init__(parent)
        self._lesson_id = int(lesson.id)
        self.setObjectName("lessonChip")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        border, bg = COLOR_HEX[classify_lesson(lesson)]
        self.setStyleSheet(
            f"QFrame#lessonChip {{"
            f"  border-left: 3px solid {border};"
            f"  padding: 1px 4px;"
            f"  background-color: {bg};"
            f"  border-radius: 2px;"
            f"}}"
            f"QFrame#lessonChip:hover {{ background-color: #e8f0fe; }}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 1, 2, 1)
        layout.setSpacing(0)
        title = (lesson.title or "").strip() or "(untitled)"
        if len(title) > 28:
            title = title[:27] + "…"
        start_local = lesson.start_at
        if start_local and start_local.tzinfo is not None:
            start_local = start_local.astimezone(_LOCAL_TZ)
        time_part = start_local.strftime("%H:%M") if start_local else ""
        chip_label = QLabel(f"{time_part} {title}".strip())
        chip_label.setStyleSheet("font-size: 9px; font-weight: bold;")
        layout.addWidget(chip_label)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self._lesson_id)
            event.accept()
            return
        super().mousePressEvent(event)


class DashboardCalendar(QWidget):
    """Month grid showing one chip per matched lesson; click → lesson_clicked."""

    lesson_clicked = pyqtSignal(int)
    day_clicked = pyqtSignal(date)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("dashboardCalendar")
        self._lessons_by_date: dict[date, list[Lesson]] = {}
        now = datetime.now(_LOCAL_TZ)
        self._year = now.year
        self._month = now.month
        self._grid = QGridLayout(self)
        self._grid.setSpacing(2)
        self._build()

    def setLessons(self, lessons: Iterable[Lesson]) -> None:
        """Replace lessons and rebuild the grid."""
        self._lessons_by_date = lessons_by_day(lessons)
        self._build()

    def setMonth(self, year: int, month: int) -> None:
        """Show a different month."""
        self._year = year
        self._month = month
        self._build()

    def _build(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._grid.addWidget(self._build_nav(), 0, 0, 1, 7)
        for col, name in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")):
            lbl = QLabel(name)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet("font-weight: bold;")
            self._grid.addWidget(lbl, 1, col)
        cal = _stdlib_calendar.monthcalendar(self._year, self._month)
        for row, week in enumerate(cal, start=2):
            for col, day in enumerate(week):
                if day == 0:
                    self._grid.addWidget(QFrame(), row, col)
                    continue
                cell_date = date(self._year, self._month, day)
                self._grid.addWidget(self._build_cell(day, cell_date), row, col)

    def _build_nav(self) -> QFrame:
        nav = QHBoxLayout()
        prev_btn = QPushButton("<")
        prev_btn.setFixedWidth(28)
        prev_btn.clicked.connect(self._prev_month)
        nav.addWidget(prev_btn)
        title = QLabel(f"{_stdlib_calendar.month_name[self._month]} {self._year}")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-weight: bold; font-size: 13px;")
        nav.addWidget(title, 1)
        next_btn = QPushButton(">")
        next_btn.setFixedWidth(28)
        next_btn.clicked.connect(self._next_month)
        nav.addWidget(next_btn)
        holder = QFrame()
        holder.setLayout(nav)
        return holder

    def _build_cell(self, day: int, cell_date: date) -> QFrame:
        cell = QFrame()
        cell.setObjectName("calendarCell")
        cell.setStyleSheet(
            "QFrame#calendarCell {"
            "  border: 1px solid #ccc;"
            "  background-color: #fafafa;"
            "  border-radius: 4px;"
            "}"
        )
        cell.setMinimumHeight(80)
        layout = QVBoxLayout(cell)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(2)
        day_label = QLabel(str(day))
        day_label.setStyleSheet("font-weight: bold; font-size: 11px;")
        layout.addWidget(day_label)
        cell.mousePressEvent = lambda _e, d=cell_date: self.day_clicked.emit(d)
        lessons = self._lessons_by_date.get(cell_date, [])
        for lesson in lessons[:3]:
            chip = LessonChip(lesson, parent=cell)
            chip.clicked.connect(self.lesson_clicked.emit)
            layout.addWidget(chip)
        if len(lessons) > 3:
            more = QLabel(f"+{len(lessons) - 3} more")
            more.setStyleSheet("font-size: 9px; color: #666;")
            layout.addWidget(more)
        layout.addStretch()
        return cell

    def _prev_month(self) -> None:
        if self._month == 1:
            self._year -= 1
            self._month = 12
        else:
            self._month -= 1
        self._build()

    def _next_month(self) -> None:
        if self._month == 12:
            self._year += 1
            self._month = 1
        else:
            self._month += 1
        self._build()
