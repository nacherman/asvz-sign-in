# ============================================================
# File:        tests/asvz_core/test_db.py
# Version:     0.2.0
# Description: Migration smoke test + busy_timeout check for storage.db.Database.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import sqlite3

from asvz_core.storage.db import Database


def test_database_creates_tables(tmp_path) -> None:
    db = Database(path=tmp_path / "test.db")
    rows = db.conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall()
    names = {row["name"] for row in rows}
    assert {"subscriptions", "lessons", "attempts"} <= names
    db.close()


def test_database_connection_has_busy_timeout(tmp_path, monkeypatch):
    monkeypatch.setenv("ASVZ_SERVER_DB_PATH", str(tmp_path / "x.db"))
    from asvz_core import config as cfg
    from importlib import reload
    reload(cfg)
    db = Database()
    cur = db.conn.execute("PRAGMA busy_timeout")
    assert cur.fetchone()[0] == 5000
    db.close()
