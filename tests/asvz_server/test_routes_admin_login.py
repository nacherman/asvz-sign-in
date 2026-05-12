# ============================================================
# File:        tests/asvz_server/test_routes_admin_login.py
# Version:     0.1.0
# Description: POST /api/admin/login — happy + wrong password.
# Author:      Nils Achermann
# ============================================================

from flask import Flask

from asvz_core.storage.db import Database
from asvz_server.migrations import ensure_v2_schema
from asvz_server import secrets_store, storage as st
from asvz_server.routes.admin_login import build_blueprint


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
    secrets_store.set_secret(db, "admin_password", "ADMIN-PASSWORD-AAAAAAAAAAA")
    st.create_admin_user(db)
    app = Flask(__name__); app.config["DB"] = db
    app.register_blueprint(build_blueprint())
    return app


def test_admin_login_ok(tmp_path, monkeypatch):
    c = _app(tmp_path, monkeypatch).test_client()
    r = c.post("/api/admin/login",
               json={"admin_password": "ADMIN-PASSWORD-AAAAAAAAAAA"})
    assert r.status_code == 200
    assert "bearer" in r.get_json()


def test_admin_login_wrong_password(tmp_path, monkeypatch):
    c = _app(tmp_path, monkeypatch).test_client()
    r = c.post("/api/admin/login", json={"admin_password": "WRONG"})
    assert r.status_code == 401
