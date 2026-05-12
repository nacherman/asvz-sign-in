# ============================================================
# File:        src/asvz_server/routes/join.py
# Version:     0.1.0
# Description: POST /api/join — shared-secret + SAML-validated user join.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging

from flask import Blueprint, current_app, jsonify, request

from asvz_server import secrets_store, storage as st
from asvz_server.encryption import encrypt
from asvz_server.saml_gate import GateOutcome, SamlGate

log = logging.getLogger(__name__)


def build_blueprint(
    *,
    gate: SamlGate | None = None,
    max_bearers: int = 5,
    limiter=None,
) -> Blueprint:
    """If `limiter` is supplied, decorate /join with `5/minute;30/hour`."""
    bp = Blueprint("join", __name__, url_prefix="/api")
    saml_gate = gate or SamlGate()

    @bp.post("/join")
    def join():
        body = request.get_json(silent=True) or {}
        for k in ("join_code", "idp", "asvz_username", "asvz_password"):
            if not isinstance(body.get(k), str) or not body[k]:
                return jsonify({"error": f"{k} required"}), 400
        db = current_app.config["DB"]

        if not secrets_store.verify_secret(db, "join_code", body["join_code"]):
            return jsonify({"error": "invalid join code"}), 401

        result = saml_gate.attempt(body["idp"], body["asvz_username"],
                                   body["asvz_password"])
        if result.outcome is GateOutcome.CREDENTIALS_REJECTED:
            return jsonify({"error": "ASVZ credentials rejected"}), 401
        if result.outcome is GateOutcome.INFRA_FAILURE:
            return jsonify({"error": "SAML transport failure"}), 502

        ciphertext = encrypt(body["asvz_password"])
        db.conn.execute("BEGIN IMMEDIATE")
        try:
            uid = st.upsert_user(
                db,
                asvz_username=body["asvz_username"],
                idp=body["idp"],
                encrypted_credentials=ciphertext,
                is_admin=False,
            )
            _, bearer = st.issue_bearer_for(db, uid, label="join")
            st.enforce_bearer_cap(db, uid, cap=max_bearers)
            db.conn.execute("COMMIT")
        except Exception:
            db.conn.execute("ROLLBACK")
            raise

        return jsonify({"bearer": bearer, "user_id": uid, "is_admin": False}), 201

    # Apply rate-limit decorators if a limiter is provided. The limiter
    # decorates the view function; do this BEFORE register_blueprint runs
    # (it does, because we apply here and then return the blueprint).
    if limiter is not None:
        limiter.limit("5/minute")(join)
        limiter.limit("30/hour")(join)

    return bp
