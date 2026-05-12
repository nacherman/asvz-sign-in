# ============================================================
# File:        tests/asvz_server/test_rate_limit.py
# Version:     0.1.0
# Description: Flask-Limiter wrapper exercises per-route limits.
# Author:      Nils Achermann
# ============================================================

from flask import Flask, jsonify

from asvz_server.rate_limit import attach_limiter


def test_rate_limit_blocks_after_threshold():
    app = Flask(__name__)
    limiter = attach_limiter(app, default_per_min=20)

    @app.post("/api/join")
    @limiter.limit("3/minute")
    def join():
        return jsonify({"ok": True})

    c = app.test_client()
    for _ in range(3):
        assert c.post("/api/join").status_code == 200
    assert c.post("/api/join").status_code == 429
