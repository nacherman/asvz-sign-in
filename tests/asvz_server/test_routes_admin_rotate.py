# ============================================================
# File:        tests/asvz_server/test_routes_admin_rotate.py
# Version:     0.1.0
# Description: rotate-{join-code,admin-password,key} admin endpoint tests.
# Author:      Nils Achermann
# ============================================================

from flask import Flask

from asvz_core.storage.db import Database
from asvz_server.encryption import decrypt, encrypt
from asvz_server.migrations import ensure_v2_schema
from asvz_server import secrets_store, storage as st
from asvz_server.routes.admin_login import build_blueprint as login_bp
from asvz_server.routes.admin_rotate import build_blueprint


def _app(tmp_path, monkeypatch):
    monkeypatch.setenv("ASVZ_SERVER_DB_PATH", str(tmp_path / "x.db"))
    monkeypatch.setenv("ASVZ_SERVER_KEY_PATH", str(tmp_path / "server.key"))
    from importlib import reload
    from asvz_core import config
    reload(config)
    db = Database()
    db.conn.executescript("""
      CREATE TABLE IF NOT EXISTS server_users (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, is_admin INTEGER DEFAULT 0,
        created_at TEXT, encrypted_credentials BLOB, idp TEXT);
      CREATE TABLE IF NOT EXISTS server_keys (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER REFERENCES server_users(id) ON DELETE CASCADE,
        token_hash TEXT NOT NULL UNIQUE, label TEXT, created_at TEXT,
        revoked INTEGER DEFAULT 0);
    """)
    ensure_v2_schema(db)
    secrets_store.set_secret(db, "admin_password", "ADMIN-PASSWORD-AAAAAAAAAAA")
    secrets_store.set_secret(db, "join_code", "JOINCODE-FOR-TEST-AAAAAAAA")
    admin_uid = st.create_admin_user(db)
    _, t = st.issue_bearer_for(db, admin_uid, label="admin")
    app = Flask(__name__); app.config["DB"] = db
    app.register_blueprint(login_bp())
    app.register_blueprint(build_blueprint())
    return app, db, t


def test_rotate_join_code_keeps_user_bearers(tmp_path, monkeypatch):
    app, db, admin_t = _app(tmp_path, monkeypatch)
    uid = st.upsert_user(db, asvz_username="A", idp="ETH",
                         encrypted_credentials=b"e", is_admin=False)
    _, user_t = st.issue_bearer_for(db, uid, label="user")
    r = app.test_client().post("/api/admin/rotate-join-code",
        headers={"Authorization": f"Bearer {admin_t}"})
    assert r.status_code == 200
    assert "new_value" in r.get_json()
    assert st.find_user_by_token(db, user_t)[0]["id"] == uid


def test_rotate_admin_password_revokes_admin_bearers_returns_new(tmp_path, monkeypatch):
    app, db, admin_t = _app(tmp_path, monkeypatch)
    uid = st.upsert_user(db, asvz_username="A", idp="ETH",
                         encrypted_credentials=b"e", is_admin=False)
    _, user_t = st.issue_bearer_for(db, uid, label="user")
    r = app.test_client().post("/api/admin/rotate-admin-password",
        headers={"Authorization": f"Bearer {admin_t}"})
    assert r.status_code == 200
    body = r.get_json()
    assert "new_value" in body and "new_bearer" in body
    assert st.find_user_by_token(db, admin_t) is None
    assert st.find_user_by_token(db, body["new_bearer"]) is not None
    assert st.find_user_by_token(db, user_t) is not None


def test_rotate_key_re_encrypts_credentials(tmp_path, monkeypatch):
    app, db, admin_t = _app(tmp_path, monkeypatch)
    uid = st.upsert_user(db, asvz_username="A", idp="ETH",
        encrypted_credentials=encrypt("plain"), is_admin=False)
    r = app.test_client().post("/api/admin/rotate-key",
        headers={"Authorization": f"Bearer {admin_t}"})
    assert r.status_code == 200
    blob = db.conn.execute(
        "SELECT encrypted_credentials FROM server_users WHERE id=?", (uid,)
    ).fetchone()["encrypted_credentials"]
    assert decrypt(blob) == "plain"
