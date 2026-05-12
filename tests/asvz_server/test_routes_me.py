# ============================================================
# File:        tests/asvz_server/test_routes_me.py
# Version:     0.1.0
# Description: /api/me — identity, PUT credentials revalidates, self-logout.
# Author:      Nils Achermann
# ============================================================

from flask import Flask

from asvz_core.auth.token_store import AuthSession
from asvz_core.storage.db import Database
from asvz_server.migrations import ensure_v2_schema
from asvz_server import storage as st
from asvz_server.routes.me import build_blueprint
from asvz_server.saml_gate import GateOutcome, GateResult


def _app(tmp_path, monkeypatch, gate_outcome=GateOutcome.OK):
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

    class Gate:
        def attempt(self, idp, u, p):
            if gate_outcome is GateOutcome.OK:
                return GateResult(GateOutcome.OK,
                    session=AuthSession(bearer="ey", cookies={}, captured_at="t"))
            return GateResult(gate_outcome, detail="x")

    app = Flask(__name__); app.config["DB"] = db
    app.register_blueprint(build_blueprint(gate=Gate()))
    return app, db


def _seed_user(db):
    uid = st.upsert_user(db, asvz_username="Alice", idp="ETH",
        encrypted_credentials=b"e", is_admin=False)
    bid, t = st.issue_bearer_for(db, uid, label="t")
    return uid, bid, t


def test_get_me_returns_identity(tmp_path, monkeypatch):
    app, db = _app(tmp_path, monkeypatch)
    uid, _, t = _seed_user(db)
    r = app.test_client().get("/api/me", headers={"Authorization": f"Bearer {t}"})
    assert r.status_code == 200
    body = r.get_json()
    assert body["user_id"] == uid
    assert body["asvz_username"] == "Alice"
    assert body["has_credentials"] is True


def test_put_credentials_revalidates_via_saml(tmp_path, monkeypatch):
    app, db = _app(tmp_path, monkeypatch, gate_outcome=GateOutcome.CREDENTIALS_REJECTED)
    _, _, t = _seed_user(db)
    r = app.test_client().put("/api/me/credentials",
        headers={"Authorization": f"Bearer {t}"},
        json={"idp": "ETH", "asvz_password": "wrong"})
    assert r.status_code == 401


def test_delete_self_bearer_only_revokes_calling_bearer(tmp_path, monkeypatch):
    app, db = _app(tmp_path, monkeypatch)
    uid, _, t1 = _seed_user(db)
    _, t2 = st.issue_bearer_for(db, uid, label="other")
    r = app.test_client().delete("/api/me/bearer",
        headers={"Authorization": f"Bearer {t1}"})
    assert r.status_code == 204
    assert st.find_user_by_token(db, t1) is None
    assert st.find_user_by_token(db, t2)[0]["id"] == uid
