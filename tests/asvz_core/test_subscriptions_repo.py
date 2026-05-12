# ============================================================
# File:        tests/asvz_core/test_subscriptions_repo.py
# Version:     0.1.0
# Description: Unit tests for subscriptions repository CRUD.
# Author:      Nils Achermann
# ============================================================

from datetime import datetime
from datetime import date

from asvz_core.models.subscription import LessonFilter
from asvz_core.models.subscription import Subscription
from asvz_core.storage.db import Database
from asvz_core.storage.repos.subscriptions_repo import SubscriptionsRepo


def test_subscriptions_repo_insert_and_list(tmp_path):
    """Test inserting and listing subscriptions."""
    db = Database(tmp_path / "test.db")
    repo = SubscriptionsRepo(db)

    filter_obj = LessonFilter(sport_id=5)
    sub = Subscription(
        id=None,
        created_at=datetime.utcnow(),
        seed_lesson_id=123,
        filter=filter_obj,
        timeframe_end=date.today(),
        auto_signin=True,
        notes="Test sub",
    )

    sub_id = repo.insert(sub)
    assert sub_id > 0

    subs = repo.list_all()
    assert len(subs) >= 1
    assert any(s.id == sub_id for s in subs)


def test_subscriptions_repo_filter_roundtrip(tmp_path):
    """Test that filter JSON survives round-trip."""
    db = Database(tmp_path / "test.db")
    repo = SubscriptionsRepo(db)

    from datetime import time

    filter_obj = LessonFilter(
        sport_id=5,
        sport_name="Volleyball",
        weekday=1,
        start_time=time(18, 0),
        facility_id=10,
    )

    sub = Subscription(
        id=None,
        created_at=datetime.utcnow(),
        seed_lesson_id=123,
        filter=filter_obj,
        timeframe_end=date.today(),
    )

    sub_id = repo.insert(sub)
    subs = repo.list_all()
    loaded = next((s for s in subs if s.id == sub_id), None)

    assert loaded is not None
    assert loaded.filter.sport_id == 5
    assert loaded.filter.sport_name == "Volleyball"
    assert loaded.filter.weekday == 1
    assert loaded.filter.facility_id == 10


def test_subscriptions_repo_delete(tmp_path):
    """Test deleting a subscription."""
    db = Database(tmp_path / "test.db")
    repo = SubscriptionsRepo(db)

    sub = Subscription(
        id=None,
        created_at=datetime.utcnow(),
        seed_lesson_id=123,
        filter=LessonFilter(),
        timeframe_end=date.today(),
    )

    sub_id = repo.insert(sub)
    repo.delete(sub_id)

    subs = repo.list_all()
    assert not any(s.id == sub_id for s in subs)
