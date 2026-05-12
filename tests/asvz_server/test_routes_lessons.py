# ============================================================
# File:        tests/asvz_server/test_routes_lessons.py
# Version:     0.1.0
# Description: /api/me/lessons — list + signup + cancel.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from flask import Flask

from asvz_core.api.enrollment import EnrollmentResult, EnrollmentStatus
from asvz_core.auth.token_store import AuthSession
from asvz_core.storage.db import Database
from asvz_server import storage as st
from asvz_server.encryption import encrypt
from asvz_server.migrations import ensure_v2_schema
from asvz_server.routes.lessons import build_blueprint
from tests.fakes.fake_enrollment import FakeEnrollment


class _FakeLogin:
    def __init__(self):
        self.calls: list = []

    def __call__(self, idp, username, password):
        self.calls.append((idp, username, password))
        return AuthSession(bearer="ey.fake", cookies={}, captured_at="t")


def _seed_lesson(db, lesson_id: int, user_id: int):
    """Insert a fully-populated lesson row owned by user_id."""
    now = datetime(2026, 6, 1, 18, 0, tzinfo=timezone.utc)
    db.conn.execute(
        "INSERT INTO lessons "
        "(id, subscription_id, sport_id, sport_name, facility_id, facility_name,"
        " start_at, end_at, enrollment_from, enrollment_until, status,"
        " auto_signin, cancelled, is_enrolled, places_available,"
        " max_participants, raw_json, user_id, modified_at) "
        "VALUES (?, NULL, 7, 'Volley', 1, 'Höngg', ?, ?, ?, ?, 'pending',"
        " 1, 0, 0, 5, 20, ?, ?, ?)",
        (lesson_id, now.isoformat(), (now + timedelta(hours=1)).isoformat(),
         (now - timedelta(hours=2)).isoformat(), now.isoformat(),
         json.dumps({"title": f"Lesson {lesson_id}"}),
         user_id, now.isoformat()),
    )


def _app(tmp_path, monkeypatch, fake_enroll: FakeEnrollment, fake_login: _FakeLogin):
    monkeypatch.setenv("ASVZ_SERVER_KEY_PATH", str(tmp_path / "server.key"))
    db = Database(path=tmp_path / "x.db")
    st.ensure_server_schema(db)
    ensure_v2_schema(db)
    app = Flask(__name__)
    app.config["DB"] = db
    app.register_blueprint(
        build_blueprint(
            login_fn=fake_login,
            enrollment_factory=lambda api: fake_enroll,
        )
    )
    return app, db


def _seed_user(db, name: str, with_creds: bool = True):
    creds = encrypt("hunter2") if with_creds else None
    uid = st.upsert_user(
        db, asvz_username=name, idp="ETH",
        encrypted_credentials=(creds or b""), is_admin=False,
    )
    if not with_creds:
        db.conn.execute(
            "UPDATE server_users SET encrypted_credentials = NULL WHERE id = ?",
            (uid,),
        )
    _, t = st.issue_bearer_for(db, uid, label="t")
    return uid, t


def test_get_lessons_isolates_users(tmp_path, monkeypatch):
    app, db = _app(tmp_path, monkeypatch, FakeEnrollment(), _FakeLogin())
    uid_a, ta = _seed_user(db, "alice")
    uid_b, tb = _seed_user(db, "bob")
    _seed_lesson(db, 1001, uid_a)
    _seed_lesson(db, 1002, uid_b)
    c = app.test_client()
    listA = c.get("/api/me/lessons",
                  headers={"Authorization": f"Bearer {ta}"}).get_json()
    listB = c.get("/api/me/lessons",
                  headers={"Authorization": f"Bearer {tb}"}).get_json()
    assert {x["id"] for x in listA} == {1001}
    assert {x["id"] for x in listB} == {1002}


def test_post_signup_calls_enrollment_and_records_attempt(tmp_path, monkeypatch):
    fake_enroll = FakeEnrollment()
    fake_login = _FakeLogin()
    app, db = _app(tmp_path, monkeypatch, fake_enroll, fake_login)
    uid, t = _seed_user(db, "alice")
    _seed_lesson(db, 2001, uid)
    r = app.test_client().post(
        "/api/me/lessons/2001/signup",
        headers={"Authorization": f"Bearer {t}"},
    )
    assert r.status_code == 200, r.data
    body = r.get_json()
    assert body["lesson_id"] == 2001
    assert body["outcome"] == EnrollmentStatus.SUCCESS.value
    assert fake_enroll.enroll_calls == [2001]
    assert len(fake_login.calls) == 1
    # An attempt row was recorded.
    rows = db.conn.execute(
        "SELECT outcome FROM attempts WHERE lesson_id = ?", (2001,)
    ).fetchall()
    assert len(rows) == 1


def test_post_signup_other_users_lesson_404(tmp_path, monkeypatch):
    fake_enroll = FakeEnrollment()
    app, db = _app(tmp_path, monkeypatch, fake_enroll, _FakeLogin())
    uid_a, _ = _seed_user(db, "alice")
    _, tb = _seed_user(db, "bob")
    _seed_lesson(db, 3001, uid_a)
    r = app.test_client().post(
        "/api/me/lessons/3001/signup",
        headers={"Authorization": f"Bearer {tb}"},
    )
    assert r.status_code == 404
    assert fake_enroll.enroll_calls == []


def test_post_cancel_calls_enrollment_cancel(tmp_path, monkeypatch):
    fake_enroll = FakeEnrollment()
    app, db = _app(tmp_path, monkeypatch, fake_enroll, _FakeLogin())
    uid, t = _seed_user(db, "alice")
    _seed_lesson(db, 4001, uid)
    r = app.test_client().post(
        "/api/me/lessons/4001/cancel",
        headers={"Authorization": f"Bearer {t}"},
    )
    assert r.status_code == 200
    assert fake_enroll.cancel_calls == [4001]


def test_post_signup_user_without_creds_502(tmp_path, monkeypatch):
    fake_enroll = FakeEnrollment()
    app, db = _app(tmp_path, monkeypatch, fake_enroll, _FakeLogin())
    uid, t = _seed_user(db, "alice", with_creds=False)
    _seed_lesson(db, 5001, uid)
    r = app.test_client().post(
        "/api/me/lessons/5001/signup",
        headers={"Authorization": f"Bearer {t}"},
    )
    assert r.status_code == 502


def test_get_lessons_since_filter(tmp_path, monkeypatch):
    app, db = _app(tmp_path, monkeypatch, FakeEnrollment(), _FakeLogin())
    uid, t = _seed_user(db, "alice")
    _seed_lesson(db, 6001, uid)
    # Query with `since` strictly after the seed timestamp returns empty.
    future_iso = (datetime.now(timezone.utc) + timedelta(days=365)).isoformat()
    r = app.test_client().get(
        f"/api/me/lessons?since={future_iso}",
        headers={"Authorization": f"Bearer {t}"},
    )
    assert r.status_code == 200 and r.get_json() == []
    # Query with `since` long in the past returns the row.
    past_iso = "2000-01-01T00:00:00+00:00"
    r2 = app.test_client().get(
        f"/api/me/lessons?since={past_iso}",
        headers={"Authorization": f"Bearer {t}"},
    )
    assert len(r2.get_json()) == 1
