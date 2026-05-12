# ============================================================
# File:        tests/asvz_server/test_server_deep.py
# Version:     0.2.0
# Description: Deep edge-case tests for the asvz_server Flask app.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import socket
import threading
import time
from pathlib import Path

import pytest
import requests
from cryptography.fernet import Fernet

from asvz_core.storage.db import Database
from asvz_server import create_app
from asvz_server.auth import _extract_token
from asvz_server.encryption import decrypt, encrypt, master_key_path
from asvz_server.storage import (
    create_admin_user,
    find_user_by_token,
    hash_token,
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
    threading.Thread(
        target=app.run,
        kwargs={"host": "127.0.0.1", "port": port, "threaded": True,
                "use_reloader": False},
        daemon=True,
    ).start()
    base = f"http://127.0.0.1:{port}"
    for _ in range(40):
        try:
            requests.get(f"{base}/api/health", timeout=0.5)
            break
        except Exception:
            time.sleep(0.05)
    admin_id = create_admin_user(db)
    _, admin_token = issue_bearer_for(db, admin_id, "deep")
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


def test_health_unauth_no_token_leak(server):
    base, _t, _db = server
    r = requests.get(f"{base}/api/health", timeout=5)
    assert r.status_code == 200 and r.json()["ok"] is True
    assert "version" in r.json() and "token" not in r.text.lower()


def test_users_no_bearer_401(server):
    base, _t, _db = server
    r = requests.get(f"{base}/api/users", timeout=5)
    assert r.status_code == 401 and "missing" in r.json()["error"]


def test_users_unknown_bearer_401(server):
    base, _t, _db = server
    r = requests.get(f"{base}/api/users",
                     headers={"Authorization": "Bearer xxxxxxxx"}, timeout=5)
    assert r.status_code == 401


def test_users_non_admin_403(server):
    base, _admin_token, db = server
    user = _mk_user(db, "dora")
    r = requests.get(f"{base}/api/users",
                     headers={"Authorization": f"Bearer {user['token']}"}, timeout=5)
    assert r.status_code == 403


def test_users_admin_200_list(server):
    base, admin_token, _db = server
    r = requests.get(f"{base}/api/users",
                     headers={"Authorization": f"Bearer {admin_token}"}, timeout=5)
    assert r.status_code == 200
    assert any(u["is_admin"] == 1 for u in r.json())


def test_post_user_returns_token_and_stores_sha256(server):
    _base, _admin_token, db = server
    raw = _mk_user(db, "eve")["token"]
    expect = hash_token(raw)
    rows = db.conn.execute(
        "SELECT token_hash FROM server_keys WHERE token_hash = ?", (expect,)
    ).fetchall()
    assert len(rows) == 1
    raws = db.conn.execute(
        "SELECT token_hash FROM server_keys WHERE token_hash = ?", (raw,)
    ).fetchall()
    assert raws == []


def test_credentials_put_encrypts_and_get_decrypts(server):
    base, admin_token, db = server
    H = {"Authorization": f"Bearer {admin_token}"}
    uid = _mk_user(db, "frank")["id"]
    r = requests.put(f"{base}/api/users/{uid}/credentials",
                     json={"password": "S3cr3t!", "idp": "ETH"},
                     headers=H, timeout=5)
    assert r.status_code == 200 and r.json()["ok"] is True
    blob = bytes(db.conn.execute(
        "SELECT encrypted_credentials FROM server_users WHERE id = ?", (uid,)
    ).fetchone()[0])
    assert b"S3cr3t!" not in blob and decrypt(blob) == "S3cr3t!"
    r = requests.get(f"{base}/api/users/{uid}/credentials", headers=H, timeout=5)
    assert r.status_code == 200
    assert r.json()["password"] == "S3cr3t!" and r.json()["idp"] == "ETH"


def test_credentials_tampered_400(server):
    base, admin_token, db = server
    H = {"Authorization": f"Bearer {admin_token}"}
    uid = _mk_user(db, "gina")["id"]
    requests.put(f"{base}/api/users/{uid}/credentials",
                 json={"password": "p"}, headers=H, timeout=5)
    blob = bytes(db.conn.execute(
        "SELECT encrypted_credentials FROM server_users WHERE id = ?", (uid,)
    ).fetchone()[0])
    db.conn.execute(
        "UPDATE server_users SET encrypted_credentials = ? WHERE id = ?",
        (blob[:-4] + b"AAAA", uid),
    )
    r = requests.get(f"{base}/api/users/{uid}/credentials", headers=H, timeout=5)
    assert r.status_code == 400
    err = r.json()["error"].lower()
    assert "tamper" in err or "invalid" in err


def test_credentials_requires_admin(server):
    base, _admin_token, db = server
    user = _mk_user(db, "hank")
    HU = {"Authorization": f"Bearer {user['token']}"}
    r = requests.put(f"{base}/api/users/{user['id']}/credentials",
                     json={"password": "x"}, headers=HU, timeout=5)
    assert r.status_code == 403


def test_subscriptions_regular_user_list_empty(server):
    base, _admin_token, db = server
    user = _mk_user(db, "ivy")
    HU = {"Authorization": f"Bearer {user['token']}"}
    r = requests.get(f"{base}/api/me/subscriptions", headers=HU, timeout=5)
    assert r.status_code == 200 and r.json() == []


def test_lessons_user_list_empty(server):
    base, _admin_token, db = server
    user = _mk_user(db, "jack")
    HU = {"Authorization": f"Bearer {user['token']}"}
    r = requests.get(f"{base}/api/me/lessons", headers=HU, timeout=5)
    assert r.status_code == 200 and r.json() == []


def test_extract_token_variants():
    class _R:
        def __init__(self, h): self.headers = {"Authorization": h}
    assert _extract_token(_R("")) is None
    assert _extract_token(_R("Token abc")) is None
    assert _extract_token(_R("Bearer ")) is None
    assert _extract_token(_R("bearer abc")) == "abc"
    assert _extract_token(_R("Bearer   spaced  ")) == "spaced"


def test_find_user_uses_compare_digest(monkeypatch, tmp_path):
    monkeypatch.setenv("ASVZ_SERVER_KEY_PATH", str(tmp_path / "k.key"))
    db = Database(path=tmp_path / "u.db")
    create_app(db)
    admin_id = create_admin_user(db)
    _, raw = issue_bearer_for(db, admin_id, "ct")
    import asvz_server.storage as S
    real = S.secrets.compare_digest
    calls = {"n": 0}

    def spy(a, b):
        calls["n"] += 1
        return real(a, b)
    monkeypatch.setattr(S.secrets, "compare_digest", spy)
    result = find_user_by_token(db, raw)
    assert result is not None
    user, _ = result
    assert user["id"] == admin_id
    assert find_user_by_token(db, "not-a-token") is None
    assert calls["n"] >= 1


def test_unauth_response_does_not_echo_credentials(server):
    base, _t, _db = server
    leaked = "supersecret-bearer-value"
    r = requests.get(f"{base}/api/users",
                     headers={"Authorization": f"Bearer {leaked}"}, timeout=5)
    assert r.status_code == 401 and leaked not in r.text


def test_encrypt_decrypt_round_trip(monkeypatch, tmp_path):
    monkeypatch.setenv("ASVZ_SERVER_KEY_PATH", str(tmp_path / "k.key"))
    blob = encrypt("hello world")
    assert master_key_path() == tmp_path / "k.key"
    assert decrypt(blob) == "hello world"
    other = Fernet(Fernet.generate_key()).encrypt(b"x")
    with pytest.raises(Exception):
        decrypt(other)
