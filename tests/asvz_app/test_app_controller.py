# ============================================================
# File:        tests/asvz_app/test_app_controller.py
# Version:     0.1.0
# Description: Tests for AppController signal emission and method calls.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import pytest
from PyQt6.QtWidgets import QApplication

from asvz_app.app_controller import AppController


@pytest.fixture
def app(qapp: QApplication) -> QApplication:
    """Fixture providing QApplication via pytest-qt."""
    return qapp


def test_app_controller_instantiates(app: QApplication) -> None:
    """AppController should instantiate without errors."""
    controller = AppController()
    assert controller is not None


def test_app_controller_has_signals(app: QApplication) -> None:
    """AppController should have all required signals."""
    controller = AppController()
    assert hasattr(controller, "lessons_changed")
    assert hasattr(controller, "subscription_added")
    assert hasattr(controller, "signup_finished")
    assert hasattr(controller, "auth_state_changed")
    assert hasattr(controller, "log_message")


def test_app_controller_has_methods(app: QApplication) -> None:
    """AppController should have all required public methods."""
    controller = AppController()
    assert hasattr(controller, "login")
    assert hasattr(controller, "add_subscription_from_link")
    assert hasattr(controller, "sign_up_now")
    assert hasattr(controller, "cancel_signup")
    assert hasattr(controller, "set_auto_signin")


def test_app_controller_thread_pool(app: QApplication) -> None:
    """AppController should have a QThreadPool for async work."""
    controller = AppController()
    assert controller.thread_pool is not None
