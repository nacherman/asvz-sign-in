# ============================================================
# File:        src/asvz_server/app.py
# Version:     0.3.0
# Description: App factory; ProxyFix, log filter, rate limit, blueprints.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging

from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix

from asvz_core.storage.db import Database
from asvz_server.config import ServerConfig
from asvz_server.log_filter import HeaderRedactingFilter
from asvz_server.migrations import ensure_v2_schema
from asvz_server.rate_limit import attach_limiter
from asvz_server.routes import build_all_blueprints
from asvz_server.scheduler_wiring import build_scheduler, schedule_pending_lessons
from asvz_server.storage import ensure_server_schema

log = logging.getLogger(__name__)


def create_app(db: Database | None = None) -> Flask:
    """Build the Flask app. ProxyFix-wrapped, schema-migrated, blueprint-mounted.

    Also builds the server-side fire-at-T0 SignupScheduler, rebuilds its
    queue from the lessons table (so a systemd restart loses no work),
    and exposes it via ``app.config["SCHEDULER"]`` for blueprints.
    """
    db = db or Database()
    ensure_server_schema(db)
    ensure_v2_schema(db)

    cfg = ServerConfig.from_env()

    app = Flask("asvz_server")
    app.config["DB"] = db
    app.config["SERVER_CFG"] = cfg

    app.wsgi_app = ProxyFix(
        app.wsgi_app,
        x_for=cfg.trusted_proxy_hops,
        x_proto=cfg.trusted_proxy_hops,
        x_host=cfg.trusted_proxy_hops,
        x_prefix=cfg.trusted_proxy_hops,
    )

    redactor = HeaderRedactingFilter()
    for name in ("werkzeug", "asvz_server"):
        logging.getLogger(name).addFilter(redactor)

    limiter = attach_limiter(app, default_per_min=cfg.rate_limit_per_min)
    app.config["LIMITER"] = limiter

    scheduler = build_scheduler(db)
    scheduler.start()
    app.config["SCHEDULER"] = scheduler
    armed = schedule_pending_lessons(db, scheduler)
    log.info("scheduler started; %d lessons armed from DB on startup", armed)

    for bp in build_all_blueprints(cfg=cfg, limiter=limiter):
        app.register_blueprint(bp)

    return app
