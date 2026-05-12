# ============================================================
# File:        tests/asvz_app/test_signin_toggle.py
# Version:     0.1.0
# Description: Tests for the SigninToggle widget.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from asvz_core.models.lesson import LessonStatus
from asvz_app.widgets.signin_toggle import SigninToggle


def test_signin_toggle_pending_state(qtbot):
    """SigninToggle shows 'Sign in now' for PENDING status."""
    toggle = SigninToggle()
    qtbot.addWidget(toggle)

    toggle.setStatus(LessonStatus.PENDING)
    assert toggle._button.text() == "Sign in now"
    assert toggle._button.isEnabled()


def test_signin_toggle_signed_up_state(qtbot):
    """SigninToggle shows 'Cancel' for SIGNED_UP status."""
    toggle = SigninToggle()
    qtbot.addWidget(toggle)

    toggle.setStatus(LessonStatus.SIGNED_UP)
    assert toggle._button.text() == "Cancel"
    assert toggle._button.isEnabled()


def test_signin_toggle_failed_state(qtbot):
    """SigninToggle shows disabled '—' for FAILED status."""
    toggle = SigninToggle()
    qtbot.addWidget(toggle)

    toggle.setStatus(LessonStatus.FAILED)
    assert toggle._button.text() == "—"
    assert not toggle._button.isEnabled()


def test_signin_toggle_emits_signin_signal(qtbot):
    """SigninToggle emits signin_clicked for PENDING status."""
    toggle = SigninToggle()
    qtbot.addWidget(toggle)

    toggle.setStatus(LessonStatus.PENDING)

    with qtbot.waitSignal(toggle.signin_clicked):
        toggle._button.click()


def test_signin_toggle_emits_cancel_signal(qtbot):
    """SigninToggle emits cancel_clicked for SIGNED_UP status."""
    toggle = SigninToggle()
    qtbot.addWidget(toggle)

    toggle.setStatus(LessonStatus.SIGNED_UP)

    with qtbot.waitSignal(toggle.cancel_clicked):
        toggle._button.click()
