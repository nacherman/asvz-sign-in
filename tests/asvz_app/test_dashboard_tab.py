# ============================================================
# File:        tests/asvz_app/test_dashboard_tab.py
# Version:     0.1.0
# Description: Logic-level tests for dashboard calendar classification + filters.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from asvz_app.widgets.calendar_cell import (
    CalendarColor,
    classify_lesson,
    lessons_by_day,
    local_date,
)
from asvz_core.models.lesson import Lesson, LessonStatus

_NOW = datetime(2026, 5, 10, 12, 0, tzinfo=timezone.utc)


def _lesson(
    lid: int,
    *,
    start: datetime | None = None,
    status: LessonStatus = LessonStatus.PENDING,
    auto_signin: bool = True,
    is_enrolled: bool = False,
    cancelled: bool = False,
    subscription_id: int | None = 7,
) -> Lesson:
    s = start if start is not None else _NOW + timedelta(days=2)
    return Lesson(
        id=lid,
        title=f"Lesson {lid}",
        sport_id=1,
        sport_name="Burnergames",
        facility_id=1,
        facility_name="Polyterrasse",
        start_at=s,
        end_at=s + timedelta(hours=1),
        enrollment_from=s - timedelta(days=1),
        enrollment_until=s,
        places_available=12,
        max_participants=20,
        is_enrolled=is_enrolled,
        cancelled=cancelled,
        status=status,
        auto_signin=auto_signin,
        subscription_id=subscription_id,
        raw={},
    )


# -------- classify_lesson ---------------------------------------------------

def test_classify_future_auto_pending_is_green():
    assert classify_lesson(_lesson(1), now=_NOW) is CalendarColor.GREEN


def test_classify_auto_off_is_grey():
    lesson = _lesson(2, auto_signin=False)
    assert classify_lesson(lesson, now=_NOW) is CalendarColor.GREY


def test_classify_past_lesson_is_grey_even_with_auto_on():
    past = _NOW - timedelta(days=3)
    lesson = _lesson(3, start=past, auto_signin=True)
    assert classify_lesson(lesson, now=_NOW) is CalendarColor.GREY


def test_classify_cancelled_flag_is_grey():
    lesson = _lesson(4, cancelled=True)
    assert classify_lesson(lesson, now=_NOW) is CalendarColor.GREY


def test_classify_status_cancelled_is_grey():
    lesson = _lesson(5, status=LessonStatus.CANCELLED)
    assert classify_lesson(lesson, now=_NOW) is CalendarColor.GREY


def test_classify_enrolled_is_blue_even_when_auto_off():
    lesson = _lesson(6, is_enrolled=True, auto_signin=False)
    assert classify_lesson(lesson, now=_NOW) is CalendarColor.BLUE


def test_classify_enrolled_beats_past():
    """If a lesson is enrolled in the past, blue still wins over grey."""
    past = _NOW - timedelta(days=1)
    lesson = _lesson(7, start=past, is_enrolled=True)
    assert classify_lesson(lesson, now=_NOW) is CalendarColor.BLUE


def test_classify_failed_is_red_even_when_enrolled():
    lesson = _lesson(8, status=LessonStatus.FAILED, is_enrolled=True)
    assert classify_lesson(lesson, now=_NOW) is CalendarColor.RED


def test_classify_naive_start_treated_as_utc():
    naive = (_NOW + timedelta(days=1)).replace(tzinfo=None)
    lesson = _lesson(9, start=naive, auto_signin=True)
    # Future when naive interpreted as UTC.
    assert classify_lesson(lesson, now=_NOW) is CalendarColor.GREEN


# -------- lessons_by_day / local_date ---------------------------------------

def test_lessons_by_day_buckets_and_sorts():
    d0 = datetime(2026, 5, 12, 9, 0, tzinfo=timezone.utc)
    d1 = datetime(2026, 5, 12, 19, 15, tzinfo=timezone.utc)
    d2 = datetime(2026, 5, 13, 7, 30, tzinfo=timezone.utc)
    a = _lesson(101, start=d1)
    b = _lesson(102, start=d0)
    c = _lesson(103, start=d2)
    buckets = lessons_by_day([a, b, c])
    assert set(buckets.keys()) == {date(2026, 5, 12), date(2026, 5, 13)}
    # Sorted within each bucket.
    assert [l.id for l in buckets[date(2026, 5, 12)]] == [102, 101]
    assert [l.id for l in buckets[date(2026, 5, 13)]] == [103]


def test_lessons_by_day_handles_empty():
    assert lessons_by_day([]) == {}


def test_local_date_uses_zurich_when_tz_aware():
    # 23:30 UTC on 2026-05-11 == 01:30 local on 2026-05-12 (CEST offset +2).
    dt = datetime(2026, 5, 11, 23, 30, tzinfo=timezone.utc)
    lesson = _lesson(201, start=dt)
    assert local_date(lesson) == date(2026, 5, 12)


def test_local_date_naive_returns_naive_date():
    naive = datetime(2026, 5, 12, 19, 15)
    lesson = _lesson(202, start=naive)
    assert local_date(lesson) == date(2026, 5, 12)


# -------- time-window filtering --------------------------------------------

def test_filter_today_tomorrow_groupings():
    """The dashboard's today/tomorrow split is just a date equality test."""
    today = date(2026, 5, 10)
    tomorrow = date(2026, 5, 11)
    later = date(2026, 5, 13)

    def at(d: date, hour: int) -> datetime:
        return datetime(d.year, d.month, d.day, hour, 0, tzinfo=timezone.utc)

    lessons = [
        _lesson(1, start=at(today, 9)),
        _lesson(2, start=at(tomorrow, 19)),
        _lesson(3, start=at(later, 7)),
    ]
    todays = [l for l in lessons if local_date(l) == today]
    tomorrows = [l for l in lessons if local_date(l) == tomorrow]
    assert [l.id for l in todays] == [1]
    assert [l.id for l in tomorrows] == [2]


# -------- "show ALL matched" semantics -------------------------------------

def test_grey_lesson_with_auto_off_is_still_visible():
    """User opted a lesson out; calendar still shows it but grey."""
    lessons = [
        _lesson(1, auto_signin=True),       # green
        _lesson(2, auto_signin=False),      # grey, but visible
        _lesson(3, is_enrolled=True),       # blue
    ]
    buckets = lessons_by_day(lessons)
    # All three end up bucketed (calendar will render every one).
    total = sum(len(v) for v in buckets.values())
    assert total == 3
    colors = {l.id: classify_lesson(l, now=_NOW) for l in lessons}
    assert colors == {
        1: CalendarColor.GREEN,
        2: CalendarColor.GREY,
        3: CalendarColor.BLUE,
    }
