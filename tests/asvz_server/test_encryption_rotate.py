# ============================================================
# File:        tests/asvz_server/test_encryption_rotate.py
# Version:     0.1.0
# Description: rotate-key crash-safe atomic re-encryption tests.
# Author:      Nils Achermann
# ============================================================

from asvz_core.storage.db import Database
from asvz_server.migrations import ensure_v2_schema
from asvz_server import storage as st
from asvz_server.encryption import (
    encrypt, decrypt, re_encrypt_all, master_key_path,
)


def _setup(tmp_path, monkeypatch):
    monkeypatch.setenv("ASVZ_SERVER_DB_PATH", str(tmp_path / "x.db"))
    monkeypatch.setenv("ASVZ_SERVER_KEY_PATH", str(tmp_path / "server.key"))
    from importlib import reload
    from asvz_core import config
    reload(config)
    db = Database()
    db.conn.executescript("""
      CREATE TABLE IF NOT EXISTS server_users (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, is_admin INTEGER DEFAULT 0,
        created_at TEXT, encrypted_credentials BLOB, idp TEXT
      );
      CREATE TABLE IF NOT EXISTS server_keys (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER REFERENCES server_users(id) ON DELETE CASCADE,
        token_hash TEXT NOT NULL UNIQUE, label TEXT, created_at TEXT,
        revoked INTEGER DEFAULT 0
      );
    """)
    ensure_v2_schema(db)
    return db


def test_re_encrypt_all_rotates_key_and_keeps_plaintext(tmp_path, monkeypatch):
    db = _setup(tmp_path, monkeypatch)
    uid = st.upsert_user(db, asvz_username="A", idp="ETH",
                         encrypted_credentials=encrypt("supersecret"),
                         is_admin=False)
    old_key = master_key_path().read_bytes()
    re_encrypt_all(db)
    new_key = master_key_path().read_bytes()
    assert old_key != new_key
    blob = db.conn.execute(
        "SELECT encrypted_credentials FROM server_users WHERE id=?", (uid,)
    ).fetchone()["encrypted_credentials"]
    assert decrypt(blob) == "supersecret"
