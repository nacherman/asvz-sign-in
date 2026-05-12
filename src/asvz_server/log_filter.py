# ============================================================
# File:        src/asvz_server/log_filter.py
# Version:     0.1.0
# Description: Logging.Filter that redacts secrets in formatted records.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
import re

# Order matters: Bearer is redacted first so the substituted "Bearer ***"
# survives subsequent passes; the second pattern uses a negative lookahead
# to skip Authorization headers that already begin with Bearer, matching
# only non-Bearer schemes (Basic, Digest, etc.); X-Forwarded-For runs last.
_PATTERNS = [
    (re.compile(r"(?i)Bearer\s+\S+"), "Bearer ***"),
    (re.compile(r"(?i)Authorization:\s+(?!Bearer\b)\S+"), "Authorization: ***"),
    (re.compile(r"(?i)X-Forwarded-For:\s*[^,\r\n]+"), "X-Forwarded-For: ***"),
]


class HeaderRedactingFilter(logging.Filter):
    """Strip sensitive headers from any LogRecord's formatted message."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        for pat, repl in _PATTERNS:
            msg = pat.sub(repl, msg)
        record.msg = msg
        record.args = ()
        return True
