# ============================================================
# File:        tests/asvz_server/test_server_config.py
# Version:     0.1.0
# Description: ServerConfig env-loading unit tests.
# Author:      Nils Achermann
# ============================================================

from asvz_server.config import ServerConfig


def test_server_config_defaults(monkeypatch):
    for var in ("ASVZ_SERVER_BIND", "ASVZ_SERVER_PORT",
                "ASVZ_SERVER_RATE_LIMIT_PER_MIN",
                "ASVZ_SERVER_MAX_BEARERS_PER_USER",
                "ASVZ_SERVER_TRUSTED_PROXY_HOPS"):
        monkeypatch.delenv(var, raising=False)
    cfg = ServerConfig.from_env()
    assert cfg.bind == "127.0.0.1"
    assert cfg.port == 5180
    assert cfg.rate_limit_per_min == 20
    assert cfg.max_bearers_per_user == 5
    assert cfg.trusted_proxy_hops == 1


def test_server_config_overrides(monkeypatch):
    monkeypatch.setenv("ASVZ_SERVER_BIND", "0.0.0.0")
    monkeypatch.setenv("ASVZ_SERVER_PORT", "9000")
    monkeypatch.setenv("ASVZ_SERVER_RATE_LIMIT_PER_MIN", "50")
    cfg = ServerConfig.from_env()
    assert cfg.bind == "0.0.0.0"
    assert cfg.port == 9000
    assert cfg.rate_limit_per_min == 50
