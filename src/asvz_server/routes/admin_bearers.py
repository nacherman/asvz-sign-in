# ============================================================
# File:        src/asvz_server/routes/admin_bearers.py
# Version:     0.1.0
# Description: GET/DELETE on bearers (admin-only).
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from flask import Blueprint, current_app, jsonify

from asvz_server import storage as st
from asvz_server.auth import require_admin, require_auth


def build_blueprint() -> Blueprint:
    bp = Blueprint("admin_bearers", __name__, url_prefix="/api/admin/bearers")

    @bp.get("/<int:user_id>")
    @require_auth
    @require_admin
    def list_for_user(user_id: int):
        return jsonify(st.list_bearers_for_user(current_app.config["DB"], user_id))

    @bp.delete("/<int:bearer_id>")
    @require_auth
    @require_admin
    def revoke_one(bearer_id: int):
        st.revoke_bearer(current_app.config["DB"], bearer_id=bearer_id)
        return ("", 204)

    return bp
