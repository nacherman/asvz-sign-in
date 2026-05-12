# ============================================================
# File:        tests/asvz_server/test_app_factory.py
# Version:     0.1.0
# Description: create_app() wires ProxyFix, drops legacy bootstrap, exposes /api/health.
# Author:      Nils Achermann
# ============================================================

from asvz_core.storage.db import Database
from asvz_server.app import create_app


def _setup_env(tmp_path, monkeypatch):
    monkeypatch.setenv("ASVZ_SERVER_DB_PATH", str(tmp_path / "x.db"))
    monkeypatch.setenv("ASVZ_SERVER_KEY_PATH", str(tmp_path / "server.key"))
    from importlib import reload
    from asvz_core import config
    reload(config)


def test_create_app_does_not_create_legacy_admin(tmp_path, monkeypatch):
    _setup_env(tmp_path, monkeypatch)
    db = Database()
    create_app(db=db)
    rows = db.conn.execute(
        "SELECT id FROM server_users WHERE name='admin' "
        "AND asvz_username_norm IS NULL"
    ).fetchall()
    assert rows == []


def test_proxyfix_honors_x_forwarded_for_one_hop(tmp_path, monkeypatch):
    _setup_env(tmp_path, monkeypatch)
    monkeypatch.setenv("ASVZ_SERVER_TRUSTED_PROXY_HOPS", "1")
    db = Database()
    app = create_app(db=db)

    @app.get("/_who")
    def who():
        from flask import request
        return request.remote_addr or "?"

    c = app.test_client()
    r = c.get("/_who", headers={"X-Forwarded-For": "1.2.3.4"})
    assert r.data.decode() == "1.2.3.4"


def test_app_health_unauthenticated(tmp_path, monkeypatch):
    _setup_env(tmp_path, monkeypatch)
    db = Database()
    app = create_app(db=db)
    assert app.test_client().get("/api/health").status_code == 200


def test_post_users_route_dropped(tmp_path, monkeypatch):
    _setup_env(tmp_path, monkeypatch)
    db = Database()
    app = create_app(db=db)
    r = app.test_client().post("/api/users", json={"name": "x"})
    assert r.status_code in (404, 405)
