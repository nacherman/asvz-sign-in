# ============================================================
# File:        src/asvz_server/routes/admin_login.py
# Version:     0.1.0
# Description: POST /api/admin/login — exchange admin_password for bearer.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from asvz_server import secrets_store, storage as st


def build_blueprint(*, limiter=None) -> Blueprint:
    bp = Blueprint("admin_login", __name__, url_prefix="/api/admin")

    @bp.post("/login")
    def login():
        body = request.get_json(silent=True) or {}
        pw = body.get("admin_password")
        if not isinstance(pw, str) or not pw:
            return jsonify({"error": "admin_password required"}), 400
        db = current_app.config["DB"]
        if not secrets_store.verify_secret(db, "admin_password", pw):
            return jsonify({"error": "invalid admin password"}), 401
        admin_uid = st.create_admin_user(db)
        _, bearer = st.issue_bearer_for(db, admin_uid, label="admin-gui")
        return jsonify({"bearer": bearer, "user_id": admin_uid,
                        "is_admin": True}), 200

    if limiter is not None:
        limiter.limit("5/minute")(login)
        limiter.limit("30/hour")(login)

    return bp
