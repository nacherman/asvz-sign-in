# ============================================================
# File:        src/asvz_server/routes/me_state.py
# Version:     0.1.0
# Description: GET /api/me/state — incremental sync for the interface client.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import json

from flask import Blueprint, current_app, g, jsonify, request

from asvz_server.auth import require_auth


def _sub_to_dict(row) -> dict:
    return {
        "id": row["id"],
        "seed_lesson_id": row["seed_lesson_id"],
        "filter": row["filter_json"],
        "timeframe_end": row["timeframe_end"],
        "auto_signin": bool(row["auto_signin"]),
        "created_at": row["created_at"],
        "modified_at": row["modified_at"],
    }


def _lesson_to_dict(row) -> dict:
    raw = json.loads(row["raw_json"]) if row["raw_json"] else {}
    return {
        "id": row["id"],
        "title": raw.get("title", ""),
        "sport_id": row["sport_id"],
        "sport_name": row["sport_name"] or "",
        "facility_id": row["facility_id"],
        "facility_name": row["facility_name"] or "",
        "start_at": row["start_at"],
        "end_at": row["end_at"],
        "enrollment_from": row["enrollment_from"],
        "enrollment_until": row["enrollment_until"],
        "places_available": int(row["places_available"] or 0),
        "max_participants": int(row["max_participants"] or 0),
        "is_enrolled": bool(row["is_enrolled"]),
        "status": row["status"],
        "auto_signin": bool(row["auto_signin"]),
        "modified_at": row["modified_at"],
    }


def _attempt_to_dict(row) -> dict:
    return {
        "id": row["id"],
        "lesson_id": row["lesson_id"],
        "fired_at": row["fired_at"],
        "outcome": row["outcome"],
        "http_status": row["http_status"],
    }


def build_blueprint() -> Blueprint:
    """Build the /api/me/state blueprint. Bearer-only; no SAML."""
    bp = Blueprint("me_state", __name__, url_prefix="/api/me")

    @bp.get("/state")
    @require_auth
    def state():
        db = current_app.config["DB"]
        uid = g.user["id"]
        since = request.args.get("since")

        sub_sql = "SELECT * FROM subscriptions WHERE user_id = ?"
        les_sql = "SELECT * FROM lessons WHERE user_id = ?"
        att_sql = (
            "SELECT a.* FROM attempts a JOIN lessons l ON l.id = a.lesson_id "
            "WHERE l.user_id = ?"
        )
        sub_args: list = [uid]
        les_args: list = [uid]
        att_args: list = [uid]
        if since:
            sub_sql += " AND COALESCE(modified_at, created_at, '') >= ?"
            sub_args.append(since)
            les_sql += " AND COALESCE(modified_at, '') >= ?"
            les_args.append(since)
            att_sql += " AND a.fired_at >= ?"
            att_args.append(since)
        sub_sql += " ORDER BY created_at DESC"
        les_sql += " ORDER BY start_at"
        att_sql += " ORDER BY a.fired_at DESC"

        subs = db.conn.execute(sub_sql, sub_args).fetchall()
        lessons = db.conn.execute(les_sql, les_args).fetchall()
        attempts = db.conn.execute(att_sql, att_args).fetchall()

        return jsonify({
            "subscriptions": [_sub_to_dict(r) for r in subs],
            "lessons":       [_lesson_to_dict(r) for r in lessons],
            "attempts":      [_attempt_to_dict(r) for r in attempts],
        })

    return bp
