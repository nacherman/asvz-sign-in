# ============================================================
# File:        tests/asvz_server/test_routes_subscriptions.py
# Version:     0.1.0
# Description: /api/me/subscriptions — real CRUD + per-user isolation.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from flask import Flask

from asvz_core.models.lesson import Lesson, LessonStatus
from asvz_core.storage.db import Database
from asvz_server import storage as st
from asvz_server.migrations import ensure_v2_schema
from asvz_server.routes.subscriptions import build_blueprint


class _FakeLessonsClient:
    """Stub LessonsClient: returns a fixed seed lesson + matching list."""

    def __init__(self, seed: Lesson, matches: list[Lesson]):
        self._seed = seed
        self._matches = matches
        self.detail_calls: list[int] = []
        self.search_calls: list[tuple] = []

    def detail(self, lesson_id: int) -> Lesson:
        self.detail_calls.append(int(lesson_id))
        return self._seed

    def search(self, sport_id=None, facility_id=None, date_from=None,
               date_to=None, limit=200, *,
               sport_name=None, facility_name=None):
        # sport_name + facility_name are name-based cross-system fallbacks
        # (see api/lessons.py:_public_search). Tests don't need to exercise
        # them; we just accept the kwargs.
        self.search_calls.append((sport_id, facility_id, date_from, date_to,
                                  sport_name, facility_name))
        return list(self._matches)


def _mk_lesson(lid: int, sport_id: int = 7) -> Lesson:
    now = datetime(2026, 6, 1, 18, 0, tzinfo=timezone.utc)
    return Lesson(
        id=lid, title=f"Lesson {lid}", sport_id=sport_id,
        sport_name="Volley", facility_id=1, facility_name="Hönggerberg",
        start_at=now + timedelta(days=lid),
        end_at=now + timedelta(days=lid, hours=1),
        enrollment_from=now + timedelta(days=lid, hours=-2),
        enrollment_until=now + timedelta(days=lid),
        places_available=5, max_participants=20,
        status=LessonStatus.PENDING,
    )


def _app(tmp_path, monkeypatch, fake_client: _FakeLessonsClient):
    monkeypatch.setenv("ASVZ_SERVER_KEY_PATH", str(tmp_path / "server.key"))
    db = Database(path=tmp_path / "x.db")
    st.ensure_server_schema(db)
    ensure_v2_schema(db)
    app = Flask(__name__)
    app.config["DB"] = db
    app.register_blueprint(
        build_blueprint(lessons_client_factory=lambda: fake_client)
    )
    return app, db


def _seed_user(db, name: str):
    uid = st.upsert_user(db, asvz_username=name, idp="ETH",
                        encrypted_credentials=b"e", is_admin=False)
    _, t = st.issue_bearer_for(db, uid, label="t")
    return uid, t


def test_post_subscription_creates_and_stamps_user(tmp_path, monkeypatch):
    seed = _mk_lesson(101)
    matches = [_mk_lesson(101), _mk_lesson(102)]
    fake = _FakeLessonsClient(seed, matches)
    app, db = _app(tmp_path, monkeypatch, fake)
    uid, t = _seed_user(db, "alice")
    r = app.test_client().post(
        "/api/me/subscriptions",
        headers={"Authorization": f"Bearer {t}"},
        json={"seed_lesson_url": "https://schalter.asvz.ch/tn/lessons/101",
              "timeframe": "4 weeks"},
    )
    assert r.status_code == 201, r.data
    body = r.get_json()
    assert isinstance(body["id"], int)
    assert body["matched_lesson_count"] == 2
    sub_row = db.conn.execute(
        "SELECT user_id FROM subscriptions WHERE id = ?", (body["id"],)
    ).fetchone()
    assert sub_row["user_id"] == uid
    lessons = db.conn.execute(
        "SELECT id, user_id FROM lessons WHERE user_id = ?", (uid,)
    ).fetchall()
    assert {r["id"] for r in lessons} == {101, 102}


def test_post_subscription_via_seed_lesson_id(tmp_path, monkeypatch):
    seed = _mk_lesson(202)
    fake = _FakeLessonsClient(seed, [_mk_lesson(202)])
    app, db = _app(tmp_path, monkeypatch, fake)
    _, t = _seed_user(db, "bob")
    r = app.test_client().post(
        "/api/me/subscriptions",
        headers={"Authorization": f"Bearer {t}"},
        json={"seed_lesson_id": 202, "timeframe": "1 week"},
    )
    assert r.status_code == 201
    assert fake.detail_calls == [202]


