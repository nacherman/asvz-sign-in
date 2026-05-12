# ============================================================
# File:        src/asvz_core/services/sync_service.py
# Version:     0.2.1
# Description: Background catalog refresh job.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
from datetime import datetime, timezone

from asvz_core.api.lessons import LessonsClient
from asvz_core.matching.filter import matches_subscription
from asvz_core.storage.repos.lessons_repo import LessonsRepo
from asvz_core.storage.repos.subscriptions_repo import SubscriptionsRepo

log = logging.getLogger(__name__)


class SyncService:
    """Refreshes the local lesson cache from the ASVZ API."""

    def __init__(self, lessons_client, subscriptions_repo, lessons_repo):
        self._lessons_client = lessons_client
        self._subscriptions = subscriptions_repo
        self._lessons = lessons_repo

    def refresh_all_subscriptions(self) -> int:
        total = 0
        for sub in self._subscriptions.list_all():
            if sub.id is None:
                continue
            total += self.refresh_one(sub.id)
        return total

    def refresh_one(self, subscription_id: int) -> int:
        sub = next(
            (s for s in self._subscriptions.list_all() if s.id == subscription_id),
            None,
        )
        if sub is None:
            raise ValueError(f"subscription {subscription_id} not found")
        candidates = self._lessons_client.search(
            sport_id=sub.filter.sport_id,
            facility_id=sub.filter.facility_id,
            date_from=datetime.now(timezone.utc).date(),
            date_to=sub.timeframe_end,
        )
        kept = [c for c in candidates if matches_subscription(c, sub.filter)]
        for lesson in kept:
            lesson.subscription_id = sub.id
            self._lessons.upsert(lesson)
        log.info("subscription %s refreshed: %s lessons", sub.id, len(kept))
        return len(kept)
