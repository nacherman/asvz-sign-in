# ============================================================
# File:        tests/asvz_server/test_routes_me_state.py
# Version:     0.1.0
# Description: GET /api/me/state — incremental sync; user-isolation; since-filter.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from flask import Flask

from asvz_core.storage.db import Database
from asvz_server import storage as st
from asvz_server.migrations import ensure_v2_schema
from asvz_server.routes.me_state import build_blueprint


def _app(tmp_path, monkeypatch):
    monkeypatch.setenv("ASVZ_SERVER_KEY_PATH", str(tmp_path / "server.key"))
    db = Database(path=tmp_path / "x.db")
    st.ensure_server_schema(db)
    ensure_v2_schema(db)
    app = Flask(__name__)
    app.config["DB"] = db
    app.register_blueprint(build_blueprint())
    return app, db


def _seed_user(db, name: str):
    uid = st.upsert_user(db, asvz_username=name, idp="ETH",
                        encrypted_credentials=b"e", is_admin=False)
    _, t = st.issue_bearer_for(db, uid, label="t")
    return uid, t


def _seed_sub(db, user_id: int, *, modified_at: str) -> int:
    cur = db.conn.execute(
        "INSERT INTO subscriptions "
        "(created_at, seed_lesson_id, filter_json, timeframe_end, auto_signin,"
        " notes, user_id, modified_at) "
        "VALUES (?, ?, '{}', ?, 1, '', ?, ?)",
        (modified_at, 100, "2026-12-31", user_id, modified_at),
    )
    return int(cur.lastrowid)


def _seed_lesson(db, lesson_id: int, user_id: int, sub_id: int | None,
                 *, modified_at: str):
    now = datetime(2026, 6, 1, 18, 0, tzinfo=timezone.utc)
    db.conn.execute(
        "INSERT INTO lessons "
        "(id, subscription_id, sport_id, sport_name, facility_id, facility_name,"
        " start_at, end_at, enrollment_from, enrollment_until, status,"
        " auto_signin, cancelled, is_enrolled, places_available,"
        " max_participants, raw_json, user_id, modified_at) "
        "VALUES (?, ?, 7, 'Volley', 1, 'H', ?, ?, ?, ?, 'pending',"
        " 1, 0, 0, 5, 20, ?, ?, ?)",
        (lesson_id, sub_id, now.isoformat(),
         (now + timedelta(hours=1)).isoformat(),
         (now - timedelta(hours=2)).isoformat(), now.isoformat(),
         json.dumps({"title": f"L{lesson_id}"}), user_id, modified_at),
    )


def _seed_attempt(db, lesson_id: int, fired_at: str):
    db.conn.execute(
        "INSERT INTO attempts (lesson_id, fired_at, outcome) VALUES (?, ?, ?)",
        (lesson_id, fired_at, "success"),
    )


def test_state_no_since_returns_full_per_user(tmp_path, monkeypatch):
    app, db = _app(tmp_path, monkeypatch)
    uid_a, ta = _seed_user(db, "alice")
    uid_b, tb = _seed_user(db, "bob")
    sa = _seed_sub(db, uid_a, modified_at="2026-05-01T00:00:00+00:00")
    sb = _seed_sub(db, uid_b, modified_at="2026-05-01T00:00:00+00:00")
    _seed_lesson(db, 7001, uid_a, sa, modified_at="2026-05-02T00:00:00+00:00")
    _seed_lesson(db, 7002, uid_b, sb, modified_at="2026-05-03T00:00:00+00:00")
    _seed_attempt(db, 7001, "2026-05-04T00:00:00+00:00")
    _seed_attempt(db, 7002, "2026-05-04T00:00:00+00:00")
    rA = app.test_client().get(
        "/api/me/state", headers={"Authorization": f"Bearer {ta}"})
    assert rA.status_code == 200
    bA = rA.get_json()
    assert {s["id"] for s in bA["subscriptions"]} == {sa}
    assert {l["id"] for l in bA["lessons"]} == {7001}
    assert {a["lesson_id"] for a in bA["attempts"]} == {7001}


def test_state_since_filters(tmp_path, monkeypatch):
    app, db = _app(tmp_path, monkeypatch)
    uid, t = _seed_user(db, "alice")
    s_old = _seed_sub(db, uid, modified_at="2026-01-01T00:00:00+00:00")
    s_new = _seed_sub(db, uid, modified_at="2026-06-01T00:00:00+00:00")
    _seed_lesson(db, 8001, uid, s_old,
                 modified_at="2026-01-02T00:00:00+00:00")
    _seed_lesson(db, 8002, uid, s_new,
                 modified_at="2026-06-02T00:00:00+00:00")
    _seed_attempt(db, 8001, "2026-01-03T00:00:00+00:00")
    _seed_attempt(db, 8002, "2026-06-03T00:00:00+00:00")
    r = app.test_client().get(
        "/api/me/state?since=2026-05-01T00:00:00+00:00",
        headers={"Authorization": f"Bearer {t}"},
    )
    body = r.get_json()
    assert {s["id"] for s in body["subscriptions"]} == {s_new}
    assert {l["id"] for l in body["lessons"]} == {8002}
    assert {a["lesson_id"] for a in body["attempts"]} == {8002}


def test_state_requires_bearer(tmp_path, monkeypatch):
    app, _ = _app(tmp_path, monkeypatch)
    r = app.test_client().get("/api/me/state")
    assert r.status_code == 401


def test_state_isolation_attempts_via_lesson_join(tmp_path, monkeypatch):
    """Bob seeing his own attempts only — even though both lessons exist."""
    app, db = _app(tmp_path, monkeypatch)
    uid_a, _ = _seed_user(db, "alice")
    uid_b, tb = _seed_user(db, "bob")
    _seed_lesson(db, 9001, uid_a, None,
                 modified_at="2026-05-01T00:00:00+00:00")
    _seed_lesson(db, 9002, uid_b, None,
                 modified_at="2026-05-01T00:00:00+00:00")
    _seed_attempt(db, 9001, "2026-05-02T00:00:00+00:00")
    _seed_attempt(db, 9002, "2026-05-02T00:00:00+00:00")
    r = app.test_client().get(
        "/api/me/state", headers={"Authorization": f"Bearer {tb}"})
    body = r.get_json()
    assert {a["lesson_id"] for a in body["attempts"]} == {9002}
