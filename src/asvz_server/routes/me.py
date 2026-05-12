# ============================================================
# File:        src/asvz_server/routes/me.py
# Version:     0.1.0
# Description: /api/me/* — current-user routes.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from flask import Blueprint, current_app, g, jsonify, request

from asvz_server import storage as st
from asvz_server.auth import require_auth
from asvz_server.encryption import encrypt
from asvz_server.saml_gate import GateOutcome, SamlGate


def build_blueprint(*, gate: SamlGate | None = None) -> Blueprint:
    bp = Blueprint("me", __name__, url_prefix="/api/me")
    saml_gate = gate or SamlGate()

    @bp.get("")
    @require_auth
    def me():
        u = g.user
        return jsonify({
            "user_id": u["id"],
            "asvz_username": u.get("asvz_username"),
            "is_admin": bool(u.get("is_admin")),
            "idp": u.get("idp"),
            "has_credentials": bool(u.get("encrypted_credentials")),
        })

    @bp.put("/credentials")
    @require_auth
    def put_credentials():
        body = request.get_json(silent=True) or {}
        if not isinstance(body.get("asvz_password"), str) or not body["asvz_password"]:
            return jsonify({"error": "asvz_password required"}), 400
        idp = body.get("idp") or g.user.get("idp") or "ETH"
        username = g.user.get("asvz_username") or g.user.get("name")
        result = saml_gate.attempt(idp, username, body["asvz_password"])
        if result.outcome is GateOutcome.CREDENTIALS_REJECTED:
            return jsonify({"error": "ASVZ credentials rejected"}), 401
        if result.outcome is GateOutcome.INFRA_FAILURE:
            return jsonify({"error": "SAML transport failure"}), 502
        db = current_app.config["DB"]
        db.conn.execute(
            "UPDATE server_users SET encrypted_credentials = ?, idp = ? WHERE id = ?",
            (encrypt(body["asvz_password"]), idp, g.user["id"]),
        )
        return jsonify({"ok": True}), 200

    @bp.delete("/bearer")
    @require_auth
    def self_logout():
        db = current_app.config["DB"]
        st.revoke_bearer(db, bearer_id=g.bearer_id)
        return ("", 204)

    return bp
