# ============================================================
# File:        src/asvz_server/routes/admin_rotate.py
# Version:     0.1.0
# Description: Admin rotate-{join-code,admin-password,key} endpoints.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from flask import Blueprint, current_app, g, jsonify

from asvz_server import secrets_store, storage as st
from asvz_server.auth import require_admin, require_auth
from asvz_server.encryption import re_encrypt_all


def build_blueprint(*, limiter=None) -> Blueprint:
    bp = Blueprint("admin_rotate", __name__, url_prefix="/api/admin")

    @bp.post("/rotate-join-code")
    @require_auth
    @require_admin
    def rotate_join_code():
        db = current_app.config["DB"]
        new = secrets_store.rotate_secret(db, "join_code")
        return jsonify({"rotated": True, "new_value": new})

    @bp.post("/rotate-admin-password")
    @require_auth
    @require_admin
    def rotate_admin_password():
        db = current_app.config["DB"]
        admin_uid = g.user["id"]
        new = secrets_store.rotate_secret(db, "admin_password")
        st.revoke_admin_bearers(db)
        _, fresh = st.issue_bearer_for(db, admin_uid, label="admin-rotate")
        return jsonify({"rotated": True, "new_value": new, "new_bearer": fresh})

    @bp.post("/rotate-key")
    @require_auth
    @require_admin
    def rotate_key():
        db = current_app.config["DB"]
        n = re_encrypt_all(db)
        return jsonify({"rotated": True, "rows_re_encrypted": n})

    if limiter is not None:
        for fn in (rotate_join_code, rotate_admin_password, rotate_key):
            limiter.limit("5/minute")(fn)

    return bp
