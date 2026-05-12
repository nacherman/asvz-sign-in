# ============================================================
# File:        tests/asvz_server/test_secrets_store.py
# Version:     0.1.0
# Description: Unit tests for the join_code/admin_password secrets store.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from asvz_core.storage.db import Database
from asvz_server.migrations import ensure_v2_schema
from asvz_server.secrets_store import (
    _ALPHABET,
    _SECRET_LEN,
    generate_secret,
    rotate_secret,
    set_secret,
    verify_secret,
)


def _open(tmp_path, monkeypatch):
    monkeypatch.setenv("ASVZ_SERVER_DB_PATH", str(tmp_path / "secrets.db"))
    from importlib import reload
    from asvz_core import config as cfg
    reload(cfg)
    db = Database()
    db.conn.execute(
        "CREATE TABLE IF NOT EXISTS server_users ("
        "id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, is_admin INTEGER, "
        "created_at TEXT NOT NULL, encrypted_credentials BLOB, idp TEXT)"
    )
    ensure_v2_schema(db)
    return db


def test_generate_secret_uses_reduced_alphabet(tmp_path, monkeypatch):
    seen: set[str] = set()
    for _ in range(50):
        s = generate_secret()
        assert len(s) == _SECRET_LEN
        assert all(c in _ALPHABET for c in s)
        assert not (set(s) & set("0O1I"))
        seen.add(s)
    # 50 fresh draws from a ~127-bit space should never collide.
    assert len(seen) == 50


def test_set_and_verify_round_trip(tmp_path, monkeypatch):
    db = _open(tmp_path, monkeypatch)
    set_secret(db, "join_code", "HELLO-WORLD-XYZ")
    assert verify_secret(db, "join_code", "HELLO-WORLD-XYZ") is True
    assert verify_secret(db, "join_code", "wrong") is False
    assert verify_secret(db, "admin_password", "anything") is False


def test_rotate_returns_new_value_and_old_fails(tmp_path, monkeypatch):
    db = _open(tmp_path, monkeypatch)
    set_secret(db, "admin_password", "old-secret-value")
    rotated = rotate_secret(db, "admin_password")
    assert rotated != "old-secret-value"
    assert len(rotated) == _SECRET_LEN
    assert verify_secret(db, "admin_password", "old-secret-value") is False
    assert verify_secret(db, "admin_password", rotated) is True
    row = db.conn.execute(
        "SELECT rotated_at FROM server_secrets WHERE name = ?",
        ("admin_password",),
    ).fetchone()
    assert row["rotated_at"]
