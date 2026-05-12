# ============================================================
# File:        src/asvz_server/routes/__init__.py
# Version:     0.3.0
# Description: Build blueprints with limiter + cfg threaded in.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from flask import Blueprint

from asvz_server.config import ServerConfig
from asvz_server.routes.admin_bearers import build_blueprint as admin_bearers_bp
from asvz_server.routes.admin_login import build_blueprint as admin_login_bp
from asvz_server.routes.admin_rotate import build_blueprint as admin_rotate_bp
from asvz_server.routes.credentials import bp as credentials_bp
from asvz_server.routes.health import bp as health_bp
from asvz_server.routes.join import build_blueprint as join_bp
from asvz_server.routes.lessons import build_blueprint as lessons_bp
from asvz_server.routes.me import build_blueprint as me_bp
from asvz_server.routes.me_state import build_blueprint as me_state_bp
from asvz_server.routes.subscriptions import build_blueprint as subscriptions_bp
from asvz_server.routes.users import bp as users_bp


def build_all_blueprints(*, cfg: ServerConfig, limiter) -> list[Blueprint]:
    """Return blueprints with cfg + limiter threaded into each factory."""
    limiter.exempt(health_bp)
    return [
        health_bp,
        join_bp(max_bearers=cfg.max_bearers_per_user, limiter=limiter),
        admin_login_bp(limiter=limiter),
        me_bp(),
        admin_rotate_bp(limiter=limiter),
        admin_bearers_bp(),
        credentials_bp,
        users_bp,
        subscriptions_bp(),
        lessons_bp(),
        me_state_bp(),
    ]
