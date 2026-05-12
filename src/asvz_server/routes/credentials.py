# ============================================================
# File:        src/asvz_server/routes/credentials.py
# Version:     0.1.0
# Description: /api/users/<id>/credentials - encrypted credential CRUD.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from cryptography.fernet import InvalidToken
from flask import Blueprint, current_app, jsonify, request

from asvz_server.auth import require_admin, require_auth
from asvz_server.encryption import decrypt, encrypt

bp = Blueprint("credentials", __name__, url_prefix="/api/users")


def _user_row(db, user_id: int):
    row = db.conn.execute(
        "SELECT id, name FROM server_users WHERE id = ?", (user_id,)
    ).fetchone()
    return dict(row) if row else None


@bp.put("/<int:user_id>/credentials")
@require_auth
@require_admin
def put_credentials(user_id: int):
    """Store Fernet-encrypted credentials for ``user_id``."""
    db = current_app.config["DB"]
    if not _user_row(db, user_id):
        return jsonify({"error": "user not found"}), 404
    body = request.get_json() or {}
    secret = body.get("password") or body.get("secret")
    if not isinstance(secret, str) or not secret:
        return jsonify({"error": "password required"}), 400
    blob = encrypt(secret)
    # Round-trip inside the handler to detect master-key mismatch early.
    try:
        round_trip = decrypt(blob)
    except InvalidToken:
        return jsonify({"error": "encryption self-check failed"}), 500
    if round_trip != secret:
        return jsonify({"error": "encryption self-check failed"}), 500
    db.conn.execute(
        "UPDATE server_users SET encrypted_credentials = ?, idp = ? WHERE id = ?",
        (blob, body.get("idp"), user_id),
    )
    return jsonify({"ok": True, "user_id": user_id, "ciphertext_len": len(blob)}), 200


@bp.get("/<int:user_id>/credentials")
@require_auth
@require_admin
def get_credentials(user_id: int):
    """Decrypt + return stored credentials (admin only)."""
    db = current_app.config["DB"]
    row = db.conn.execute(
        "SELECT encrypted_credentials, idp FROM server_users WHERE id = ?",
        (user_id,),
    ).fetchone()
    if not row:
        return jsonify({"error": "user not found"}), 404
    blob = row["encrypted_credentials"]
    if not blob:
        return jsonify({"user_id": user_id, "password": None, "idp": row["idp"]})
    try:
        plain = decrypt(blob)
    except InvalidToken:
        return jsonify({"error": "ciphertext invalid or tampered"}), 400
    return jsonify({"user_id": user_id, "password": plain, "idp": row["idp"]})
