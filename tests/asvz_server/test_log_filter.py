# ============================================================
# File:        tests/asvz_server/test_log_filter.py
# Version:     0.1.0
# Description: HeaderRedactingFilter strips Authorization + XFF.
# Author:      Nils Achermann
# ============================================================

import logging

from asvz_server.log_filter import HeaderRedactingFilter


def test_filter_redacts_authorization_header():
    f = HeaderRedactingFilter()
    rec = logging.LogRecord(
        "x", logging.INFO, "f.py", 1,
        "GET /api/me — Authorization: Bearer abc.def", None, None,
    )
    assert f.filter(rec) is True
    assert "Bearer abc.def" not in rec.getMessage()
    assert "Bearer ***" in rec.getMessage()


def test_filter_redacts_x_forwarded_for():
    f = HeaderRedactingFilter()
    rec = logging.LogRecord(
        "x", logging.INFO, "f.py", 1,
        "X-Forwarded-For: 1.2.3.4, 5.6.7.8", None, None,
    )
    f.filter(rec)
    assert "1.2.3.4" not in rec.getMessage()
