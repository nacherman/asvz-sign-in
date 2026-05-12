# ============================================================
# File:        src/asvz_core/api/sports.py
# Version:     0.1.0
# Description: Sport types catalog (backfilled from lesson responses).
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations


class SportsCatalog:
    """In-memory cache of {sport_id: sport_name} learned at runtime."""

    def __init__(self) -> None:
        self._by_id: dict[int, str] = {}
        self._by_name: dict[str, int] = {}

    def remember(self, sport_id: int, sport_name: str) -> None:
        self._by_id[sport_id] = sport_name
        self._by_name[sport_name.lower()] = sport_id

    def name_for(self, sport_id: int) -> str | None:
        return self._by_id.get(sport_id)

    def id_for(self, sport_name: str) -> int | None:
        return self._by_name.get(sport_name.lower())

    def all(self) -> dict[int, str]:
        return dict(self._by_id)
