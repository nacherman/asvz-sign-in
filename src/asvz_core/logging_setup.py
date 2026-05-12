# ============================================================
# File:        src/asvz_core/logging_setup.py
# Version:     0.1.0
# Description: Configures rotating-file + console logging for the engine.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from asvz_core.config import log_dir

_FMT = "%(asctime)s %(levelname)-7s %(name)s :: %(message)s"


def configure(level: int = logging.INFO) -> None:
    """Wire up logging once. Safe to call multiple times."""
    root = logging.getLogger()
    if getattr(root, "_asvz_configured", False):
        return
    root.setLevel(level)

    fh = RotatingFileHandler(
        log_dir() / "app.log", maxBytes=10 * 1024 * 1024, backupCount=5,
        encoding="utf-8",
    )
    fh.setFormatter(logging.Formatter(_FMT))
    root.addHandler(fh)

    ch = logging.StreamHandler()
    ch.setFormatter(logging.Formatter(_FMT))
    root.addHandler(ch)

    root._asvz_configured = True  # type: ignore[attr-defined]
