# ============================================================
# File:        tests/asvz_app/test_signup_outcome_notification.py
# Version:     0.1.0
# Description: Scheduler on_finished routes outcomes to AppController + InfoBar.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from unittest.mock import MagicMock

import pytest


def test_app_controller_notify_signup_finished_emits_signal(qapp):
    """notify_signup_finished must emit signup_finished(lesson_id, outcome)."""
    from asvz_app.app_controller import AppController

    ctrl = AppController()
    received: list[tuple[int, str]] = []
    ctrl.signup_finished.connect(lambda i, o: received.append((int(i), str(o))))

    ctrl.notify_signup_finished(123, "success")
    assert received == [(123, "success")]


def test_app_controller_notify_accepts_enum_outcome(qapp):
    """Enum values are normalised to their `.value` string."""
    from asvz_app.app_controller import AppController
    from asvz_core.scheduler.worker import SignupOutcome

    ctrl = AppController()
    received: list[tuple[int, str]] = []
    ctrl.signup_finished.connect(lambda i, o: received.append((int(i), str(o))))

    ctrl.notify_signup_finished(7, SignupOutcome.AUTH_FAILED)
    assert received == [(7, "auth_failed")]


def test_main_window_shows_infobar_on_success(qapp, monkeypatch):
    """MainWindow listens for signup_finished and pops an InfoBar."""
    from asvz_app.app_controller import AppController
    from asvz_app.windows.main_window import MainWindow

    captured: list[tuple[str, str, str]] = []

    def fake_show(kind, title, content, parent=None, **_kw):
        captured.append((kind, title, content))

    import asvz_app.windows.main_window as mw
    monkeypatch.setattr(mw, "_show_signup_infobar", fake_show)

    ctrl = AppController()
    win = MainWindow(ctrl)
    try:
        ctrl.notify_signup_finished(42, "success")
        # Drain Qt's queued signal connections.
        qapp.processEvents()
        assert any(kind == "success" for kind, _t, _c in captured), (
            f"no success infobar fired, got {captured}"
        )
    finally:
        if getattr(win, "tray", None) is not None:
            win.tray.hide()
        win.deleteLater()


@pytest.mark.parametrize(
    "outcome,expected_kind",
    [
        ("success", "success"),
        ("full", "warning"),
        ("auth_failed", "error"),
        ("timeout", "warning"),
        ("error", "error"),
        ("cancelled", "info"),
        ("closed", "info"),
    ],
)
def test_show_signup_infobar_kind_for_each_outcome(qapp, outcome, expected_kind):
    """The classifier in main_window picks the right InfoBar kind."""
    from asvz_app.windows.main_window import _classify_outcome_kind
    assert _classify_outcome_kind(outcome) == expected_kind


def test_service_graph_wires_on_finished_to_controller(qapp, tmp_path, monkeypatch):
    """build_service_graph(..., controller=...) connects on_finished."""
    monkeypatch.setenv("ASVZ_SERVER_DATA_DIR", str(tmp_path))
    import keyring as _kr
    monkeypatch.setattr(_kr, "get_password", lambda *_a, **_kw: None)
    monkeypatch.setattr(_kr, "set_password", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        _kr, "delete_password", lambda *_a, **_kw: None, raising=False,
    )

    from asvz_app.app_controller import AppController
    from asvz_app.service_graph import build_service_graph

    ctrl = AppController()
    received: list[tuple[int, str]] = []
    ctrl.signup_finished.connect(lambda i, o: received.append((int(i), str(o))))

    services = build_service_graph(controller=ctrl)
    try:
        # Simulate the scheduler firing its completion callback.
        services["scheduler"]._on_finished(99, "success")
        qapp.processEvents()
        assert received == [(99, "success")]
    finally:
        services["scheduler"].stop()
        services["db"].close()
