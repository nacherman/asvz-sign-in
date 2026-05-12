# ============================================================
# File:        src/asvz_app/tabs/add_lecture_tab.py
# Version:     0.3.0
# Description: Paste-link → preview → filter calibration → save.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
import re

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QFormLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import PrimaryPushButton, SwitchButton

from asvz_core.models.lesson import Lesson
from asvz_core.models.subscription import LessonFilter

from asvz_app.widgets.filter_editor import FilterEditor
from asvz_app.widgets.lecture_card import LectureCard

log = logging.getLogger(__name__)

_LESSON_ID_RE = re.compile(r"lessons/(\d+)")


class AddLectureTab(QWidget):
    """Form to add a subscription: fetch → preview → filter → save."""

    fetch_clicked = pyqtSignal(str)  # url
    added = pyqtSignal(int)  # subscription_id (or seed lesson id)

    def __init__(self, controller=None, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        layout = QVBoxLayout()
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        form = QFormLayout()

        self._url_input = QLineEdit()
        self._url_input.setPlaceholderText("Paste lesson URL here")
        self._fetch_button = PrimaryPushButton("Fetch")
        self._fetch_button.clicked.connect(self._on_fetch_clicked)

        url_row = QWidget()
        url_layout = QVBoxLayout()
        url_layout.setContentsMargins(0, 0, 0, 0)
        url_layout.addWidget(self._url_input)
        url_layout.addWidget(self._fetch_button)
        url_row.setLayout(url_layout)
        form.addRow("Lesson URL", url_row)

        self._preview_card = LectureCard()
        self._preview_card.setVisible(False)
        layout.addLayout(form)
        layout.addWidget(self._preview_card)

        form2 = QFormLayout()

        self._timeframe_input = QLineEdit()
        self._timeframe_input.setPlaceholderText("e.g., '4 weeks', 'until 30 June'")
        self._timeframe_input.setText("4 weeks")
        form2.addRow("Timeframe", self._timeframe_input)

        self._filter_editor = FilterEditor()
        self._filter_editor.changed.connect(self._on_filter_changed)
        form2.addRow("Filter", self._filter_editor)

        self._preview_count_label = QLabel("N/A")
        form2.addRow("Preview", self._preview_count_label)

        self._auto_switch = SwitchButton()
        self._auto_switch.setChecked(True)
        form2.addRow("Auto sign-in by default", self._auto_switch)

        layout.addLayout(form2)

        self._add_button = PrimaryPushButton("Add subscription")
        self._add_button.clicked.connect(self._on_add_clicked)
        layout.addWidget(self._add_button)

        self._status_label = QLabel("")
        self._status_label.setStyleSheet("color: #cf222e; font-size: 10pt;")
        layout.addWidget(self._status_label)

        layout.addStretch()
        self.setLayout(layout)

        self._seed_lesson: Lesson | None = None

        if controller is not None and hasattr(
            controller, "add_subscription_from_link"
        ):
            self.added.connect(self._on_added_call_controller)

        if controller is not None and hasattr(controller, "fetch_lesson"):
            self.fetch_clicked.connect(controller.fetch_lesson)
            log.debug("AddLectureTab: fetch_clicked wired -> controller.fetch_lesson")
        if controller is not None and hasattr(controller, "lesson_fetched"):
            controller.lesson_fetched.connect(self._on_lesson_fetched)
            log.debug("AddLectureTab: listening for controller.lesson_fetched")
        if controller is not None and hasattr(controller, "fetch_failed"):
            controller.fetch_failed.connect(self._on_fetch_failed)

    @staticmethod
    def _extract_lesson_id(url: str) -> int | None:
        """Return numeric lesson id from a schalter.asvz.ch URL, or None."""
        if not url:
            return None
        m = _LESSON_ID_RE.search(url)
        return int(m.group(1)) if m else None

    def setSeedLesson(self, lesson: Lesson) -> None:
        """Set the fetched lesson and show preview (Europe/Zurich-local)."""
        from zoneinfo import ZoneInfo
        self._seed_lesson = lesson
        self._preview_card.setLesson(lesson)
        self._preview_card.setVisible(True)
        self._status_label.setText("")

        local_start = lesson.start_at.astimezone(ZoneInfo("Europe/Zurich")) \
            if lesson.start_at.tzinfo else lesson.start_at
        filter_obj = LessonFilter(
            sport_id=lesson.sport_id,
            sport_name=lesson.sport_name,
            weekday=local_start.weekday(),
            start_time=local_start.time(),
            facility_id=lesson.facility_id,
            facility_name=lesson.facility_name,
        )
        self._filter_editor.setSeed(filter_obj)
        self._preview_count_label.setText("1 lesson (seed)")

    def _on_fetch_clicked(self) -> None:
        """Validate URL, then emit fetch signal."""
        url = self._url_input.text().strip()
        log.debug("Fetch clicked: url=%r", url)
        if not url:
            self._status_label.setText("Please paste a lesson URL first.")
            return
        if self._extract_lesson_id(url) is None:
            self._status_label.setText(
                "URL does not look like a lesson link "
                "(expected '.../lessons/<id>')."
            )
            return
        self._status_label.setText("Fetching lesson…")
        self.fetch_clicked.emit(url)

    def _on_lesson_fetched(self, lesson) -> None:
        """Receive lesson from controller and populate preview."""
        log.debug("AddLectureTab._on_lesson_fetched id=%s", getattr(lesson, "id", None))
        if lesson is None:
            self._status_label.setText("Lesson not found.")
            return
        self.setSeedLesson(lesson)

    def _on_fetch_failed(self, message: str) -> None:
        log.debug("AddLectureTab._on_fetch_failed: %s", message)
        self._status_label.setText(message)

    def _on_filter_changed(self, filter_obj: LessonFilter) -> None:
        """Update preview count when filter changes."""
        self._preview_count_label.setText("Updating...")

    def _on_add_clicked(self) -> None:
        """Validate and emit added signal."""
        if self._seed_lesson is None:
            self._status_label.setText(
                "Please fetch a lesson first before adding a subscription."
            )
            return
        self._status_label.setText("")
        self.added.emit(self._seed_lesson.id)

    def _on_added_call_controller(self, _sub_id: int) -> None:
        """Forward to controller.add_subscription_from_link if wired."""
        ctrl = self.controller
        if ctrl is None or not hasattr(ctrl, "add_subscription_from_link"):
            return
        url = self._url_input.text().strip()
        filter_obj = self.getFilter()
        log.debug(
            "AddLectureTab dispatching add_subscription_from_link: filter=%r auto=%s",
            filter_obj, self.getAutoSignin(),
        )
        try:
            ctrl.add_subscription_from_link(
                url, self.getTimeframe(), filter_obj, self.getAutoSignin(),
            )
        except Exception:  # pragma: no cover - defensive
            self._status_label.setText("Controller call failed; see logs.")

    def getTimeframe(self) -> str:
        """Return timeframe string."""
        return self._timeframe_input.text()

    def getFilter(self) -> LessonFilter:
        """Return current filter."""
        return self._filter_editor.filter()

    def getAutoSignin(self) -> bool:
        """Return auto signin setting."""
        return self._auto_switch.isChecked()
