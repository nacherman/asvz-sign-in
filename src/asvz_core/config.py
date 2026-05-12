# ============================================================
# File:        src/asvz_core/config.py
# Version:     0.4.0
# Description: Per-user/server data dir + scheduler tunables.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "ASVZ_SIGN_IN"
KEYRING_SERVICE = APP_NAME


def app_data_dir() -> Path:
    """Return the per-user/server application data dir (created if missing).

    Precedence (first match wins):
      1. ``ASVZ_SERVER_DATA_DIR`` — explicit override (server systemd unit,
         tests, debugging).
      2. **Portable mode** — if running as a PyInstaller-frozen exe,
         use ``<exe_dir>/data/<APP_NAME>``. This makes the install
         self-contained: copy the folder anywhere, it carries its own
         config/state with it. No environment variables or batch files
         required to give it to another user.
      3. ``APPDATA`` — Windows default for source/dev runs.
      4. ``XDG_DATA_HOME`` — Linux user fallback.
      5. ``~/.local/share`` — last-ditch fallback.
    """
    override = os.environ.get("ASVZ_SERVER_DATA_DIR")
    if override:
        return _ensure(Path(override) / APP_NAME)
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        return _ensure(exe_dir / "data" / APP_NAME)
    base = os.environ.get("APPDATA")
    if base:
        return _ensure(Path(base) / APP_NAME)
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")
    return _ensure(Path(base) / APP_NAME)


def _ensure(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    override = os.environ.get("ASVZ_SERVER_DB_PATH")
    return Path(override) if override else app_data_dir() / "state.db"


def log_dir() -> Path:
    override = os.environ.get("ASVZ_SERVER_LOG_DIR")
    base = Path(override) if override else app_data_dir() / "logs"
    base.mkdir(parents=True, exist_ok=True)
    return base


# === Scheduler tunables (preserved from previous version, unchanged) ========
# Imported by: asvz_core/scheduler/{engine,worker}.py,
#              asvz_core/services/signup_service.py,
#              tests/asvz_core/test_scheduler_*.py,
#              tests/asvz_core/test_signup_service.py,
#              scripts/_scheduler_e2e.py.
# Do not change any field names or default values without updating callers.

@dataclass(frozen=True)
class Defaults:
    """Tunables exposed to the UI and CLI."""

    poll_period_seconds: float = 0.25
    poll_period_critical_seconds: float = 0.02
    poll_period_hot_seconds: float = 0.01
    critical_window_pre_seconds: float = 60.0
    critical_window_post_seconds: float = 60.0
    hot_window_pre_seconds: float = 1.0
    hot_window_post_seconds: float = 1.0
    poll_window_seconds: int = 5 * 60
    preheat_lead_seconds: int = 60
    clock_skew_warn_seconds: float = 0.5
    max_concurrent_runners: int = 8
    sync_interval_seconds: int = 30 * 60
    # Fire-at-T0 retry policy (added 2026-05-10).
    attempt_log_every: int = 20
    auth_failure_streak_threshold: int = 5
    max_auth_refresh_attempts: int = 1
    # Tightened 2026-05-11 from 0.5 → 0.4. Empirical rate-limit floor is
    # 300-350 ms; 400 ms is the minimum spacing that passes 10/10 in a
    # burst test, giving ~50 ms safety margin while shaving 100 ms off
    # the retry path.
    not_yet_retry_seconds: float = 0.4
    rate_limit_default_cooldown_seconds: float = 11.0
    retryable_error_sleep_seconds: float = 0.5
    generic_error_sleep_seconds: float = 1.0
