# ============================================================
# File:        tests/asvz_server/test_routes_join.py
# Version:     0.1.0
# Description: POST /api/join — happy path, errors, merge, bearer cap.
# Author:      Nils Achermann
# ============================================================

from flask import Flask

from asvz_core.auth.token_store import AuthSession
from asvz_core.storage.db import Database
from asvz_server.migrations import ensure_v2_schema
from asvz_server import secrets_store, storage as st
from asvz_server.routes.join import build_blueprint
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
    secrets_store.set_secret(db, "join_code", "JOINCODE-FOR-TEST-AAAAAAAA")

    class FakeGate:
        def attempt(self, idp, u, p):
            if gate_outcome is GateOutcome.OK:
                return GateResult(GateOutcome.OK,
                    session=AuthSession(bearer="ey.x", cookies={}, captured_at="t"))
            return GateResult(gate_outcome, detail="x")

    app = Flask(__name__)
    app.config["DB"] = db
    app.register_blueprint(build_blueprint(gate=FakeGate(), max_bearers=5))
    return app, db


def test_join_creates_user(tmp_path, monkeypatch):
    app, db = _app(tmp_path, monkeypatch)
    r = app.test_client().post("/api/join", json={
        "join_code": "JOINCODE-FOR-TEST-AAAAAAAA",
        "idp": "ETH", "asvz_username": "Alice", "asvz_password": "pw"})
    assert r.status_code == 201
    body = r.get_json()
    assert "bearer" in body and body["is_admin"] is False
    assert st.find_user_by_asvz_username(db, "alice") is not None


def test_join_merges_existing_user(tmp_path, monkeypatch):
    app, db = _app(tmp_path, monkeypatch)
    c = app.test_client()
    payload = {"join_code": "JOINCODE-FOR-TEST-AAAAAAAA",
               "idp": "ETH", "asvz_username": "Alice", "asvz_password": "pw"}
    r1 = c.post("/api/join", json=payload); uid1 = r1.get_json()["user_id"]
    r2 = c.post("/api/join", json=payload); uid2 = r2.get_json()["user_id"]
    assert uid1 == uid2


def test_join_wrong_join_code_returns_401(tmp_path, monkeypatch):
    app, _ = _app(tmp_path, monkeypatch)
    r = app.test_client().post("/api/join", json={
        "join_code": "WRONG", "idp": "ETH",
        "asvz_username": "Alice", "asvz_password": "pw"})
    assert r.status_code == 401


def test_join_wrong_asvz_password_returns_401(tmp_path, monkeypatch):
    app, _ = _app(tmp_path, monkeypatch, gate_outcome=GateOutcome.CREDENTIALS_REJECTED)
    r = app.test_client().post("/api/join", json={
        "join_code": "JOINCODE-FOR-TEST-AAAAAAAA",
        "idp": "ETH", "asvz_username": "Alice", "asvz_password": "pw"})
    assert r.status_code == 401


def test_join_saml_infra_failure_returns_502(tmp_path, monkeypatch):
    app, _ = _app(tmp_path, monkeypatch, gate_outcome=GateOutcome.INFRA_FAILURE)
    r = app.test_client().post("/api/join", json={
        "join_code": "JOINCODE-FOR-TEST-AAAAAAAA",
        "idp": "ETH", "asvz_username": "Alice", "asvz_password": "pw"})
    assert r.status_code == 502


def test_join_caps_bearers_at_max(tmp_path, monkeypatch):
    app, db = _app(tmp_path, monkeypatch)
    payload = {"join_code": "JOINCODE-FOR-TEST-AAAAAAAA",
               "idp": "ETH", "asvz_username": "Alice", "asvz_password": "pw"}
    c = app.test_client()
    tokens = []
    for _ in range(7):
        tokens.append(c.post("/api/join", json=payload).get_json()["bearer"])
    valid = [t for t in tokens if st.find_user_by_token(db, t) is not None]
    assert len(valid) == 5
