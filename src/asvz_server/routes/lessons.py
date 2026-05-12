# ============================================================
# File:        src/asvz_server/routes/lessons.py
# Version:     0.3.0
# Description: /api/me/lessons — list + signup + cancel + auto-signin, user-scoped.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from flask import Blueprint, current_app, g, jsonify, request

from asvz_core.api.client import ApiClient
from asvz_core.api.enrollment import EnrollmentClient, EnrollmentResult
from asvz_core.auth.idp_resolver import IdP
from asvz_core.auth.saml_login import perform_login
from asvz_core.services.signup_service import SignupService
from asvz_core.storage.repos.attempts_repo import AttemptsRepo
from asvz_server import storage as st
from asvz_server.auth import require_auth
from asvz_server.encryption import decrypt
from asvz_server.scheduler_wiring import schedule_lesson

log = logging.getLogger(__name__)


def _row_to_lesson_dict(row, user_id: int) -> dict:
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
        "user_id": user_id,
        "modified_at": row["modified_at"],
    }


_IDP_MAP = {"ETH": IdP.ETH, "EDU_ID": IdP.EDU_ID, "ASVZ": IdP.ASVZ,
            "eth": IdP.ETH, "edu_id": IdP.EDU_ID, "asvz": IdP.ASVZ}


def _build_signup_service(db, user_row, login_fn, enrollment_factory) -> SignupService:
    """Per-request: SAML-login the user, build EnrollmentClient + SignupService."""
    if not user_row.get("encrypted_credentials"):
        raise RuntimeError("user has no stored credentials")
    password = decrypt(user_row["encrypted_credentials"])
    username = user_row.get("asvz_username") or user_row.get("name")
    raw_idp = user_row.get("idp") or "ETH"
    idp = _IDP_MAP.get(raw_idp, IdP.ETH)
    session = login_fn(idp, username, password)
    api = ApiClient(session=session)
    enrollment = enrollment_factory(api)
    return SignupService(
        enrollment_client=enrollment,
        attempts_repo=AttemptsRepo(db),
    )


def _result_to_payload(lesson_id: int, result: EnrollmentResult) -> dict:
    return {
        "lesson_id": lesson_id,
        "outcome": result.status.value,
        "http_status": result.http_status,
        "place_number": result.place_number,
    }


