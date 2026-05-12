# ============================================================
# File:        src/asvz_server/__init__.py
# Version:     0.1.0
# Description: Server-mode HTTP daemon that hosts the signup engine.
# Author:      Nils Achermann
# ============================================================

from asvz_server.app import create_app

__all__ = ["create_app"]
