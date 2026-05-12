# ============================================================
# File:        src/asvz_server/rate_limit.py
# Version:     0.1.0
# Description: Flask-Limiter setup with a single shared instance.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from flask import Flask
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address


def attach_limiter(app: Flask, *, default_per_min: int = 20) -> Limiter:
    """Attach a Limiter; per-route limits applied via @limiter.limit.

    The default limit applies to any route without an explicit
    @limiter.limit decorator. /api/health must be exempted with
    @limiter.exempt explicitly (see routes/__init__.py wiring).
    """
    limiter = Limiter(
        key_func=get_remote_address,
        app=app,
        default_limits=[f"{default_per_min}/minute"],
        storage_uri="memory://",
        strategy="fixed-window",
    )
    return limiter
