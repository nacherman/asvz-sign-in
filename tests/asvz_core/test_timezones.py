# ============================================================
# File:        tests/asvz_core/test_timezones.py
# Version:     0.1.0
# Description: Tests for timezone utilities with DST handling.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from asvz_core.utils.timezones import ZURICH, to_utc, to_zurich


def test_to_utc_from_naive() -> None:
    """Test converting naive datetime to UTC (assumes Zurich)."""
    naive_dt = datetime(2026, 1, 15, 12, 0, 0)
    result = to_utc(naive_dt)

    assert result.tzinfo is not None
    assert result.tzinfo == timezone.utc
    expected = datetime(2026, 1, 15, 11, 0, 0, tzinfo=timezone.utc)
    assert result == expected


def test_to_utc_from_utc() -> None:
    """Test converting UTC datetime to UTC (no-op)."""
    utc_dt = datetime(2026, 1, 15, 12, 0, 0, tzinfo=timezone.utc)
    result = to_utc(utc_dt)

    assert result.tzinfo == timezone.utc
    assert result == utc_dt


def test_to_zurich_from_naive() -> None:
    """Test converting naive datetime to Zurich (assumes UTC)."""
    naive_dt = datetime(2026, 1, 15, 12, 0, 0)
    result = to_zurich(naive_dt)

    assert result.tzinfo is not None
    assert result.tzinfo == ZURICH
    expected = datetime(2026, 1, 15, 13, 0, 0, tzinfo=ZURICH)
    assert result == expected


def test_to_zurich_from_utc() -> None:
    """Test converting UTC datetime to Zurich."""
    utc_dt = datetime(2026, 1, 15, 12, 0, 0, tzinfo=timezone.utc)
    result = to_zurich(utc_dt)

    assert result.tzinfo == ZURICH


def test_roundtrip_utc_zurich_winter() -> None:
    """Test roundtrip conversion in winter (UTC+1)."""
    winter_zurich = datetime(2026, 1, 15, 12, 0, 0, tzinfo=ZURICH)

    to_u = to_utc(winter_zurich)
    back = to_zurich(to_u)

    assert back == winter_zurich


def test_roundtrip_utc_zurich_summer() -> None:
    """Test roundtrip conversion in summer (UTC+2 with DST)."""
    summer_zurich = datetime(2026, 7, 15, 12, 0, 0, tzinfo=ZURICH)

    to_u = to_utc(summer_zurich)
    back = to_zurich(to_u)

    assert back == summer_zurich


def test_dst_transition() -> None:
    """Test that DST transitions are handled correctly."""
    march_zurich = datetime(2026, 3, 29, 2, 30, 0, tzinfo=ZURICH)
    utc_result = to_utc(march_zurich)

    utc_expected = datetime(2026, 3, 29, 1, 30, 0, tzinfo=timezone.utc)
    assert utc_result == utc_expected
