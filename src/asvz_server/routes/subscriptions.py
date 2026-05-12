# ============================================================
# File:        src/asvz_server/routes/subscriptions.py
# Version:     0.3.0
# Description: /api/me/subscriptions — real per-user subscription CRUD.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
import re
from datetime import time as _time

from flask import Blueprint, current_app, g, jsonify, request

from asvz_core.api.client import ApiClient
from asvz_core.api.lessons import LessonsClient
from asvz_core.matching.timeframe import parse_timeframe
from asvz_core.models.subscription import LessonFilter
from asvz_core.services.subscription_service import SubscriptionService
from asvz_core.storage.repos.lessons_repo import LessonsRepo
from asvz_core.storage.repos.subscriptions_repo import SubscriptionsRepo
from asvz_server import storage as st
from asvz_server.auth import require_auth


def _normalise_filter_payload(raw: dict | None) -> dict:
    """Convert JSON-friendly types in a filter payload back to Python types.

    The client serialises ``LessonFilter.start_time`` (a ``datetime.time``)
    as an ISO-8601 string. ``LessonFilter(**dict)`` would then store the
    raw string, and downstream code (``subscriptions_repo.upsert`` calling
    ``.isoformat()``, ``matches()`` comparing against ``local.time()``)
    blows up or silently mismatches. Parse it back to a ``time`` here.
    """
    if not raw:
        return {}
    out = dict(raw)
    st_raw = out.get("start_time")
    if isinstance(st_raw, str) and st_raw:
        try:
            out["start_time"] = _time.fromisoformat(st_raw)
        except ValueError:
            out["start_time"] = None
    return out

log = logging.getLogger(__name__)

_LESSON_URL_RE = re.compile(r"lessons/(\d+)", re.IGNORECASE)


def _parse_lesson_url(url: str) -> int | None:
    if not url:
        return None
    m = _LESSON_URL_RE.search(url)
    return int(m.group(1)) if m else None


def _row_to_dict(row) -> dict:
    return {
        "id": row["id"],
        "seed_lesson_id": row["seed_lesson_id"],
        "filter": row["filter_json"],
        "timeframe_end": row["timeframe_end"],
        "auto_signin": bool(row["auto_signin"]),
        "created_at": row["created_at"],
        "modified_at": row["modified_at"],
    }


def build_blueprint(*, lessons_client_factory=None) -> Blueprint:
    """Build the /api/me/subscriptions blueprint.

    `lessons_client_factory` produces a LessonsClient on demand so tests
    can inject a fake without monkeypatching at import time.
    """
    bp = Blueprint("me_subscriptions", __name__, url_prefix="/api/me")
    factory = lessons_client_factory or (lambda: LessonsClient(ApiClient()))

    @bp.get("/subscriptions")
    @require_auth
    def list_mine():
        db = current_app.config["DB"]
        rows = db.conn.execute(
            "SELECT * FROM subscriptions WHERE user_id = ? "
            "ORDER BY created_at DESC",
            (g.user["id"],),
        ).fetchall()
        return jsonify([_row_to_dict(r) for r in rows])

    @bp.post("/subscriptions")
    @require_auth
    def create():
        body = request.get_json(silent=True) or {}
        seed_id = body.get("seed_lesson_id")
        if seed_id is None and isinstance(body.get("seed_lesson_url"), str):
            seed_id = _parse_lesson_url(body["seed_lesson_url"])
        if seed_id is None and isinstance(body.get("url"), str):
            seed_id = _parse_lesson_url(body["url"])
        if not isinstance(seed_id, int):
            return jsonify({"error": "seed_lesson_url or seed_lesson_id required"}), 400
        if not isinstance(body.get("timeframe"), str) or not body["timeframe"]:
            return jsonify({"error": "timeframe required"}), 400
        try:
            timeframe_end = parse_timeframe(body["timeframe"])
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        filt = LessonFilter(**_normalise_filter_payload(body.get("filter")))
        auto = bool(body.get("auto_signin", True))

        db = current_app.config["DB"]
        service = SubscriptionService(
            lessons_client=factory(),
            subscriptions_repo=SubscriptionsRepo(db),
            lessons_repo=LessonsRepo(db),
        )
        try:
            sub = service.add_from_seed(seed_id, filt, timeframe_end, auto)
        except Exception as exc:
            log.exception("add_from_seed failed for user=%s", g.user["id"])
            return jsonify({"error": str(exc)}), 502

        st.stamp_subscription_user(db, sub.id, g.user["id"])
        n_lessons = st.stamp_lessons_for_subscription(db, sub.id, g.user["id"])

        # Arm fire-at-T0 for each freshly-matched lesson with auto_signin.
        scheduled = 0
        scheduler = current_app.config.get("SCHEDULER")
        if scheduler is not None and auto:
            from datetime import datetime, timezone
            from asvz_server.scheduler_wiring import schedule_lesson
            now = datetime.now(timezone.utc)
            rows = db.conn.execute(
                "SELECT id, enrollment_from FROM lessons "
                "WHERE subscription_id = ? AND auto_signin = 1 "
                "AND is_enrolled = 0 AND cancelled = 0",
                (sub.id,),
            ).fetchall()
            for row in rows:
                if schedule_lesson(scheduler, int(row["id"]), row["enrollment_from"]):
                    scheduled += 1
            log.info("subscription %s: armed %d lessons", sub.id, scheduled)

        return jsonify({
            "id": sub.id,
            "matched_lesson_count": n_lessons,
            "scheduled_count": scheduled,
        }), 201

    @bp.delete("/subscriptions/<int:sub_id>")
    @require_auth
    def remove(sub_id: int):
        db = current_app.config["DB"]
        owned = st.get_user_subscription(db, sub_id, g.user["id"])
        if owned is None:
            return jsonify({"error": "not found"}), 404
        # FK ON DELETE CASCADE on lessons.subscription_id handles cleanup.
        db.conn.execute("DELETE FROM subscriptions WHERE id = ?", (sub_id,))
        return ("", 204)

    return bp
