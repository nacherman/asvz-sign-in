# ============================================================
# File:        tests/asvz_app/test_sync_runner.py
# Version:     0.1.0
# Description: Tests for the periodic SyncService driver in the all-in-one GUI.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import QThreadPool
from PyQt6.QtWidgets import QApplication

from asvz_app.sync_runner import PeriodicSync, SyncRunnable, run_sync


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def test_run_sync_invokes_refresh_all_subscriptions():
    sync = MagicMock()
    sync.refresh_all_subscriptions.return_value = 3
    services = {"sync_service": sync}
    n = run_sync(services)
    sync.refresh_all_subscriptions.assert_called_once_with()
    assert n == 3


def test_run_sync_swallows_exceptions_and_returns_zero():
    sync = MagicMock()
    sync.refresh_all_subscriptions.side_effect = RuntimeError("network fail")
    services = {"sync_service": sync}
    n = run_sync(services)
    assert n == 0


def test_run_sync_returns_zero_when_no_sync_service():
    n = run_sync({})
    assert n == 0


def test_run_sync_returns_zero_when_refresh_returns_none():
    sync = MagicMock()
    sync.refresh_all_subscriptions.return_value = None
    n = run_sync({"sync_service": sync})
    assert n == 0


def test_sync_runnable_emits_finished_signal(qapp, qtbot):
    sync = MagicMock()
    sync.refresh_all_subscriptions.return_value = 5
    services = {"sync_service": sync}
    runnable = SyncRunnable(services)
    with qtbot.waitSignal(runnable.signals.finished, timeout=1000) as blocker:
        QThreadPool.globalInstance().start(runnable)
    assert blocker.args == [5]
    sync.refresh_all_subscriptions.assert_called_once_with()


def test_periodic_sync_constructs_with_interval(qapp):
    services = {"sync_service": MagicMock()}
    periodic = PeriodicSync(services, interval_seconds=1800)
    assert periodic._timer.interval() == 1800 * 1000
    assert not periodic._timer.isActive()


def test_periodic_sync_start_activates_timer(qapp):
    services = {"sync_service": MagicMock()}
    periodic = PeriodicSync(services, interval_seconds=300)
    periodic.start()
    try:
        assert periodic._timer.isActive()
    finally:
        periodic.stop()
    assert not periodic._timer.isActive()


def test_periodic_sync_tick_dispatches_runnable(qapp, qtbot):
    sync = MagicMock()
    sync.refresh_all_subscriptions.return_value = 2
    services = {"sync_service": sync}
    received: list[int] = []
    periodic = PeriodicSync(
        services, interval_seconds=10, on_done=received.append,
    )
    # Fire manually so we don't have to wait for the timer.
    periodic._tick()
    qtbot.waitUntil(lambda: received == [2], timeout=2000)
    sync.refresh_all_subscriptions.assert_called_once_with()
