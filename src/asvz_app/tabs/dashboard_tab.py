# ============================================================
# File:        src/asvz_app/tabs/dashboard_tab.py
# Version:     0.5.0
# Description: Dashboard with lesson-level calendar and detail dialog.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from PyQt6.QtCore import pyqtSlot
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from asvz_app.widgets.calendar_cell import DashboardCalendar, local_date

_LOCAL_TZ = ZoneInfo("Europe/Zurich")

if TYPE_CHECKING:
    from asvz_app.app_controller import AppController

log = logging.getLogger(__name__)


class DashboardTab(QWidget):
    """Calendar + today/tomorrow summary panel with click-to-detail."""

    def __init__(self, controller: AppController | None = None, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller

        self.calendar = DashboardCalendar()
        self.calendar.lesson_clicked.connect(self._on_lesson_clicked)
        self.calendar.day_clicked.connect(self._on_day_clicked)

        self.summary_panel = self._create_summary_panel()

        layout = QHBoxLayout(self)
        layout.addWidget(self.calendar, 1)
        layout.addWidget(self.summary_panel, 1)

        if self.controller:
            self.controller.lessons_changed.connect(self._on_lessons_changed)
            if hasattr(self.controller, "lesson_fetched"):
                self.controller.lesson_fetched.connect(self._on_lesson_fetched)
            if hasattr(self.controller, "signup_finished"):
                self.controller.signup_finished.connect(self._on_signup_finished)

        self._refresh_lessons()
        self._refresh_attempts()

    def _create_summary_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(8, 8, 8, 8)

        today_label = QLabel("Today")
        today_label.setStyleSheet("font-size: 14px; font-weight: bold;")
        layout.addWidget(today_label)
        self.today_list = self._create_lessons_list()
        layout.addWidget(self.today_list)

        tomorrow_label = QLabel("Tomorrow")
        tomorrow_label.setStyleSheet(
            "font-size: 14px; font-weight: bold; margin-top: 12px;"
        )
        layout.addWidget(tomorrow_label)
        self.tomorrow_list = self._create_lessons_list()
        layout.addWidget(self.tomorrow_list)

        attempts_label = QLabel("Recent Attempts")
        attempts_label.setStyleSheet(
            "font-size: 14px; font-weight: bold; margin-top: 12px;"
        )
        layout.addWidget(attempts_label)
        self.attempts_list = self._create_lessons_list()
        layout.addWidget(self.attempts_list)

        layout.addStretch()
        return panel

    @staticmethod
    def _create_lessons_list() -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMaximumHeight(150)
        container = QWidget()
        container.setLayout(QVBoxLayout())
        scroll.setWidget(container)
        return scroll

    @pyqtSlot(date)
    def _on_day_clicked(self, day: date) -> None:
        log.info("Day clicked: %s", day)
        if self.controller is None:
            return
        next_day = day + timedelta(days=1)
        lessons = self.controller.list_lessons_between(
            day.isoformat(), next_day.isoformat()
        )
        self._populate_list(self.today_list, [
            (l.start_at, l.title, l.facility_name) for l in lessons
        ])

    @pyqtSlot(int)
    def _on_lesson_clicked(self, lesson_id: int) -> None:
        """Open the lesson detail dialog for a clicked chip."""
        if self.controller is None:
            return
        lesson = next(
            (l for l in self.controller.list_all_lessons() if l.id == lesson_id),
            None,
        )
        if lesson is None:
            log.warning("lesson %s not found in repo for detail view", lesson_id)
            return
        from asvz_app.widgets.lesson_detail import LessonDetailDialog
        dlg = LessonDetailDialog(lesson, parent=self)
        dlg.auto_signin_toggled.connect(self.controller.set_auto_signin)
        dlg.signup_requested.connect(self.controller.sign_up_now)
        dlg.cancel_requested.connect(self.controller.cancel_signup)
        dlg.exec()

    @pyqtSlot()
    def _on_lessons_changed(self) -> None:
        log.debug("DashboardTab._on_lessons_changed: refreshing")
        self._refresh_lessons()
        self._refresh_attempts()

    @pyqtSlot(object)
    def _on_lesson_fetched(self, _lesson) -> None:
        """A lesson was fetched into the repo; refresh the calendar."""
        self._refresh_lessons()

    @pyqtSlot(int, str)
    def _on_signup_finished(self, _lesson_id: int, _outcome: str) -> None:
        """A signup attempt finished; refresh the recent-attempts panel."""
        self._refresh_attempts()

    def _refresh_lessons(self) -> None:
        if self.controller is None:
            log.debug("DashboardTab: no controller; skip refresh")
            return
        lessons = self.controller.list_all_lessons()
        log.debug("DashboardTab: %d lessons fetched", len(lessons))
        self.calendar.setLessons(lessons)
        today = datetime.now(_LOCAL_TZ).date()
        tomorrow = today + timedelta(days=1)
        today_items = [
            (l.start_at, l.title, l.facility_name)
            for l in lessons if local_date(l) == today
        ]
        tomorrow_items = [
            (l.start_at, l.title, l.facility_name)
            for l in lessons if local_date(l) == tomorrow
        ]
        self._populate_list(self.today_list, today_items)
        self._populate_list(self.tomorrow_list, tomorrow_items)

    @staticmethod
    def _populate_list(scroll_area: QScrollArea, items) -> None:
        container = scroll_area.widget()
        layout = container.layout()
        while layout.count():
            child = layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()
        if not items:
            empty = QLabel("(none)")
            empty.setStyleSheet("color:#888;")
            layout.addWidget(empty)
            return
        for start_at, title, facility in items:
            local = (
                start_at.astimezone(_LOCAL_TZ) if start_at.tzinfo else start_at
            )
            row = QLabel(f"{local.strftime('%H:%M')}  {title} — {facility}")
            row.setStyleSheet("padding:1px;")
            layout.addWidget(row)

    def _refresh_attempts(self) -> None:
        if self.controller is None or not hasattr(
            self.controller, "list_recent_attempts"
        ):
            return
        try:
            attempts = self.controller.list_recent_attempts(limit=20)
        except Exception:
            log.exception("DashboardTab: list_recent_attempts failed")
            attempts = []
        self._populate_attempts_list(self.attempts_list, attempts)

    @staticmethod
    def _populate_attempts_list(scroll_area: QScrollArea, attempts) -> None:
        container = scroll_area.widget()
        layout = container.layout()
        while layout.count():
            child = layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()
        if not attempts:
            empty = QLabel("(none)")
            empty.setStyleSheet("color:#888;")
            layout.addWidget(empty)
            return
        for att in attempts:
            fired = getattr(att, "fired_at", None)
            local = (
                fired.astimezone(_LOCAL_TZ)
                if fired is not None and fired.tzinfo
                else fired
            )
            ts = local.strftime("%H:%M:%S") if local is not None else "??:??:??"
            outcome = getattr(getattr(att, "outcome", None), "value", "?")
            http = getattr(att, "http_status", None) or "—"
            lesson_id = getattr(att, "lesson_id", "?")
            row = QLabel(
                f"{ts}  lesson {lesson_id}  {str(outcome).upper()}  {http}"
            )
            row.setStyleSheet("padding:1px;")
            layout.addWidget(row)
