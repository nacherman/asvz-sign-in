# ============================================================
# File:        src/asvz_server/config.py
# Version:     0.1.0
# Description: Env-driven server config; defaults match Windows tests.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import os
from dataclasses import dataclass


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return int(raw)


@dataclass(frozen=True)
class ServerConfig:
    bind: str
    port: int
    rate_limit_per_min: int
    max_bearers_per_user: int
    trusted_proxy_hops: int

    @classmethod
    def from_env(cls) -> "ServerConfig":
        return cls(
            bind=os.environ.get("ASVZ_SERVER_BIND", "127.0.0.1"),
            port=_int_env("ASVZ_SERVER_PORT", 5180),
            rate_limit_per_min=_int_env("ASVZ_SERVER_RATE_LIMIT_PER_MIN", 20),
            max_bearers_per_user=_int_env("ASVZ_SERVER_MAX_BEARERS_PER_USER", 5),
            trusted_proxy_hops=_int_env("ASVZ_SERVER_TRUSTED_PROXY_HOPS", 1),
        )
