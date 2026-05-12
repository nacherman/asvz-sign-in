# ============================================================
# File:        src/asvz_server/__main__.py
# Version:     0.1.0
# Description: `python -m asvz_server` entry point.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import sys

from asvz_server.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
