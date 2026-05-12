# ============================================================
# File:        tests/asvz_core/test_filter.py
# Version:     0.1.0
# Description: Unit tests for matching.filter.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import datetime, time

import pytest

from asvz_core.matching.filter import matches
from asvz_core.models.lesson import Lesson
from asvz_core.models.subscription import LessonFilter


def _lesson(**overrides) -> Lesson:
    base = dict(
        id=1, title="Volleyball Aktiv", sport_id=22, sport_name="Volleyball",
        facility_id=14, facility_name="Polyterrasse",
        start_at=datetime(2026, 5, 11, 18, 0),
        end_at=datetime(2026, 5, 11, 19, 0),
        enrollment_from=datetime(2026, 5, 10, 18, 0),
        enrollment_until=datetime(2026, 5, 11, 17, 30),
    )
    base.update(overrides)
    return Lesson(**base)


def test_empty_filter_matches_anything() -> None:
    assert matches(_lesson(), LessonFilter()) is True


def test_sport_id_mismatch() -> None:
    assert matches(_lesson(), LessonFilter(sport_id=99)) is False


def test_weekday_match() -> None:
    # 2026-05-11 is a Monday (weekday 0)
    assert matches(_lesson(), LessonFilter(weekday=0)) is True
    assert matches(_lesson(), LessonFilter(weekday=2)) is False


def test_start_time_exact() -> None:
    assert matches(_lesson(), LessonFilter(start_time=time(18, 0))) is True
    assert matches(_lesson(), LessonFilter(start_time=time(19, 0))) is False
