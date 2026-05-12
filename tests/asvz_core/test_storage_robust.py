# ============================================================
# File:        tests/asvz_core/test_storage_robust.py
# Version:     0.1.0
# Description: Robustness tests for storage layer (db, repos, FK cascade, threads).
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import threading
from datetime import date, datetime, time, timedelta, timezone

from asvz_core.models.attempt import Attempt, AttemptOutcome
from asvz_core.models.lesson import Lesson, LessonStatus
from asvz_core.models.subscription import LessonFilter, Subscription
from asvz_core.storage.db import Database
from asvz_core.storage.repos.attempts_repo import AttemptsRepo
from asvz_core.storage.repos.lessons_repo import LessonsRepo
from asvz_core.storage.repos.subscriptions_repo import SubscriptionsRepo


def _sub(created_at=None, seed=None, lf=None):
    return Subscription(
        id=None, created_at=created_at or datetime.now(tz=timezone.utc),
        seed_lesson_id=seed, filter=lf or LessonFilter(),
        timeframe_end=date.today() + timedelta(weeks=4),
        auto_signin=True, notes="",
    )


def _lesson(lid, *, sub_id=None, start_at=None, title="Volleyball Mixed"):
    when = start_at or datetime.now(tz=timezone.utc)
    return Lesson(
        id=lid, title=title, sport_id=5, sport_name="Volleyball",
        facility_id=10, facility_name="Polyterrasse",
        start_at=when, end_at=when + timedelta(hours=1),
        enrollment_from=when - timedelta(hours=24),
        enrollment_until=when - timedelta(minutes=15),
        status=LessonStatus.PENDING, subscription_id=sub_id,
    )


def _attempt(lid, fired_at, outcome=AttemptOutcome.SUCCESS):
    return Attempt(id=None, lesson_id=lid, fired_at=fired_at, outcome=outcome,
                   http_status=201, response_excerpt="ok", duration_ms=42)


def test_database_pragma_foreign_keys_on(tmp_path):
    db = Database(path=tmp_path / "fk.db")
    fk = db.conn.execute("PRAGMA foreign_keys").fetchone()[0]
    assert fk == 1
    db.close()


def test_database_migrate_is_idempotent(tmp_path):
    db = Database(path=tmp_path / "migrate.db")
    db._migrate()
    db._migrate()
    rows = db.conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall()
    assert {"subscriptions", "lessons", "attempts"} <= {r["name"] for r in rows}
    db.close()


def test_database_reopen_reads_previous_rows(tmp_path):
    path = tmp_path / "persist.db"
    db1 = Database(path=path)
    sid = SubscriptionsRepo(db1).insert(_sub(seed=777))
    db1.close()
    db2 = Database(path=path)
    subs = SubscriptionsRepo(db2).list_all()
    assert any(s.id == sid and s.seed_lesson_id == 777 for s in subs)
    db2.close()


def test_subscriptions_insert_list_delete(tmp_path):
    db = Database(path=tmp_path / "sub.db")
    repo = SubscriptionsRepo(db)
    sid = repo.insert(_sub(seed=42))
    assert sid > 0
    assert any(s.id == sid for s in repo.list_all())
    repo.delete(sid)
    assert not any(s.id == sid for s in repo.list_all())
    db.close()


def test_subscriptions_filter_roundtrip_with_start_time(tmp_path):
    db = Database(path=tmp_path / "filt.db")
    repo = SubscriptionsRepo(db)
    lf = LessonFilter(sport_id=7, sport_name="Climbing", weekday=3,
                      start_time=time(18, 30), facility_id=11,
                      facility_name="Hoenggerberg", instructor="Anna",
                      title_contains="lead")
    sid = repo.insert(_sub(lf=lf))
    loaded = next(s for s in repo.list_all() if s.id == sid)
    assert (loaded.filter.sport_id, loaded.filter.sport_name,
            loaded.filter.weekday, loaded.filter.start_time,
            loaded.filter.facility_id, loaded.filter.facility_name,
            loaded.filter.instructor, loaded.filter.title_contains) == (
        7, "Climbing", 3, time(18, 30), 11, "Hoenggerberg", "Anna", "lead")
    db.close()


def test_subscriptions_filter_roundtrip_all_none(tmp_path):
    db = Database(path=tmp_path / "filt_none.db")
    repo = SubscriptionsRepo(db)
    sid = repo.insert(_sub(lf=LessonFilter()))
    loaded = next(s for s in repo.list_all() if s.id == sid)
    assert loaded.filter.is_empty()
    assert loaded.filter.start_time is None
    db.close()


def test_subscriptions_list_all_ordered_created_at_desc(tmp_path):
    db = Database(path=tmp_path / "order.db")
    repo = SubscriptionsRepo(db)
    base = datetime(2026, 5, 1, 10, 0, tzinfo=timezone.utc)
    ids = [repo.insert(_sub(created_at=base + timedelta(minutes=o), seed=o))
           for o in range(3)]
    listed_ids = [s.id for s in repo.list_all()]
    assert listed_ids[:3] == list(reversed(ids))
    db.close()


