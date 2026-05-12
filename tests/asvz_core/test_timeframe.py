# ============================================================
# File:        tests/asvz_core/test_timeframe.py
# Version:     0.1.0
# Description: Unit tests for matching.timeframe.parse_timeframe.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import date, timedelta

import pytest

from asvz_core.matching.timeframe import parse_timeframe


def test_weeks_shorthand() -> None:
    today = date(2026, 5, 7)
    assert parse_timeframe("4 weeks", today=today) == today + timedelta(weeks=4)
    assert parse_timeframe("2w", today=today) == today + timedelta(weeks=2)


def test_days_shorthand() -> None:
    today = date(2026, 5, 7)
    assert parse_timeframe("14 days", today=today) == today + timedelta(days=14)


def test_iso_date() -> None:
    assert parse_timeframe("2026-06-30") == date(2026, 6, 30)


def test_invalid_raises() -> None:
    with pytest.raises(ValueError):
        parse_timeframe("forever")
