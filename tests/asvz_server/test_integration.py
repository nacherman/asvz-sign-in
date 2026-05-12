# ============================================================
# File:        tests/asvz_server/test_integration.py
# Version:     0.2.0
# Description: End-to-end: real server + HTTP client.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import socket
import threading
import time
from pathlib import Path

import pytest
import requests

from asvz_core.storage.db import Database
from asvz_server import create_app
from asvz_server.encryption import encrypt
from asvz_server.storage import (
    create_admin_user,
    issue_bearer_for,
    upsert_user,
)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("", 0))
        return s.getsockname()[1]


@pytest.fixture
def server(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("ASVZ_SERVER_KEY_PATH", str(tmp_path / "server.key"))
    db = Database(path=tmp_path / "server.db")
    app = create_app(db)
    port = _free_port()
    thread = threading.Thread(
        target=app.run,
        kwargs={"host": "127.0.0.1", "port": port, "threaded": True,
                "use_reloader": False},
        daemon=True,
    )
    thread.start()
    base = f"http://127.0.0.1:{port}"
    for _ in range(40):
        try:
            requests.get(f"{base}/api/health", timeout=0.5)
            break
        except Exception:
            time.sleep(0.05)
    admin_id = create_admin_user(db)
    _, admin_token = issue_bearer_for(db, admin_id, "test")
    yield base, admin_token, db


def _mk_user(db, name):
    """Create a non-admin user via storage helpers; returns {id, token}."""
    uid = upsert_user(
        db,
        asvz_username=name,
        idp="ETH",
        encrypted_credentials=encrypt("placeholder"),
        is_admin=False,
    )
    _, token = issue_bearer_for(db, uid, label="test")
    return {"id": uid, "token": token, "name": name}


def test_health_unauth(server):
    base, _t, _db = server
    r = requests.get(f"{base}/api/health", timeout=5)
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_admin_lifecycle(server):
    base, admin_token, db = server
    H = {"Authorization": f"Bearer {admin_token}"}
    bob = _mk_user(db, "bob")
    HB = {"Authorization": f"Bearer {bob['token']}"}
    assert requests.get(f"{base}/api/me/subscriptions", headers=HB, timeout=5).status_code == 200
    assert requests.get(f"{base}/api/users", headers=HB, timeout=5).status_code == 403
    assert requests.delete(f"{base}/api/users/{bob['id']}", headers=H, timeout=5).status_code == 204
    assert requests.get(f"{base}/api/me/subscriptions", headers=HB, timeout=5).status_code == 401


def test_me_state_via_http(server):
    """End-to-end: bearer-only state endpoint returns empty lists for fresh user."""
    base, _admin_token, db = server
    carol = _mk_user(db, "carol")
    HB = {"Authorization": f"Bearer {carol['token']}"}
    r = requests.get(f"{base}/api/me/state", headers=HB, timeout=5)
    assert r.status_code == 200
    body = r.json()
    assert body["subscriptions"] == []
    assert body["lessons"] == []
    assert body["attempts"] == []
