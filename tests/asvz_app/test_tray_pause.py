# ============================================================
# File:        tests/asvz_app/test_tray_pause.py
# Version:     0.1.0
# Description: Tests for the tray Pause/Resume toggle wiring.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QApplication

# We test the toggle logic without instantiating QSystemTrayIcon directly:
# instead we exercise the methods on a TrayIcon-like fake. The TrayIcon's
# internal state machine is what matters; the QSystemTrayIcon parent is just
# the OS bridge.
from asvz_app.tray import TrayIcon


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def tray(qapp):
    """Build a TrayIcon with mock callbacks. icon_path empty is OK on Win."""
    tray = TrayIcon(
        icon_path="",
        restore_cb=MagicMock(),
        pause_cb=MagicMock(),
        resume_cb=MagicMock(),
        quit_cb=MagicMock(),
    )
    yield tray
    tray.hide()


def test_tray_starts_unpaused(tray):
    assert tray.paused is False


def test_pause_clicked_calls_pause_cb(tray):
    tray._on_toggle_clicked()  # initial click -> pause
    tray._pause_cb.assert_called_once_with()
    assert tray.paused is True


def test_resume_clicked_calls_resume_cb(tray):
    tray._on_toggle_clicked()  # pause
    tray._on_toggle_clicked()  # resume
    tray._pause_cb.assert_called_once_with()
    tray._resume_cb.assert_called_once_with()
    assert tray.paused is False


def test_toggle_text_flips_between_pause_and_resume(tray):
    assert tray._toggle_action.text() == "Pause auto-signin"
    tray._on_toggle_clicked()
    assert tray._toggle_action.text() == "Resume auto-signin"
    tray._on_toggle_clicked()
    assert tray._toggle_action.text() == "Pause auto-signin"


def test_pause_callback_exception_does_not_flip_state(tray):
    tray._pause_cb.side_effect = RuntimeError("boom")
    tray._on_toggle_clicked()
    # still unpaused because the pause callback raised
    assert tray.paused is False


def test_main_window_pause_calls_scheduler_stop(qapp):
    """MainWindow._on_pause_clicked must invoke scheduler.stop()."""
    from asvz_app.app_controller import AppController
    from asvz_app.windows.main_window import MainWindow

    controller = AppController()
    scheduler = MagicMock()
    win = MainWindow(controller, scheduler=scheduler)
    try:
        win._on_pause_clicked()
        scheduler.stop.assert_called_once_with()

        win._on_resume_clicked()
        scheduler.start.assert_called_once_with()
    finally:
        if getattr(win, "tray", None) is not None:
            win.tray.hide()
        win.deleteLater()


def test_main_window_pause_with_no_scheduler_is_noop(qapp):
    from asvz_app.app_controller import AppController
    from asvz_app.windows.main_window import MainWindow

    controller = AppController()
    win = MainWindow(controller, scheduler=None)
    try:
        # Should not raise
        win._on_pause_clicked()
        win._on_resume_clicked()
    finally:
        if getattr(win, "tray", None) is not None:
            win.tray.hide()
        win.deleteLater()
