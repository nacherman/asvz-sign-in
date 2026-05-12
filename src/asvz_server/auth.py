# ============================================================
# File:        src/asvz_server/auth.py
# Version:     0.2.0
# Description: Bearer-token verification middleware + admin guard.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from functools import wraps

from flask import current_app, g, jsonify, request

from asvz_server.storage import find_user_by_token


def _extract_token(req):
    h = req.headers.get("Authorization", "")
    if not h.lower().startswith("bearer "):
        return None
    return h.split(" ", 1)[1].strip() or None


def require_auth(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        token = _extract_token(request)
        if not token:
            return jsonify({"error": "missing token"}), 401
        db = current_app.config["DB"]
        result = find_user_by_token(db, token)
        if not result:
            return jsonify({"error": "invalid token"}), 401
        user, bearer_id = result
        g.user = user
        g.bearer_id = bearer_id
        return fn(*args, **kwargs)
    return wrapper


def require_admin(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not hasattr(g, "user") or not g.user:
            return jsonify({"error": "missing token"}), 401
        if not g.user.get("is_admin"):
            return jsonify({"error": "admin only"}), 403
        return fn(*args, **kwargs)
    return wrapper
