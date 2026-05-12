# ============================================================
# File:        tests/asvz_server/test_routes_admin_bearers.py
# Version:     0.1.0
# Description: GET/DELETE /api/admin/bearers — admin bearer mgmt tests.
# Author:      Nils Achermann
# ============================================================

from flask import Flask

from asvz_core.storage.db import Database
from asvz_server.migrations import ensure_v2_schema
from asvz_server import storage as st
from asvz_server.routes.admin_bearers import build_blueprint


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
    admin_uid = st.create_admin_user(db)
    _, admin_t = st.issue_bearer_for(db, admin_uid, label="admin")
    app = Flask(__name__); app.config["DB"] = db
    app.register_blueprint(build_blueprint())
    return app, db, admin_t


def test_list_and_revoke_bearer(tmp_path, monkeypatch):
    app, db, admin_t = _app(tmp_path, monkeypatch)
    uid = st.upsert_user(db, asvz_username="A", idp="ETH",
                         encrypted_credentials=b"e", is_admin=False)
    bid, _ = st.issue_bearer_for(db, uid, label="x")
    c = app.test_client()
    r = c.get(f"/api/admin/bearers/{uid}",
              headers={"Authorization": f"Bearer {admin_t}"})
    assert r.status_code == 200
    assert any(b["id"] == bid for b in r.get_json())
    r = c.delete(f"/api/admin/bearers/{bid}",
                 headers={"Authorization": f"Bearer {admin_t}"})
    assert r.status_code == 204
    bearers = db.conn.execute(
        "SELECT revoked FROM server_keys WHERE id=?", (bid,)
    ).fetchone()
    assert bearers["revoked"] == 1
