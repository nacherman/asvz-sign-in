# ============================================================
# File:        src/asvz_app/widgets/lecture_card.py
# Version:     0.3.0
# Description: Reusable single-lesson row with status, auto, action.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from zoneinfo import ZoneInfo

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QWidget
from qfluentwidgets import SwitchButton

from asvz_core.models.lesson import Lesson, LessonStatus

from .signin_toggle import SigninToggle

_LOCAL_TZ = ZoneInfo("Europe/Zurich")


class LectureCard(QWidget):
    """Single lesson row: title, time, location, status, auto toggle, action."""

    signin_requested = pyqtSignal(int)  # lesson_id
    cancel_requested = pyqtSignal(int)  # lesson_id
    auto_toggled = pyqtSignal(int, bool)  # lesson_id, enabled

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._lesson: Lesson | None = None

        layout = QHBoxLayout()
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(12)

        self._title_label = QLabel()
        self._title_label.setStyleSheet("font-weight: bold; font-size: 12pt;")
        layout.addWidget(self._title_label)

        self._datetime_label = QLabel()
        self._datetime_label.setStyleSheet("font-size: 10pt; color: #888;")
        layout.addWidget(self._datetime_label)

        self._location_label = QLabel()
        self._location_label.setStyleSheet("font-size: 10pt; color: #888;")
        layout.addWidget(self._location_label)

        self._status_pill = QLabel()
        self._status_pill.setStyleSheet("padding: 2px 6px; border-radius: 3px;")
        layout.addWidget(self._status_pill)

        self._auto_switch = SwitchButton()
        self._auto_switch.checkedChanged.connect(self._on_auto_changed)
        layout.addWidget(self._auto_switch)

        self._action_button = SigninToggle()
        self._action_button.signin_clicked.connect(self._on_signin_clicked)
        self._action_button.cancel_clicked.connect(self._on_cancel_clicked)
        layout.addWidget(self._action_button)

        layout.addStretch()
        self.setLayout(layout)

    def setLesson(self, lesson: Lesson) -> None:
        """Set the lesson to display."""
        self._lesson = lesson
        start_local = lesson.start_at.astimezone(_LOCAL_TZ)
        end_local = lesson.end_at.astimezone(_LOCAL_TZ)
        self._title_label.setText(lesson.title)
        self._datetime_label.setText(
            f"{start_local.strftime('%a %H:%M')} – "
            f"{end_local.strftime('%H:%M')}"
        )
        self._location_label.setText(lesson.facility_name or "")

        self._update_status_pill()
        self._auto_switch.setChecked(lesson.auto_signin)
        self._action_button.setStatus(lesson.status)

    def _update_status_pill(self) -> None:
        """Update the status pill color and text."""
        if not self._lesson:
            return

        status = self._lesson.status
        status_text = status.value.replace("_", " ").title()
        self._status_pill.setText(status_text)

        status_colors = {
            LessonStatus.SIGNED_UP: "#2da44e",
            LessonStatus.SCHEDULED: "#1f6feb",
            LessonStatus.FAILED: "#cf222e",
            LessonStatus.CANCELLED: "#8b949e",
            LessonStatus.FULL: "#d4a72c",
            LessonStatus.PENDING: "#6e7681",
            LessonStatus.CLOSED: "#cf222e",
            LessonStatus.SKIPPED: "#8b949e",
        }
        color = status_colors.get(status, "#6e7681")
        self._status_pill.setProperty("status", status.value)
        self._status_pill.setStyleSheet(
            f"padding: 2px 6px; border-radius: 3px; "
            f"background-color: {color}; color: white; font-size: 9pt;"
        )

    def _on_auto_changed(self) -> None:
        """Handle auto-signin toggle change."""
        if self._lesson:
            self.auto_toggled.emit(self._lesson.id, self._auto_switch.isChecked())

    def _on_signin_clicked(self) -> None:
        """Handle sign-in button click."""
        if self._lesson:
            self.signin_requested.emit(self._lesson.id)

    def _on_cancel_clicked(self) -> None:
        """Handle cancel button click."""
        if self._lesson:
            self.cancel_requested.emit(self._lesson.id)
