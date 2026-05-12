# ============================================================
# File:        src/asvz_app/widgets/lesson_detail.py
# Version:     0.1.0
# Description: Lesson detail dialog with auto-signin toggle and signup actions.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

if TYPE_CHECKING:
    from asvz_core.models.lesson import Lesson

_LOCAL_TZ = ZoneInfo("Europe/Zurich")


def _fmt_dt(dt: datetime | None) -> str:
    """Format a datetime in local time, or '-' if missing."""
    if dt is None:
        return "-"
    if dt.tzinfo is None:
        local = dt
    else:
        local = dt.astimezone(_LOCAL_TZ)
    return local.strftime("%a %Y-%m-%d %H:%M")


class LessonDetailDialog(QDialog):
    """Modal dialog showing a lesson's details with action buttons."""

    auto_signin_toggled = pyqtSignal(int, bool)   # lesson_id, enabled
    signup_requested = pyqtSignal(int)            # lesson_id
    cancel_requested = pyqtSignal(int)            # lesson_id

    def __init__(self, lesson: Lesson, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._lesson = lesson
        self.setWindowTitle(lesson.title or "Lesson")
        self.setModal(True)
        self.setMinimumWidth(420)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)
        outer.setSpacing(10)

        # Optional cancelled banner.
        if lesson.cancelled:
            banner = QLabel("This lesson is cancelled.")
            banner.setStyleSheet(
                "background-color: #cf222e; color: white; padding: 6px 10px;"
                " border-radius: 3px; font-weight: bold;"
            )
            banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
            outer.addWidget(banner)

        # Title + sport.
        header = QLabel(lesson.title or "(untitled)")
        header.setStyleSheet("font-size: 14pt; font-weight: bold;")
        outer.addWidget(header)
        if lesson.sport_name:
            sport = QLabel(lesson.sport_name)
            sport.setStyleSheet("font-size: 10pt; color: #555;")
            outer.addWidget(sport)

        # Detail grid.
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.addRow("Facility:", QLabel(lesson.facility_name or "-"))
        form.addRow(
            "Starts:", QLabel(_fmt_dt(lesson.start_at)),
        )
        form.addRow(
            "Ends:", QLabel(_fmt_dt(lesson.end_at)),
        )
        form.addRow(
            "Enrollment opens:", QLabel(_fmt_dt(lesson.enrollment_from)),
        )
        form.addRow(
            "Enrollment closes:", QLabel(_fmt_dt(lesson.enrollment_until)),
        )
        places_text = f"{lesson.places_available} / {lesson.max_participants}"
        form.addRow("Places available:", QLabel(places_text))
        enrolled_text = "Yes" if lesson.is_enrolled else "No"
        form.addRow("Enrolled:", QLabel(enrolled_text))
        auto_text = "On" if lesson.auto_signin else "Off"
        self._auto_label = QLabel(auto_text)
        form.addRow("Auto-signin:", self._auto_label)
        outer.addLayout(form)

        # Action buttons.
        actions = QHBoxLayout()
        actions.setSpacing(8)

        self._toggle_btn = QPushButton(
            "Disable auto-signup" if lesson.auto_signin else "Enable auto-signup"
        )
        self._toggle_btn.clicked.connect(self._on_toggle_auto)
        actions.addWidget(self._toggle_btn)

        if lesson.is_enrolled:
            self._action_btn = QPushButton("Cancel signup")
            self._action_btn.clicked.connect(self._on_cancel_signup)
        else:
            self._action_btn = QPushButton("Sign up now")
            self._action_btn.clicked.connect(self._on_sign_up_now)
        if lesson.cancelled:
            self._action_btn.setEnabled(False)
        actions.addWidget(self._action_btn)

        actions.addStretch()
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        actions.addWidget(close_btn)
        outer.addLayout(actions)

    def _on_toggle_auto(self) -> None:
        new_state = not bool(self._lesson.auto_signin)
        self._lesson.auto_signin = new_state
        self._auto_label.setText("On" if new_state else "Off")
        self._toggle_btn.setText(
            "Disable auto-signup" if new_state else "Enable auto-signup"
        )
        self.auto_signin_toggled.emit(int(self._lesson.id), new_state)

    def _on_sign_up_now(self) -> None:
        self.signup_requested.emit(int(self._lesson.id))

    def _on_cancel_signup(self) -> None:
        self.cancel_requested.emit(int(self._lesson.id))
