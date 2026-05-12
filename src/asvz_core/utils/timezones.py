# ============================================================
# File:        src/asvz_core/utils/timezones.py
# Version:     0.1.0
# Description: Europe/Zurich helpers; internal storage in UTC.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

ZURICH = ZoneInfo("Europe/Zurich")
UTC = timezone.utc


def to_utc(dt: datetime) -> datetime:
    """Return a UTC datetime; naive inputs are assumed Europe/Zurich."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZURICH)
    return dt.astimezone(UTC)


def to_zurich(dt: datetime) -> datetime:
    """Return a Zurich-localized datetime; naive inputs are assumed UTC."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(ZURICH)
