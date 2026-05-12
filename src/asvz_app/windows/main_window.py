# ============================================================
# File:        src/asvz_app/windows/main_window.py
# Version:     0.6.0
# Description: FluentWindow shell with sidebar and minimize-to-tray.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSlot
from PyQt6.QtWidgets import QMainWindow, QSystemTrayIcon

try:
    from qfluentwidgets import FluentIcon, FluentWindow, NavigationItemPosition

    _HAS_FLUENT = True
except Exception:
    _HAS_FLUENT = False

try:
    from qfluentwidgets import InfoBar, InfoBarPosition

    _HAS_INFOBAR = True
except Exception:
    _HAS_INFOBAR = False


_OUTCOME_KINDS = {
    "success": "success",
    "full": "warning",
    "timeout": "warning",
    "auth_failed": "error",
    "error": "error",
    "cancelled": "info",
    "closed": "info",
}

_OUTCOME_TITLES = {
    "success": "Enrolled",
    "full": "Lesson full",
    "timeout": "Sign-up timed out",
    "auth_failed": "ASVZ login expired",
    "error": "Sign-up error",
    "cancelled": "Lesson cancelled",
    "closed": "Enrolment window closed",
}


def _classify_outcome_kind(outcome: str) -> str:
    """Map a SignupOutcome value to an InfoBar kind."""
    return _OUTCOME_KINDS.get(str(outcome).lower(), "info")


def _format_outcome_message(lesson_id: int, outcome: str) -> str:
    """Compose the body text shown in the InfoBar for an outcome."""
    out = str(outcome).lower()
    if out == "success":
        return f"Enrolled in lesson {lesson_id}."
    if out == "full":
        return f"Lesson {lesson_id} filled before we could enrol."
    if out == "auth_failed":
        return "ASVZ login expired — open Settings to re-authenticate."
    if out == "timeout":
        return f"Could not enrol in lesson {lesson_id} within the 5 min budget."
    if out == "cancelled":
        return f"Lesson {lesson_id} was cancelled."
    if out == "closed":
        return f"Enrolment for lesson {lesson_id} is closed."
    return f"Sign-up for lesson {lesson_id} ended with: {outcome}."


def _show_signup_infobar(kind: str, title: str, content: str, parent=None) -> None:
    """Show a QFluent InfoBar; degrade silently if the library is missing."""
    if not _HAS_INFOBAR or parent is None:
        log.info("infobar fallback: kind=%s title=%s content=%s", kind, title, content)
        return
    factory = {
        "success": InfoBar.success,
        "warning": InfoBar.warning,
        "error": InfoBar.error,
        "info": InfoBar.info,
    }.get(kind, InfoBar.info)
    try:
        factory(
            title=title, content=content,
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP_RIGHT,
            duration=5000,
            parent=parent,
        )
    except Exception:
        log.exception("InfoBar.%s failed", kind)

from asvz_app.tabs.add_lecture_tab import AddLectureTab
from asvz_app.tabs.dashboard_tab import DashboardTab
from asvz_app.tabs.lectures_tab import LecturesTab
from asvz_app.tabs.settings_tab import SettingsTab
from asvz_app.tabs.sports_tab import SportsTab
from asvz_app.tray import TrayIcon

log = logging.getLogger(__name__)

_BASE = FluentWindow if _HAS_FLUENT else QMainWindow