def test_lessons_upsert_preserves_title_via_raw_json(tmp_path):
    db = Database(path=tmp_path / "title.db")
    lessons = LessonsRepo(db)
    lessons.upsert(_lesson(101, title="Yoga Vinyasa"))
    fetched = lessons.get(101)
    assert fetched is not None and fetched.title == "Yoga Vinyasa"
    assert fetched.raw.get("title") == "Yoga Vinyasa"
    db.close()


def test_lessons_upsert_is_idempotent(tmp_path):
    db = Database(path=tmp_path / "idem.db")
    lessons = LessonsRepo(db)
    lessons.upsert(_lesson(202, title="A"))
    lessons.upsert(_lesson(202, title="B"))
    n = db.conn.execute("SELECT COUNT(*) AS n FROM lessons WHERE id=?",
                        (202,)).fetchone()["n"]
    assert n == 1
    assert lessons.get(202).title == "B"
    db.close()


def test_lessons_update_status_persists(tmp_path):
    db = Database(path=tmp_path / "status.db")
    lessons = LessonsRepo(db)
    lessons.upsert(_lesson(303))
    lessons.update_status(303, LessonStatus.SIGNED_UP)
    assert lessons.get(303).status is LessonStatus.SIGNED_UP
    db.close()


def test_lessons_list_for_subscription_ordered_by_start_at(tmp_path):
    db = Database(path=tmp_path / "byord.db")
    sid = SubscriptionsRepo(db).insert(_sub())
    lessons = LessonsRepo(db)
    base = datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc)
    lessons.upsert(_lesson(1, sub_id=sid, start_at=base + timedelta(days=2)))
    lessons.upsert(_lesson(2, sub_id=sid, start_at=base))
    lessons.upsert(_lesson(3, sub_id=sid, start_at=base + timedelta(days=1)))
    rows = lessons.list_for_subscription(sid)
    assert [r.id for r in rows] == [2, 3, 1]
    db.close()


def test_lessons_cascade_delete_with_subscription(tmp_path):
    db = Database(path=tmp_path / "cascade1.db")
    subs = SubscriptionsRepo(db)
    lessons = LessonsRepo(db)
    sid = subs.insert(_sub())
    lessons.upsert(_lesson(401, sub_id=sid))
    lessons.upsert(_lesson(402, sub_id=sid))
    assert len(lessons.list_for_subscription(sid)) == 2
    subs.delete(sid)
    n = db.conn.execute("SELECT COUNT(*) AS n FROM lessons WHERE subscription_id=?",
                        (sid,)).fetchone()["n"]
    assert n == 0 and lessons.get(401) is None and lessons.get(402) is None
    db.close()


def test_attempts_append_recent_for_lesson_ordering_and_limit(tmp_path):
    db = Database(path=tmp_path / "att.db")
    lessons = LessonsRepo(db)
    attempts = AttemptsRepo(db)
    lessons.upsert(_lesson(501))
    lessons.upsert(_lesson(502))
    base = datetime(2026, 7, 1, 12, 0, tzinfo=timezone.utc)
    for offset in range(5):
        attempts.append(_attempt(501, base + timedelta(seconds=offset)))
    attempts.append(_attempt(502, base + timedelta(seconds=99),
                             outcome=AttemptOutcome.FULL))
    recent = attempts.recent(limit=3)
    assert len(recent) == 3 and recent[0].lesson_id == 502
    fired = [a.fired_at for a in recent]
    assert fired == sorted(fired, reverse=True)
    only_501 = attempts.for_lesson(501, limit=2)
    assert len(only_501) == 2 and all(a.lesson_id == 501 for a in only_501)
    assert only_501[0].fired_at > only_501[1].fired_at
    assert len(attempts.for_lesson(501, limit=50)) == 5
    db.close()


def test_attempts_cascade_delete_with_lesson(tmp_path):
    db = Database(path=tmp_path / "cascade2.db")
    lessons = LessonsRepo(db)
    attempts = AttemptsRepo(db)
    lessons.upsert(_lesson(601))
    base = datetime(2026, 7, 5, 9, 0, tzinfo=timezone.utc)
    for offset in range(3):
        attempts.append(_attempt(601, base + timedelta(seconds=offset)))
    assert len(attempts.for_lesson(601)) == 3
    db.conn.execute("DELETE FROM lessons WHERE id=?", (601,))
    n = db.conn.execute("SELECT COUNT(*) AS n FROM attempts WHERE lesson_id=?",
                        (601,)).fetchone()["n"]
    assert n == 0
    db.close()


def test_two_threads_two_repos_share_one_database(tmp_path):
    db = Database(path=tmp_path / "threads.db")
    repo_a = SubscriptionsRepo(db)
    repo_b = SubscriptionsRepo(db)
    errors: list[BaseException] = []

    def writer(repo, seed):
        try:
            for i in range(10):
                repo.insert(_sub(
                    created_at=datetime(2026, 5, 1, 0, 0, i, tzinfo=timezone.utc)
                              + timedelta(milliseconds=seed),
                    seed=seed * 100 + i,
                ))
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    t1 = threading.Thread(target=writer, args=(repo_a, 1))
    t2 = threading.Thread(target=writer, args=(repo_b, 2))
    t1.start(); t2.start()
    t1.join(timeout=10); t2.join(timeout=10)
    assert not errors, f"thread errors: {errors!r}"
    n = db.conn.execute("SELECT COUNT(*) AS n FROM subscriptions").fetchone()["n"]
    assert n == 20
    db.close()
