# ============================================================
# File:        src/asvz_core/storage/repos/__init__.py
# Version:     0.1.0
# Description: Repository classes (CRUD over the SQLite tables).
# Author:      Nils Achermann
# ============================================================

from asvz_core.storage.repos.attempts_repo import AttemptsRepo
from asvz_core.storage.repos.lessons_repo import LessonsRepo
from asvz_core.storage.repos.subscriptions_repo import SubscriptionsRepo

__all__ = ["AttemptsRepo", "LessonsRepo", "SubscriptionsRepo"]