class MainWindow(_BASE):
    """Main app window with five tabs and a system tray."""

    def __init__(self, controller, parent=None, scheduler=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("ASVZ_SIGN_IN")
        self.resize(1200, 760)

        # Window icon — used by qfluentwidgets' custom header (so it
        # appears next to the title in the title bar) AND by Windows
        # for the taskbar entry. QApplication.setWindowIcon alone is
        # not enough for the FluentWindow header.
        from PyQt6.QtGui import QIcon
        _icon_path = Path(__file__).resolve().parent.parent / "assets" / "icon.ico"
        if not _icon_path.exists():
            import sys
            _icon_path = Path(getattr(sys, "_MEIPASS", "")) / "asvz_app" / "assets" / "icon.ico"
        if _icon_path.exists():
            self.setWindowIcon(QIcon(str(_icon_path)))
        self._controller = controller
        self.controller = controller
        self._scheduler = scheduler
        self._force_quit = False

        self.dashboard = DashboardTab(self._controller, self)
        self.dashboard.setObjectName("dashboard_tab")
        self.lectures = LecturesTab(self._controller, self)
        self.lectures.setObjectName("lectures_tab")
        self.sports = SportsTab(self._controller, self)
        self.sports.setObjectName("sports_tab")
        self.add_lecture = AddLectureTab(self._controller, self)
        self.add_lecture.setObjectName("add_lecture_tab")
        self.settings = SettingsTab(self._controller, self)
        self.settings.setObjectName("settings_tab")

        if _HAS_FLUENT:
            self.addSubInterface(self.dashboard, FluentIcon.HOME, "Dashboard")
            self.addSubInterface(self.lectures, FluentIcon.BOOK_SHELF, "Lectures")
            self.addSubInterface(self.sports, FluentIcon.GAME, "Sports types")
            self.addSubInterface(self.add_lecture, FluentIcon.ADD, "Add lecture")
            self.addSubInterface(
                self.settings, FluentIcon.SETTING, "Settings",
                NavigationItemPosition.BOTTOM,
            )

        # Tray icon only makes sense when there's a local scheduler to
        # keep running. In interface mode (scheduler=None) the desktop
        # is a remote viewer with no background work, so showing a tray
        # icon misleadingly implies otherwise.
        self.tray = None
        if scheduler is not None:
            icon_path = str(
                Path(__file__).resolve().parent.parent / "assets" / "icon.ico",
            )
            try:
                self.tray = TrayIcon(
                    icon_path,
                    restore_cb=self.show_normal,
                    pause_cb=self._on_pause_clicked,
                    resume_cb=self._on_resume_clicked,
                    quit_cb=self._quit_app,
                )
                self.tray.show()
            except Exception:
                log.exception("could not initialize tray icon; minimize-to-tray disabled")
                self.tray = None

        # Surface every signup outcome as an InfoBar at top-right.
        if hasattr(self._controller, "signup_finished"):
            try:
                self._controller.signup_finished.connect(self._on_signup_outcome)
            except Exception:
                log.exception("could not connect signup_finished to MainWindow")

    def show_normal(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _on_pause_clicked(self) -> None:
        if self._scheduler is None:
            log.info("pause auto-signin requested (no scheduler bound)")
            return
        try:
            self._scheduler.stop()
            log.info("auto-signin paused (scheduler.stop)")
        except Exception:
            log.exception("scheduler.stop failed during pause")

    def _on_resume_clicked(self) -> None:
        if self._scheduler is None:
            log.info("resume auto-signin requested (no scheduler bound)")
            return
        try:
            self._scheduler.start()
            log.info("auto-signin resumed (scheduler.start)")
        except Exception:
            log.exception("scheduler.start failed during resume")

    @pyqtSlot(int, str)
    def _on_signup_outcome(self, lesson_id: int, outcome: str) -> None:
        """Fan a signup outcome out as a top-right InfoBar."""
        kind = _classify_outcome_kind(outcome)
        title = _OUTCOME_TITLES.get(
            str(outcome).lower(), f"Sign-up: {outcome}",
        )
        content = _format_outcome_message(int(lesson_id), str(outcome))
        log.info(
            "signup outcome: lesson=%s outcome=%s kind=%s",
            lesson_id, outcome, kind,
        )
        _show_signup_infobar(kind, title, content, parent=self)

    def _quit_app(self) -> None:
        self._force_quit = True
        self.close()

    def closeEvent(self, event) -> None:
        """Close-X behaviour depends on mode:

        - **All-in-one mode** (``scheduler`` injected): minimize to tray.
          The local SignupScheduler is the only thing that will fire at
          T0; killing the process kills the bot. Keeping it in the tray
          preserves the user's quit intent while letting the scheduler
          keep ticking.

        - **Interface mode** (``scheduler is None``): quit cleanly. The
          server runs the bot autonomously; the desktop is a remote
          viewer with nothing to keep alive when the user closes it.
          Previously this dropped to the tray too, which made it look
          like the desktop was doing background signup work — it wasn't.
        """
        if self._force_quit or self.tray is None or self._scheduler is None:
            event.accept()
            from PyQt6.QtWidgets import QApplication
            QApplication.quit()
            return
        event.ignore()
        self.hide()
        if hasattr(self.tray, "notify"):
            self.tray.notify("ASVZ_SIGN_IN", "Still running in the system tray.")