def test_get_subscriptions_isolates_users(tmp_path, monkeypatch):
    seed = _mk_lesson(301)
    fake = _FakeLessonsClient(seed, [_mk_lesson(301)])
    app, db = _app(tmp_path, monkeypatch, fake)
    uid_a, ta = _seed_user(db, "alice")
    uid_b, tb = _seed_user(db, "bob")
    c = app.test_client()
    rA = c.post("/api/me/subscriptions",
                headers={"Authorization": f"Bearer {ta}"},
                json={"seed_lesson_id": 301, "timeframe": "1 week"})
    rB = c.post("/api/me/subscriptions",
                headers={"Authorization": f"Bearer {tb}"},
                json={"seed_lesson_id": 301, "timeframe": "1 week"})
    assert rA.status_code == 201 and rB.status_code == 201
    # Each user sees only their own sub.
    listA = c.get("/api/me/subscriptions",
                  headers={"Authorization": f"Bearer {ta}"}).get_json()
    listB = c.get("/api/me/subscriptions",
                  headers={"Authorization": f"Bearer {tb}"}).get_json()
    assert len(listA) == 1 and listA[0]["id"] == rA.get_json()["id"]
    assert len(listB) == 1 and listB[0]["id"] == rB.get_json()["id"]
    assert listA[0]["id"] != listB[0]["id"]


def test_delete_others_subscription_returns_404(tmp_path, monkeypatch):
    seed = _mk_lesson(401)
    fake = _FakeLessonsClient(seed, [_mk_lesson(401)])
    app, db = _app(tmp_path, monkeypatch, fake)
    _, ta = _seed_user(db, "alice")
    _, tb = _seed_user(db, "bob")
    c = app.test_client()
    rA = c.post("/api/me/subscriptions",
                headers={"Authorization": f"Bearer {ta}"},
                json={"seed_lesson_id": 401, "timeframe": "1 week"})
    sub_id = rA.get_json()["id"]
    # Bob tries to delete Alice's sub.
    r404 = c.delete(f"/api/me/subscriptions/{sub_id}",
                    headers={"Authorization": f"Bearer {tb}"})
    assert r404.status_code == 404
    # Confirm sub still exists.
    assert db.conn.execute(
        "SELECT 1 FROM subscriptions WHERE id = ?", (sub_id,)
    ).fetchone() is not None


def test_delete_own_subscription_succeeds(tmp_path, monkeypatch):
    seed = _mk_lesson(501)
    fake = _FakeLessonsClient(seed, [_mk_lesson(501)])
    app, db = _app(tmp_path, monkeypatch, fake)
    uid, t = _seed_user(db, "alice")
    c = app.test_client()
    rA = c.post("/api/me/subscriptions",
                headers={"Authorization": f"Bearer {t}"},
                json={"seed_lesson_id": 501, "timeframe": "1 week"})
    sub_id = rA.get_json()["id"]
    r = c.delete(f"/api/me/subscriptions/{sub_id}",
                 headers={"Authorization": f"Bearer {t}"})
    assert r.status_code == 204
    assert db.conn.execute(
        "SELECT 1 FROM subscriptions WHERE id = ?", (sub_id,)
    ).fetchone() is None


def test_post_requires_seed_and_timeframe(tmp_path, monkeypatch):
    seed = _mk_lesson(601)
    fake = _FakeLessonsClient(seed, [])
    app, db = _app(tmp_path, monkeypatch, fake)
    _, t = _seed_user(db, "alice")
    c = app.test_client()
    r = c.post("/api/me/subscriptions",
               headers={"Authorization": f"Bearer {t}"},
               json={"timeframe": "1 week"})
    assert r.status_code == 400
    r = c.post("/api/me/subscriptions",
               headers={"Authorization": f"Bearer {t}"},
               json={"seed_lesson_id": 601})
    assert r.status_code == 400


def test_get_subscriptions_requires_bearer(tmp_path, monkeypatch):
    fake = _FakeLessonsClient(_mk_lesson(1), [])
    app, _ = _app(tmp_path, monkeypatch, fake)
    r = app.test_client().get("/api/me/subscriptions")
    assert r.status_code == 401
