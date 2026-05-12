# ============================================================
# File:        tests/asvz_app/test_dashboard_calendar.py
# Version:     0.1.0
# Description: Dashboard calendar populates with lessons from the repo.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from PyQt6.QtWidgets import QApplication

from asvz_app.app_controller import AppController
from asvz_app.tabs.dashboard_tab import DashboardTab
from asvz_core.models.lesson import Lesson, LessonStatus
from asvz_core.models.subscription import Subscription
from asvz_core.storage.db import Database
from asvz_core.storage.repos.lessons_repo import LessonsRepo
from asvz_core.storage.repos.subscriptions_repo import SubscriptionsRepo


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def repo(tmp_path):
    db = Database(path=tmp_path / "test.db")
    return LessonsRepo(db), SubscriptionsRepo(db)


def _make_lesson(lid: int, start: datetime, subscription_id=None) -> Lesson:
    return Lesson(
        id=lid, title=f"Training {lid}", sport_id=1, sport_name="Kondi",
        facility_id=1, facility_name="Polyterrasse",
        start_at=start, end_at=start + timedelta(hours=1),
        enrollment_from=start - timedelta(days=1),
        enrollment_until=start,
        places_available=20, max_participants=20,
        is_enrolled=False, cancelled=False,
        status=LessonStatus.PENDING,
        subscription_id=subscription_id, raw={},
    )


def test_dashboard_populates_calendar_on_lessons_changed(qapp, repo):
    lessons_repo, subs_repo = repo
    sub = subs_repo.create(
        Subscription(filter=None, timeframe_end=date.today() + timedelta(days=30),
                     auto_signin=True),
    ) if hasattr(subs_repo, "create") else None
    today_dt = datetime.now(timezone.utc).replace(microsecond=0)
    lessons_repo.upsert(_make_lesson(1, today_dt))
    lessons_repo.upsert(_make_lesson(2, today_dt + timedelta(days=1, hours=2)))
    lessons_repo.upsert(_make_lesson(3, today_dt + timedelta(days=5, hours=3)))

    ctrl = AppController()
    ctrl.attach_services(
        signup=None, subscription=None, lessons_repo=lessons_repo,
        auth_login=lambda *a: None,
    )
    tab = DashboardTab(controller=ctrl)
    qapp.processEvents()

    cal = tab.calendar
    assert len(cal._lessons_by_date) >= 2, (
        f"calendar should have ≥2 dates with lessons, got {len(cal._lessons_by_date)}"
    )

    ctrl.lessons_changed.emit()
    qapp.processEvents()
    assert len(cal._lessons_by_date) >= 2


def test_dashboard_today_tomorrow_lists(qapp, repo):
    lessons_repo, _ = repo
    today_dt = datetime.now(timezone.utc).replace(hour=10, minute=0, second=0, microsecond=0)
    lessons_repo.upsert(_make_lesson(11, today_dt))
    lessons_repo.upsert(_make_lesson(12, today_dt + timedelta(days=1, hours=1)))

    ctrl = AppController()
    ctrl.attach_services(
        signup=None, subscription=None, lessons_repo=lessons_repo,
        auth_login=lambda *a: None,
    )
    tab = DashboardTab(controller=ctrl)
    qapp.processEvents()

    today_container = tab.today_list.widget()
    today_layout = today_container.layout()
    today_texts = [
        today_layout.itemAt(i).widget().text()
        for i in range(today_layout.count())
        if today_layout.itemAt(i).widget()
    ]
    assert any("Training 11" in t for t in today_texts), today_texts

    tomorrow_container = tab.tomorrow_list.widget()
    tomorrow_layout = tomorrow_container.layout()
    tomorrow_texts = [
        tomorrow_layout.itemAt(i).widget().text()
        for i in range(tomorrow_layout.count())
        if tomorrow_layout.itemAt(i).widget()
    ]
    assert any("Training 12" in t for t in tomorrow_texts), tomorrow_texts


def test_repo_list_all_and_between(tmp_path):
    db = Database(path=tmp_path / "x.db")
    repo = LessonsRepo(db)
    base = datetime(2026, 5, 9, 10, tzinfo=timezone.utc)
    repo.upsert(_make_lesson(1, base))
    repo.upsert(_make_lesson(2, base + timedelta(days=1)))
    repo.upsert(_make_lesson(3, base + timedelta(days=2)))
    assert len(repo.list_all()) == 3
    one_day = repo.list_between(
        base.isoformat(), (base + timedelta(days=1)).isoformat()
    )
    assert len(one_day) == 1
    assert one_day[0].id == 1
