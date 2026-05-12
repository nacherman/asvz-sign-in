# ============================================================
# File:        src/asvz_core/api/lessons.py
# Version:     0.5.0
# Description: Lesson search and detail endpoints with public-search fallback.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
import re
from datetime import date, datetime, timezone

import requests

from asvz_core.api.client import ApiClient
from asvz_core.models.lesson import Lesson, LessonStatus

log = logging.getLogger(__name__)

PUBLIC_SEARCH_URL = "https://asvz.ch/asvz_api/event_search"
PUBLIC_SEARCH_LIMIT = 300
LESSON_URL_RE = re.compile(r"/tn/lessons/(\d+)")


class LessonsClient:
    """Thin facade over the /Lessons endpoints."""

    def __init__(self, api: ApiClient) -> None:
        self._api = api

    def detail(self, lesson_id: int) -> Lesson:
        """Fetch one lesson by ID. Public endpoint, no auth required.

        Empirically: when the ApiClient's Session carries a stale Bearer
        (e.g. SAML expired between launch and click), ASVZ's
        ``/Lessons/{id}`` endpoint returns **500 Internal Server
        Error** rather than 401. Their server crashes trying to
        resolve an unknown JWT on what is otherwise a public route.

        Strip the ``Authorization`` header for this one request so the
        public endpoint is always reachable, regardless of bearer
        freshness. Connection pooling is keyed by (host, port,
        scheme) — not by headers — so the Session's keep-alive pool is
        still shared with the authenticated POST path. Pre-warm
        therefore still works.
        """
        r = self._api.get(
            f"/Lessons/{lesson_id}",
            headers={"Authorization": None},  # requests drops a None header.
        )
        r.raise_for_status()
        body = r.json()
        raw = body.get("data", body) if isinstance(body, dict) else body
        return self._parse_lesson(raw)

    def search(self, sport_id=None, facility_id=None, date_from=None,
               date_to=None, limit=200, *,
               sport_name: str | None = None,
               facility_name: str | None = None):
        """Search lessons. Falls back to public event_search on 5xx.

        ASVZ runs two parallel ID namespaces (see notes in
        ``matching/filter.py`` and ``api/lessons.py:_parse_public_event``).
        The REST ``/Lessons`` endpoint accepts REST IDs; the public
        ``event_search`` returns CMS IDs that don't match. So when we
        fall through to the public search, an ID-only filter rejects
        every match. ``sport_name`` and ``facility_name`` are the
        canonical bridge — same strings in both systems. Pass them in
        whenever you have them and the public fallback uses them
        instead of (or in addition to) the IDs.
        """
        params = {"take": limit}
        if sport_id is not None:
            params["f[sport]"] = sport_id
        if facility_id is not None:
            params["f[facility]"] = facility_id
        if date_from is not None:
            params["from"] = date_from.isoformat()
        if date_to is not None:
            params["to"] = date_to.isoformat()
        # ASVZ's authenticated /Lessons search endpoint is known to be
        # slow/unreliable (often 5xx or read-timeout under load — see
        # research/asvz_api_discovery_2026-05-08.md). Falling back to
        # the public Drupal event_search is the *expected* path, not
        # an error. Log at INFO so it doesn't look like a bug.
        try:
            r = self._api.get("/Lessons", params=params)
        except requests.RequestException as exc:
            log.info("/Lessons unreachable (%s); using public fallback", exc)
            return self._public_search(
                sport_id, date_from, date_to, limit,
                sport_name=sport_name, facility_name=facility_name,
            )
        if r.status_code >= 500:
            log.info("/Lessons returned %s; using public fallback", r.status_code)
            return self._public_search(
                sport_id, date_from, date_to, limit,
                sport_name=sport_name, facility_name=facility_name,
            )
        r.raise_for_status()
        body = r.json()
        if isinstance(body, dict):
            items = body.get("data", body)
        else:
            items = body
        if isinstance(items, dict):
            items = items.get("items") or items.get("results") or []
        results = []
        for raw in items or []:
            try:
                results.append(self._parse_lesson(raw))
            except (KeyError, TypeError, ValueError) as exc:
                log.warning("skipping unparseable lesson: %s", exc)
        return results

    def _public_search(self, sport_id, date_from, date_to, limit, *,
                       sport_name: str | None = None,
                       facility_name: str | None = None):
        """Fallback to https://asvz.ch/asvz_api/event_search (no auth).

        Pages through results until either the date_to boundary is past
        or the global total is exhausted. Each page is 300 items, ~600 ms.

        Filtering precedence: ``sport_name`` / ``facility_name``
        (case-insensitive equality) wins over ``sport_id`` /
        ``facility_id``. The public endpoint emits CMS IDs (e.g.
        sport=198478) that do NOT match the REST IDs (e.g. 117909) the
        caller has from the seed lesson — so ID-only filters drop the
        weekly siblings even when ASVZ publishes them. Names are the
        same string across both systems and survive the conversion.
        """
        results = []
        offset = 0
        page_size = PUBLIC_SEARCH_LIMIT
        max_pages = 60  # 60 * 300 = 18000 — covers the entire ASVZ DB if needed
        sn = (sport_name or "").strip().lower()
        fn = (facility_name or "").strip().lower()
        while max_pages > 0:
            max_pages -= 1
            params = {"_format": "json", "limit": page_size, "offset": offset}
            try:
                resp = requests.get(PUBLIC_SEARCH_URL, params=params, timeout=15.0)
                resp.raise_for_status()
                body = resp.json()
            except requests.RequestException as exc:
                log.error("public event_search failed at offset=%s: %s", offset, exc)
                break
            page = body.get("results", []) or []
            if not page:
                break
            page_max_date = None
            for raw in page:
                try:
                    lesson = self._parse_public_event(raw)
                except (KeyError, TypeError, ValueError) as exc:
                    # ASVZ's event_search mixes bookable lessons with
                    # info-only events (no enrollment_from). Those
                    # raise KeyError on 'oe_from_date' here. They're
                    # not bookable, so skipping is correct — drop the
                    # warning to DEBUG to keep logs clean.
                    log.debug("skipping non-lesson event (%s)", exc)
                    continue
                if lesson is None:
                    continue
                page_max_date = max(page_max_date or lesson.start_at, lesson.start_at)

                # Sport filter — prefer name; fall back to ID iff no name given
                if sn:
                    if (lesson.sport_name or "").strip().lower() != sn:
                        continue
                elif sport_id is not None and lesson.sport_id != sport_id:
                    continue

                # Facility filter — prefer name; fall back to ID iff no name given
                if fn:
                    if (lesson.facility_name or "").strip().lower() != fn:
                        continue

                if date_from is not None and lesson.start_at.date() < date_from:
                    continue
                if date_to is not None and lesson.start_at.date() > date_to:
                    continue
                results.append(lesson)
            offset += page_size
            if date_to is not None and page_max_date is not None \
                    and page_max_date.date() > date_to:
                break
            total = body.get("count", {}).get("total", 0)
            if offset >= total:
                break
        log.info(
            "public_search returned %s lessons across %s offset (sport=%r/%s fac=%r)",
            len(results), offset, sport_name, sport_id, facility_name,
        )
        return results

    @staticmethod
    def _parse_public_event(raw: dict) -> Lesson | None:
        """Parse a Drupal event_search result; return None for non-lesson rows."""
        url = raw.get("url", "")
        m = LESSON_URL_RE.search(url)
        if not m:
            return None
        lesson_id = int(m.group(1))
        start_at = _iso(raw["from_date"])
        end_at = _iso(raw["to_date"])
        enrol_from = _iso(raw["oe_from_date"])
        enrol_until = _iso(raw["oe_to_date"])
        sport_id_list = raw.get("sport") or []
        sport_id = int(sport_id_list[0]) if sport_id_list else None
        facility_list = raw.get("facility") or []
        facility_id = int(facility_list[0]) if facility_list else None
        facility_name = ", ".join(raw.get("facility_name") or [])
        places = int(raw.get("places_free", 0))
        max_p = int(raw.get("places_max", 0))
        return Lesson(
            id=lesson_id,
            title=raw.get("title", "") or raw.get("sport_name", ""),
            sport_id=sport_id,
            sport_name=raw.get("sport_name", ""),
            facility_id=facility_id,
            facility_name=facility_name,
            start_at=start_at,
            end_at=end_at,
            enrollment_from=enrol_from,
            enrollment_until=enrol_until,
            places_available=places,
            max_participants=max_p,
            is_enrolled=False,
            cancelled=bool(raw.get("cancelled", False)),
            status=LessonStatus.PENDING,
            raw=raw,
        )

    @staticmethod
    def _parse_lesson(raw: dict) -> Lesson:
        """Parse a lesson dict into the Lesson model. Tolerates both old and new shapes."""
        # Field name fallbacks: live API uses starts/ends/participantsMax/facilities[].
        start_at = _iso(raw.get("starts") or raw["startDate"])
        end_at = _iso(raw.get("ends") or raw["endDate"])
        enrol_from = _iso(raw["enrollmentFrom"])
        enrol_until = _iso(raw["enrollmentUntil"])

        facilities = raw.get("facilities") or []
        if facilities:
            facility_id = facilities[0].get("facilityId")
            facility_name = facilities[0].get("name") or facilities[0].get("nameShort", "")
        else:
            facility_id = raw.get("facilityId")
            facility_name = raw.get("facilityName", "")

        max_p = int(raw.get("participantsMax") or raw.get("maxParticipants", 0))
        cur_p = int(raw.get("participantCount", 0))
        places = int(raw.get("placesAvailable", max_p - cur_p))

        cancelled = raw.get("cancellationDate") is not None
        if cancelled is False and "cancelled" in raw:
            cancelled = bool(raw["cancelled"])

        is_enrolled = bool(raw.get("isEnrolled", False))

        return Lesson(
            id=int(raw["id"]),
            title=raw.get("title") or raw.get("sportName", ""),
            sport_id=raw.get("sportId"),
            sport_name=raw.get("sportName", ""),
            facility_id=facility_id,
            facility_name=facility_name,
            start_at=start_at,
            end_at=end_at,
            enrollment_from=enrol_from,
            enrollment_until=enrol_until,
            places_available=places,
            max_participants=max_p,
            is_enrolled=is_enrolled,
            cancelled=cancelled,
            status=LessonStatus.SIGNED_UP if is_enrolled else LessonStatus.PENDING,
            raw=raw,
        )


def _iso(value: str) -> datetime:
    """Parse ISO 8601 string → UTC-aware datetime."""
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)
