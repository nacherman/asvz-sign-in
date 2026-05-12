# ============================================================
# File:        tests/asvz_server/test_migrations.py
# Version:     0.1.0
# Description: ensure_v2_schema idempotency and bootstrap-row cleanup tests.
# Author:      Nils Achermann
# ============================================================

from asvz_core.storage.db import Database
from asvz_server.migrations import ensure_v2_schema


def _open(tmp_path, monkeypatch):
    monkeypatch.setenv("ASVZ_SERVER_DB_PATH", str(tmp_path / "x.db"))
    from importlib import reload
    from asvz_core import config as cfg
    reload(cfg)
    return Database()


def test_ensure_v2_schema_adds_columns_and_index(tmp_path, monkeypatch):
    db = _open(tmp_path, monkeypatch)
    db.conn.execute(
        "CREATE TABLE IF NOT EXISTS server_users ("
        "id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, is_admin INTEGER, "
        "created_at TEXT NOT NULL, encrypted_credentials BLOB, idp TEXT)"
    )
    ensure_v2_schema(db)
    cols = {r[1] for r in db.conn.execute("PRAGMA table_info(server_users)")}
    assert "asvz_username" in cols
    assert "asvz_username_norm" in cols
    idx = {r[1] for r in db.conn.execute(
        "SELECT * FROM sqlite_master WHERE type='index'"
    )}
    assert "ix_users_asvz_norm" in idx
    secrets_cols = {r[1] for r in db.conn.execute("PRAGMA table_info(server_secrets)")}
    assert {"name", "hash", "salt", "rotated_at"}.issubset(secrets_cols)


def test_ensure_v2_schema_is_idempotent(tmp_path, monkeypatch):
    db = _open(tmp_path, monkeypatch)
    db.conn.execute(
        "CREATE TABLE IF NOT EXISTS server_users ("
        "id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, is_admin INTEGER, "
        "created_at TEXT NOT NULL, encrypted_credentials BLOB, idp TEXT)"
    )
    ensure_v2_schema(db)
    ensure_v2_schema(db)  # second call must not raise


def test_ensure_v2_removes_legacy_admin_when_secrets_present(tmp_path, monkeypatch):
    db = _open(tmp_path, monkeypatch)
    db.conn.execute(
        "CREATE TABLE IF NOT EXISTS server_users ("
        "id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, is_admin INTEGER, "
        "created_at TEXT NOT NULL, encrypted_credentials BLOB, idp TEXT)"
    )
    db.conn.execute(
        "INSERT INTO server_users (name, is_admin, created_at) "
        "VALUES ('admin', 1, '2026-01-01T00:00:00+00:00')"
    )
    ensure_v2_schema(db)
    db.conn.execute(
        "INSERT INTO server_secrets (name, hash, salt, rotated_at) "
        "VALUES ('admin_password', 'h', 's', '2026-05-10')"
    )
    ensure_v2_schema(db)  # secrets present now → legacy admin removed
    n = db.conn.execute(
        "SELECT COUNT(*) FROM server_users WHERE name='admin' "
        "AND asvz_username_norm IS NULL"
    ).fetchone()[0]
    assert n == 0
