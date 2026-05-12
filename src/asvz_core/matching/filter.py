# ============================================================
# File:        src/asvz_core/matching/filter.py
# Version:     0.4.0
# Description: Pure-function lesson filter; None field = "any".
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from zoneinfo import ZoneInfo

from asvz_core.models.lesson import Lesson
from asvz_core.models.subscription import LessonFilter

_LOCAL_TZ = ZoneInfo("Europe/Zurich")


def _local_dt(lesson: Lesson):
    """Return the lesson's start as Europe/Zurich-local datetime."""
    sa = lesson.start_at
    if sa.tzinfo is None:
        return sa
    return sa.astimezone(_LOCAL_TZ)


def matches(lesson: Lesson, f: LessonFilter) -> bool:
    """Return True if lesson satisfies the filter (compared in Europe/Zurich).

    **Sport/facility ID handling:** ASVZ has two parallel ID systems —
    ``/tn-api/api/`` returns ``sportId=117909`` & ``facilityId=117950``,
    but the public ``event_search`` (Drupal CMS) returns
    ``sport=["198478"]`` & ``facility=["198525"]`` for the same lesson.
    The filter is built from a seed fetched via the REST API, so it
    carries REST IDs. Lessons returned by the public-search fallback
    carry CMS IDs. A naive ``lesson.sport_id != f.sport_id`` check
    rejects every cross-system match — that's how a Burner-Games-at-
    Bülrain subscription used to match only the seed itself and zero
    of its weekly siblings.

    Fix: when both filter and lesson have IDs that don't match, fall
    back to the human-readable name match (``sport_name`` /
    ``facility_name``). Names are stable across both systems. Only
    reject when both IDs disagree AND names also disagree.
    """
    local = _local_dt(lesson)

    if f.sport_id is not None and lesson.sport_id is not None \
            and lesson.sport_id != f.sport_id:
        # IDs disagree — could be REST vs CMS. Trust the name.
        if not (f.sport_name and lesson.sport_name
                and lesson.sport_name.lower() == f.sport_name.lower()):
            return False
    if f.sport_name and lesson.sport_name \
            and lesson.sport_name.lower() != f.sport_name.lower():
        return False

    if f.weekday is not None and local.weekday() != f.weekday:
        return False
    if f.start_time is not None and local.time() != f.start_time:
        return False

    if f.facility_id is not None and lesson.facility_id is not None \
            and lesson.facility_id != f.facility_id:
        if not (f.facility_name and lesson.facility_name
                and lesson.facility_name.lower() == f.facility_name.lower()):
            return False
    if f.facility_name and lesson.facility_name \
            and lesson.facility_name.lower() != f.facility_name.lower():
        return False

    if f.title_contains and f.title_contains.lower() not in lesson.title.lower():
        return False
    return True


def matches_subscription(lesson: Lesson, f: LessonFilter) -> bool:
    """Alias for matches; used by the subscription service for clarity."""
    return matches(lesson, f)


def filter_from_seed(lesson: Lesson) -> LessonFilter:
    """Pre-populate a filter from a seed lesson, using Europe/Zurich time."""
    local = _local_dt(lesson)
    return LessonFilter(
        sport_id=lesson.sport_id,
        sport_name=lesson.sport_name,
        weekday=local.weekday(),
        start_time=local.time(),
        facility_id=lesson.facility_id,
        facility_name=lesson.facility_name,
    )
