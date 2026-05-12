# ============================================================
# File:        tests/asvz_app/test_main_window_smoke.py
# Version:     0.1.0
# Description: Smoke test for MainWindow instantiation via pytest-qt.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import pytest
from PyQt6.QtWidgets import QApplication

from asvz_app.app_controller import AppController
from asvz_app.windows.main_window import MainWindow


@pytest.fixture
def app(qapp: QApplication) -> QApplication:
    """Fixture providing QApplication via pytest-qt."""
    return qapp


def test_main_window_instantiates(app: QApplication) -> None:
    """MainWindow should instantiate without errors."""
    controller = AppController()
    window = MainWindow(controller)
    assert window is not None
    assert window.windowTitle() == "ASVZ_SIGN_IN"


def test_main_window_has_tabs(app: QApplication) -> None:
    """MainWindow should have all five tabs."""
    controller = AppController()
    window = MainWindow(controller)
    assert window.dashboard is not None
    assert window.lectures is not None
    assert window.sports is not None
    assert window.add_lecture is not None
    assert window.settings is not None


def test_main_window_has_controller(app: QApplication) -> None:
    """MainWindow should hold a reference to AppController."""
    controller = AppController()
    window = MainWindow(controller)
    assert window.controller is controller
