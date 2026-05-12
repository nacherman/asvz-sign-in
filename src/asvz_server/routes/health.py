# ============================================================
# File:        src/asvz_server/routes/health.py
# Version:     0.1.0
# Description: /api/health — unauthenticated heartbeat.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from flask import Blueprint, jsonify

from asvz_core.version import __version__

bp = Blueprint("health", __name__, url_prefix="/api")


@bp.get("/health")
def health():
    return jsonify({"ok": True, "version": __version__})
