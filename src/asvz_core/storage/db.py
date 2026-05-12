# ============================================================
# File:        src/asvz_core/storage/db.py
# Version:     0.2.2
# Description: SQLite connection + schema migrations.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

from asvz_core.config import db_path

log = logging.getLogger(__name__)

_SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS subscriptions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        seed_lesson_id INTEGER,
        filter_json TEXT NOT NULL,
        timeframe_end TEXT NOT NULL,
        auto_signin INTEGER NOT NULL DEFAULT 1,
        notes TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS lessons (
        id INTEGER PRIMARY KEY,
        subscription_id INTEGER REFERENCES subscriptions(id) ON DELETE CASCADE,
        sport_id INTEGER,
        sport_name TEXT,
        facility_id INTEGER,
        facility_name TEXT,
        start_at TEXT NOT NULL,
        end_at TEXT NOT NULL,
        enrollment_from TEXT NOT NULL,
        enrollment_until TEXT NOT NULL,
        status TEXT NOT NULL,
        auto_signin INTEGER NOT NULL DEFAULT 1,
        cancelled INTEGER NOT NULL DEFAULT 0,
        is_enrolled INTEGER NOT NULL DEFAULT 0,
        places_available INTEGER NOT NULL DEFAULT 0,
        max_participants INTEGER NOT NULL DEFAULT 0,
        raw_json TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS attempts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lesson_id INTEGER REFERENCES lessons(id) ON DELETE CASCADE,
        fired_at TEXT NOT NULL,
        outcome TEXT NOT NULL,
        http_status INTEGER,
        response_excerpt TEXT,
        duration_ms INTEGER
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_lessons_start_at ON lessons(start_at)",
    "CREATE INDEX IF NOT EXISTS idx_attempts_lesson ON attempts(lesson_id, fired_at)",
]

# Backfill columns added after the initial schema. Each ALTER fails harmlessly
# on a fresh DB (column already present) — we ignore that one error per column.
_LESSON_COLUMN_ADDS = [
    "ALTER TABLE lessons ADD COLUMN cancelled INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE lessons ADD COLUMN is_enrolled INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE lessons ADD COLUMN places_available INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE lessons ADD COLUMN max_participants INTEGER NOT NULL DEFAULT 0",
]


class Database:
    """Owns the SQLite connection and runs migrations on init."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or db_path()
        self._conn = sqlite3.connect(
            str(self._path),
            isolation_level=None,
            check_same_thread=False,
            timeout=5.0,
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA synchronous = NORMAL")
        self._migrate()

    @property
    def conn(self) -> sqlite3.Connection:
        return self._conn

    def close(self) -> None:
        self._conn.close()

    def _migrate(self) -> None:
        for stmt in _SCHEMA:
            self._conn.execute(stmt)
        for stmt in _LESSON_COLUMN_ADDS:
            try:
                self._conn.execute(stmt)
            except sqlite3.OperationalError as exc:
                if "duplicate column name" in str(exc).lower():
                    continue
                raise
