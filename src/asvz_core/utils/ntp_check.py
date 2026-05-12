# ============================================================
# File:        src/asvz_core/utils/ntp_check.py
# Version:     0.1.0
# Description: Returns local-vs-server clock skew for warnings.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
import time

import ntplib

log = logging.getLogger(__name__)

_DEFAULT_SERVER = "pool.ntp.org"


def clock_skew_seconds(server: str = _DEFAULT_SERVER, timeout: float = 2.0) -> float:
    """Return ``local_time - server_time``. Positive = local is ahead."""
    client = ntplib.NTPClient()
    response = client.request(server, version=3, timeout=timeout)
    return time.time() - response.tx_time
