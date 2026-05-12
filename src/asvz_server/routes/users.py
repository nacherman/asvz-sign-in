# ============================================================
# File:        src/asvz_server/routes/users.py
# Version:     0.2.0
# Description: GET /api/users (admin) + DELETE /api/users/<id>; POST removed.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from flask import Blueprint, current_app, jsonify

from asvz_server.auth import require_admin, require_auth
from asvz_server.storage import list_users, revoke_user

bp = Blueprint("users", __name__, url_prefix="/api/users")


@bp.get("")
@require_auth
@require_admin
def list_all():
    return jsonify(list_users(current_app.config["DB"]))


@bp.delete("/<int:user_id>")
@require_auth
@require_admin
def kick(user_id: int):
    db = current_app.config["DB"]
    revoke_user(db, user_id)
    db.conn.execute(
        "UPDATE server_users SET encrypted_credentials = NULL WHERE id = ?",
        (user_id,),
    )
    return ("", 204)
