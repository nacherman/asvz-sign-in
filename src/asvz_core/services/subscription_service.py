# ============================================================
# File:        src/asvz_core/services/subscription_service.py
# Version:     0.3.0
# Description: Add/remove/recalibrate user subscriptions.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
from datetime import date, datetime, timezone

from asvz_core.api.lessons import LessonsClient
from asvz_core.matching.filter import matches_subscription
from asvz_core.models.subscription import LessonFilter, Subscription
from asvz_core.storage.repos.lessons_repo import LessonsRepo
from asvz_core.storage.repos.subscriptions_repo import SubscriptionsRepo

log = logging.getLogger(__name__)


class SubscriptionService:
    """Manages user subscriptions and matched lessons."""

    def __init__(self, lessons_client, subscriptions_repo, lessons_repo):
        self._lessons_client = lessons_client
        self._subscriptions = subscriptions_repo
        self._lessons = lessons_repo

    def add_from_seed(self, seed_lesson_id, filter, timeframe_end, auto_signin=True):
        seed = self._lessons_client.detail(seed_lesson_id)
        sub = Subscription(
            id=None,
            created_at=datetime.now(timezone.utc),
            seed_lesson_id=seed_lesson_id,
            filter=filter,
            timeframe_end=timeframe_end,
            auto_signin=auto_signin,
        )
        sub.id = self._subscriptions.insert(sub)
        matched = self._find_matching_lessons(seed, filter, timeframe_end)
        # Always include the user's seed lesson, even if the broader
        # search missed it (ASVZ's /Lessons endpoint is occasionally
        # 5xx-flaky and the public fallback can over-filter). The user
        # explicitly typed this lesson's URL; never drop it.
        if seed is not None and not any(m.id == seed.id for m in matched):
            matched.append(seed)
        for lesson in matched:
            lesson.subscription_id = sub.id
            lesson.auto_signin = auto_signin
            self._lessons.upsert(lesson)
        sub.matched_lesson_ids = [m.id for m in matched]
        log.info("subscription %s created with %s matched lessons", sub.id, len(matched))
        return sub

    def remove(self, subscription_id):
        self._subscriptions.delete(subscription_id)

    def recalibrate(self, subscription_id, new_filter):
        """Update the filter on an existing subscription and re-match lessons."""
        sub = next(
            (s for s in self._subscriptions.list_all() if s.id == subscription_id),
            None,
        )
        if sub is None:
            raise ValueError(f"subscription {subscription_id} not found")
        sub.filter = new_filter
        matched = self._find_matching_lessons(None, new_filter, sub.timeframe_end)
        for lesson in matched:
            lesson.subscription_id = sub.id
            self._lessons.upsert(lesson)
        sub.matched_lesson_ids = [m.id for m in matched]
        log.info("subscription %s recalibrated: %s lessons", sub.id, len(matched))
        return sub

    def preview(self, filter, timeframe_end, seed_lesson_id=None):
        seed = self._lessons_client.detail(seed_lesson_id) if seed_lesson_id else None
        matched = self._find_matching_lessons(seed, filter, timeframe_end)
        return len(matched)

    def _find_matching_lessons(self, seed, filter, timeframe_end):
        date_from = seed.start_at.date() if seed is not None else date.today()
        # Pass sport_name AND facility_name so the public-search fallback can
        # bridge the REST↔CMS ID gap (see api/lessons.py:_public_search).
        candidates = self._lessons_client.search(
            sport_id=filter.sport_id,
            facility_id=filter.facility_id,
            date_from=date_from,
            date_to=timeframe_end,
            sport_name=filter.sport_name,
            facility_name=filter.facility_name,
        )
        return [c for c in candidates if matches_subscription(c, filter)]
