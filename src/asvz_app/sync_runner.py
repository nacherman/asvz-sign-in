# ============================================================
# File:        src/asvz_app/sync_runner.py
# Version:     0.1.0
# Description: Periodic SyncService driver used by the all-in-one GUI.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
from typing import Callable, Optional

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, QTimer, pyqtSignal

log = logging.getLogger(__name__)


def run_sync(services: dict) -> int:
    """Invoke SyncService.refresh_all_subscriptions; never raise.

    Returns the number of lessons refreshed (0 on error). Designed to run
    on a worker thread, so it must not touch any Qt widgets.
    """
    sync = services.get("sync_service")
    if sync is None:
        log.warning("sync_runner: no sync_service in graph")
        return 0
    try:
        n = sync.refresh_all_subscriptions()
        log.info("sync_runner: refreshed %s lessons", n)
        return int(n or 0)
    except Exception:
        log.exception("sync_runner: refresh failed")
        return 0


class _SyncSignals(QObject):
    """Signals emitted from the sync worker back to the GUI thread."""

    finished = pyqtSignal(int)


class SyncRunnable(QRunnable):
    """QRunnable wrapper around `run_sync` for QThreadPool dispatch."""

    def __init__(self, services: dict) -> None:
        super().__init__()
        self._services = services
        self.signals = _SyncSignals()

    def run(self) -> None:
        n = run_sync(self._services)
        try:
            self.signals.finished.emit(int(n))
        except Exception:
            log.exception("sync_runner: emit finished failed")


class PeriodicSync(QObject):
    """Drives SyncService on a QTimer; fans out via QThreadPool."""

    def __init__(
        self,
        services: dict,
        interval_seconds: int,
        on_done: Optional[Callable[[int], None]] = None,
        thread_pool: Optional[QThreadPool] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._services = services
        self._on_done = on_done
        self._pool = thread_pool or QThreadPool.globalInstance()
        self._timer = QTimer(self)
        self._timer.setInterval(int(interval_seconds) * 1000)
        self._timer.timeout.connect(self._tick)

    def start(self) -> None:
        log.info(
            "PeriodicSync: starting; interval=%s s", self._timer.interval() // 1000,
        )
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _tick(self) -> None:
        log.debug("PeriodicSync: tick — dispatching SyncRunnable")
        runnable = SyncRunnable(self._services)
        if self._on_done is not None:
            runnable.signals.finished.connect(self._on_done)
        self._pool.start(runnable)
