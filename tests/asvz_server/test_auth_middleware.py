# ============================================================
# File:        tests/asvz_server/test_auth_middleware.py
# Version:     0.1.0
# Description: g.bearer_id propagation + require_admin guard tests.
# Author:      Nils Achermann
# ============================================================

from flask import Flask, g, jsonify

from asvz_server.auth import require_auth, require_admin
from asvz_core.storage.db import Database
from asvz_server.migrations import ensure_v2_schema
from asvz_server import storage as st


def _app(tmp_path, monkeypatch):
    monkeypatch.setenv("ASVZ_SERVER_DB_PATH", str(tmp_path / "x.db"))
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
    app = Flask(__name__)
    app.config["DB"] = db

    @app.get("/me")
    @require_auth
    def me():
        return jsonify({"uid": g.user["id"], "bid": g.bearer_id})

    @app.get("/admin")
    @require_auth
    @require_admin
    def admin():
        return jsonify({"ok": True})

    @app.get("/admin_no_auth")
    @require_admin   # intentionally without require_auth — should return 401, not crash
    def admin_no_auth():
        return jsonify({"ok": True})

    return app, db


def test_require_auth_populates_g_bearer_id(tmp_path, monkeypatch):
    app, db = _app(tmp_path, monkeypatch)
    uid = st.upsert_user(db, asvz_username="A", idp="ETH",
                         encrypted_credentials=b"e", is_admin=False)
    bid, token = st.issue_bearer_for(db, uid, label="t")
    c = app.test_client()
    r = c.get("/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.get_json() == {"uid": uid, "bid": bid}


def test_require_admin_returns_401_when_g_user_missing(tmp_path, monkeypatch):
    app, _ = _app(tmp_path, monkeypatch)
    c = app.test_client()
    r = c.get("/admin_no_auth")  # no auth header at all → 401, not 500
    assert r.status_code == 401
