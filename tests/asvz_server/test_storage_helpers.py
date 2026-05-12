# ============================================================
# File:        tests/asvz_server/test_storage_helpers.py
# Version:     0.1.0
# Description: normalize, upsert, bearer-cap, bearer-id lookup tests.
# Author:      Nils Achermann
# ============================================================

from asvz_core.storage.db import Database
from asvz_server.migrations import ensure_v2_schema
from asvz_server import storage as st


def _db(tmp_path, monkeypatch):
    monkeypatch.setenv("ASVZ_SERVER_DB_PATH", str(tmp_path / "x.db"))
    from importlib import reload
    from asvz_core import config
    reload(config)
    db = Database()
    db.conn.executescript("""
      CREATE TABLE IF NOT EXISTS server_users (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, is_admin INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL, encrypted_credentials BLOB, idp TEXT
      );
      CREATE TABLE IF NOT EXISTS server_keys (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER REFERENCES server_users(id) ON DELETE CASCADE,
        token_hash TEXT NOT NULL UNIQUE, label TEXT NOT NULL,
        created_at TEXT NOT NULL, revoked INTEGER NOT NULL DEFAULT 0
      );
    """)
    ensure_v2_schema(db)
    return db


def test_normalize_username_handles_unicode_and_whitespace():
    assert st.normalize_username("  Alice  ") == "alice"
    assert st.normalize_username("ALICE") == "alice"
    assert st.normalize_username("dr. alice") == "dr. alice"


def test_upsert_user_creates_new(tmp_path, monkeypatch):
    db = _db(tmp_path, monkeypatch)
    uid = st.upsert_user(db, asvz_username="Alice", idp="ETH",
                         encrypted_credentials=b"X", is_admin=False)
    row = db.conn.execute("SELECT * FROM server_users WHERE id=?", (uid,)).fetchone()
    assert row["asvz_username"] == "Alice"
    assert row["asvz_username_norm"] == "alice"
    assert row["encrypted_credentials"] == b"X"


def test_upsert_user_merges_on_duplicate(tmp_path, monkeypatch):
    db = _db(tmp_path, monkeypatch)
    uid1 = st.upsert_user(db, asvz_username="Alice", idp="ETH",
                          encrypted_credentials=b"X", is_admin=False)
    uid2 = st.upsert_user(db, asvz_username="alice", idp="ETH",
                          encrypted_credentials=b"Y", is_admin=False)
    assert uid1 == uid2
    row = db.conn.execute("SELECT encrypted_credentials FROM server_users "
                          "WHERE id=?", (uid1,)).fetchone()
    assert row["encrypted_credentials"] == b"Y"


def test_issue_bearer_for_returns_id_and_plaintext(tmp_path, monkeypatch):
    db = _db(tmp_path, monkeypatch)
    uid = st.upsert_user(db, asvz_username="A", idp="ETH",
                         encrypted_credentials=b"e", is_admin=False)
    bid, token = st.issue_bearer_for(db, uid, label="join")
    assert isinstance(bid, int) and bid > 0
    assert len(token) >= 32
    user, returned_bid = st.find_user_by_token(db, token)
    assert user["id"] == uid and returned_bid == bid


def test_revoke_bearer_revokes_only_that_row(tmp_path, monkeypatch):
    db = _db(tmp_path, monkeypatch)
    uid = st.upsert_user(db, asvz_username="A", idp="ETH",
                         encrypted_credentials=b"e", is_admin=False)
    _, t1 = st.issue_bearer_for(db, uid, label="dev1")
    bid2, t2 = st.issue_bearer_for(db, uid, label="dev2")
    st.revoke_bearer(db, bearer_id=bid2)
    assert st.find_user_by_token(db, t2) is None
    assert st.find_user_by_token(db, t1)[0]["id"] == uid


def test_enforce_bearer_cap_revokes_oldest(tmp_path, monkeypatch):
    db = _db(tmp_path, monkeypatch)
    uid = st.upsert_user(db, asvz_username="A", idp="ETH",
                         encrypted_credentials=b"e", is_admin=False)
    tokens = []
    for i in range(7):
        _, t = st.issue_bearer_for(db, uid, label=f"d{i}")
        tokens.append(t)
        st.enforce_bearer_cap(db, uid, cap=5)
    valid = [t for t in tokens if st.find_user_by_token(db, t) is not None]
    assert len(valid) == 5
    assert valid == tokens[2:]
