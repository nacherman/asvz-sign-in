# ============================================================
# File:        src/asvz_core/auth/token_store.py
# Version:     0.1.0
# Description: In-memory + keyring-backed cache of the auth session.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime

import keyring

from asvz_core.config import KEYRING_SERVICE

_TOKEN_KEY = "auth_session"


@dataclass
class AuthSession:
    """Bearer token + cookies captured after a successful SAML login."""

    bearer: str
    cookies: dict[str, str] = field(default_factory=dict)
    captured_at: str = ""

    def is_fresh(self, max_age_seconds: int = 60 * 60) -> bool:
        if not self.captured_at:
            return False
        try:
            t = datetime.fromisoformat(self.captured_at)
        except ValueError:
            return False
        return (datetime.utcnow() - t).total_seconds() < max_age_seconds


class TokenStore:
    """Persists AuthSession to OS keyring as a small JSON blob."""

    def save(self, session: AuthSession) -> None:
        keyring.set_password(KEYRING_SERVICE, _TOKEN_KEY, json.dumps(asdict(session)))

    def load(self) -> AuthSession | None:
        raw = keyring.get_password(KEYRING_SERVICE, _TOKEN_KEY)
        if not raw:
            return None
        try:
            data = json.loads(raw)
            return AuthSession(**data)
        except (json.JSONDecodeError, TypeError):
            return None

    def clear(self) -> None:
        try:
            keyring.delete_password(KEYRING_SERVICE, _TOKEN_KEY)
        except keyring.errors.PasswordDeleteError:
            pass