def build_blueprint(*, login_fn=None, enrollment_factory=None) -> Blueprint:
    """Build the /api/me/lessons blueprint with injectable login / enrollment."""
    bp = Blueprint("me_lessons", __name__, url_prefix="/api/me")
    do_login = login_fn or perform_login
    make_enrollment = enrollment_factory or (lambda api: EnrollmentClient(api))

    @bp.get("/lessons")
    @require_auth
    def list_mine():
        db = current_app.config["DB"]
        since = request.args.get("since")
        sql = "SELECT * FROM lessons WHERE user_id = ?"
        params: list = [g.user["id"]]
        if since:
            sql += " AND COALESCE(modified_at, '') >= ?"
            params.append(since)
        sql += " ORDER BY start_at"
        rows = db.conn.execute(sql, params).fetchall()
        return jsonify([_row_to_lesson_dict(r, g.user["id"]) for r in rows])

    @bp.post("/lessons/<int:lesson_id>/signup")
    @require_auth
    def signup(lesson_id: int):
        db = current_app.config["DB"]
        if st.get_user_lesson(db, lesson_id, g.user["id"]) is None:
            return jsonify({"error": "lesson not found"}), 404
        try:
            svc = _build_signup_service(db, g.user, do_login, make_enrollment)
        except Exception as exc:
            log.exception("could not build signup service")
            return jsonify({"error": "auth_unavailable", "detail": str(exc)}), 502
        result = svc.sign_up_now(lesson_id)
        return jsonify(_result_to_payload(lesson_id, result)), 200

    @bp.post("/lessons/<int:lesson_id>/cancel")
    @require_auth
    def cancel(lesson_id: int):
        db = current_app.config["DB"]
        if st.get_user_lesson(db, lesson_id, g.user["id"]) is None:
            return jsonify({"error": "lesson not found"}), 404
        try:
            svc = _build_signup_service(db, g.user, do_login, make_enrollment)
        except Exception as exc:
            log.exception("could not build signup service")
            return jsonify({"error": "auth_unavailable", "detail": str(exc)}), 502
        result = svc.cancel(lesson_id)
        # On a successful cancel, clear local is_enrolled so the desktop
        # reflects the new state on its next refresh.
        if result.status.value in ("success",):
            db.conn.execute(
                "UPDATE lessons SET is_enrolled = 0, status = 'cancelled' "
                "WHERE id = ? AND user_id = ?",
                (lesson_id, g.user["id"]),
            )
        return jsonify(_result_to_payload(lesson_id, result)), 200

    @bp.get("/attempts")
    @require_auth
    def list_attempts():
        """Return the user's recent signup attempts.

        Joined via ``attempts.lesson_id = lessons.id`` so we get
        per-user scoping without adding a column to ``attempts``.
        Newest first; default 20, capped 200.
        """
        db = current_app.config["DB"]
        try:
            limit = min(int(request.args.get("limit", 20)), 200)
        except (TypeError, ValueError):
            limit = 20
        rows = db.conn.execute(
            "SELECT a.id, a.lesson_id, a.fired_at, a.outcome, "
            "a.http_status, a.response_excerpt, a.duration_ms "
            "FROM attempts a JOIN lessons l ON l.id = a.lesson_id "
            "WHERE l.user_id = ? ORDER BY a.fired_at DESC LIMIT ?",
            (g.user["id"], limit),
        ).fetchall()
        return jsonify([
            {
                "id": r["id"],
                "lesson_id": r["lesson_id"],
                "fired_at": r["fired_at"],
                "outcome": r["outcome"],
                "http_status": r["http_status"],
                "response_excerpt": r["response_excerpt"] or "",
                "duration_ms": int(r["duration_ms"] or 0),
            }
            for r in rows
        ])

    @bp.delete("/lessons/<int:lesson_id>")
    @require_auth
    def delete_lesson(lesson_id: int):
        """Remove a lesson row from the server (user-scoped).

        Local-only: this does NOT cancel an existing ASVZ enrollment
        (use ``POST .../cancel`` for that). It's a list-cleanup
        operation — drop the row, drop any pending scheduler entries
        (best-effort), repaint the desktop's calendar.
        """
        db = current_app.config["DB"]
        if st.get_user_lesson(db, lesson_id, g.user["id"]) is None:
            return jsonify({"error": "lesson not found"}), 404
        db.conn.execute(
            "DELETE FROM lessons WHERE id = ? AND user_id = ?",
            (lesson_id, g.user["id"]),
        )
        return ("", 204)

    @bp.put("/lessons/<int:lesson_id>/auto_signin")
    @require_auth
    def set_auto_signin(lesson_id: int):
        """Toggle the auto_signin flag on a user-scoped lesson.

        Body: ``{"enabled": true|false}``. When ``enabled=true`` and the
        lesson still has an open enrollment window, the server-side
        SignupScheduler is armed; the heap entry is a no-op if the
        lesson was already armed. When ``enabled=false``, the runner
        won't fire (the scheduler thread re-checks the flag at run
        time isn't strictly needed because the runner reads no DB
        state; instead we mark cancelled-style on the lesson row and
        rely on the next startup's filter to skip it). For an already-
        armed fire-in-progress, a best-effort attempt is to set the
        runner to skip on next iteration — the current contract is
        that the user toggles before fire and the row's flag is
        respected on the next ``schedule_pending_lessons`` pass.
        """
        body = request.get_json(silent=True) or {}
        if not isinstance(body.get("enabled"), bool):
            return jsonify({"error": "enabled (bool) required"}), 400
        enabled = bool(body["enabled"])

        db = current_app.config["DB"]
        row = st.get_user_lesson(db, lesson_id, g.user["id"])
        if row is None:
            return jsonify({"error": "lesson not found"}), 404
        db.conn.execute(
            "UPDATE lessons SET auto_signin = ? WHERE id = ? AND user_id = ?",
            (int(enabled), lesson_id, g.user["id"]),
        )

        scheduler = current_app.config.get("SCHEDULER")
        armed = False
        if enabled and scheduler is not None:
            armed = schedule_lesson(scheduler, lesson_id, row["enrollment_from"])
        return jsonify({
            "lesson_id": lesson_id,
            "auto_signin": enabled,
            "armed": armed,
        }), 200

    return bp
