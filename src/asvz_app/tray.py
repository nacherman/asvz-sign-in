# ============================================================
# File:        src/asvz_app/tray.py
# Version:     0.4.0
# Description: System-tray icon with status, actions, balloons.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

log = logging.getLogger(__name__)


class TrayIcon(QSystemTrayIcon):
    """Tray icon with restore, pause/resume toggle, quit, and balloons."""

    def __init__(self, icon_path: str, restore_cb, pause_cb, resume_cb=None,
                 quit_cb=None) -> None:
        super().__init__(QIcon(icon_path))
        self._restore_cb = restore_cb
        self._pause_cb = pause_cb
        self._resume_cb = resume_cb
        self._quit_cb = quit_cb or QApplication.instance().quit
        self._paused = False

        menu = QMenu()
        menu.addAction("Restore", self._restore_cb)
        self._toggle_action = menu.addAction(
            "Pause auto-signin", self._on_toggle_clicked,
        )
        menu.addSeparator()
        menu.addAction("Quit", self._quit_cb)
        self.setContextMenu(menu)
        self.setToolTip("ASVZ_SIGN_IN")
        self.activated.connect(self._on_activated)

    @property
    def paused(self) -> bool:
        return self._paused

    def _on_toggle_clicked(self) -> None:
        """Toggle between Pause and Resume states."""
        if self._paused:
            self._do_resume()
        else:
            self._do_pause()

    def _do_pause(self) -> None:
        try:
            self._pause_cb()
        except Exception:
            log.exception("tray: pause callback failed")
            return
        self._paused = True
        self._toggle_action.setText("Resume auto-signin")
        self.setToolTip("ASVZ_SIGN_IN (paused)")
        log.info("tray: auto-signin paused")

    def _do_resume(self) -> None:
        if self._resume_cb is None:
            log.warning("tray: resume requested but no resume callback wired")
            return
        try:
            self._resume_cb()
        except Exception:
            log.exception("tray: resume callback failed")
            return
        self._paused = False
        self._toggle_action.setText("Pause auto-signin")
        self.setToolTip("ASVZ_SIGN_IN")
        log.info("tray: auto-signin resumed")

    def _on_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._restore_cb()

    def notify(self, title: str, message: str, msecs: int = 4000) -> None:
        """Show a balloon. Wraps QSystemTrayIcon.showMessage."""
        super().showMessage(title, message, QSystemTrayIcon.MessageIcon.Information, msecs)
