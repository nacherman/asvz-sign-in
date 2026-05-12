# ============================================================
# File:        src/asvz_core/matching/timeframe.py
# Version:     0.1.0
# Description: Parses user timeframe strings into a date range.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import re
from datetime import date, timedelta

_WEEKS_RE = re.compile(r"^\s*(\d+)\s*(week|weeks|w|woche|wochen)\s*$", re.I)
_DAYS_RE = re.compile(r"^\s*(\d+)\s*(day|days|d|tag|tage)\s*$", re.I)


def parse_timeframe(text: str, today: date | None = None) -> date:
    """Parse '4 weeks', '14 days', '2026-06-30', or 'until 30.06' into a date."""
    today = today or date.today()
    s = text.strip()

    m = _WEEKS_RE.match(s)
    if m:
        return today + timedelta(weeks=int(m.group(1)))

    m = _DAYS_RE.match(s)
    if m:
        return today + timedelta(days=int(m.group(1)))

    if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        return date.fromisoformat(s)

    raise ValueError(f"Unrecognised timeframe: {text!r}")
