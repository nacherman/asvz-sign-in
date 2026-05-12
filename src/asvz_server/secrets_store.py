# ============================================================
# File:        src/asvz_server/secrets_store.py
# Version:     0.1.0
# Description: Salted-hash store for join_code and admin_password.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timezone

from asvz_core.storage.db import Database

# RFC 4648 base32 minus O and I -- 30 symbols, ~4.91 bits each.
# (Standard base32 has no 0 or 1, so they need no removal.)
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ234567"  # 30 chars
_SECRET_LEN = 26  # 26 * log2(30) ~= 127 bits


def generate_secret() -> str:
    """Return a fresh ~127-bit secret drawn from the reduced alphabet."""
    return "".join(secrets.choice(_ALPHABET) for _ in range(_SECRET_LEN))


def _hash(secret: str, salt: str) -> str:
    """SHA-256 of ``salt || secret`` as lowercase hex."""
    h = hashlib.sha256()
    h.update(salt.encode("utf-8"))
    h.update(secret.encode("utf-8"))
    return h.hexdigest()


def set_secret(db: Database, name: str, secret: str) -> None:
    """Store ``secret`` for ``name`` with a fresh per-row salt."""
    salt = secrets.token_hex(16)
    rotated_at = datetime.now(timezone.utc).isoformat()
    db.conn.execute(
        "INSERT INTO server_secrets (name, hash, salt, rotated_at) "
        "VALUES (?, ?, ?, ?) "
        "ON CONFLICT(name) DO UPDATE SET "
        "hash = excluded.hash, salt = excluded.salt, "
        "rotated_at = excluded.rotated_at",
        (name, _hash(secret, salt), salt, rotated_at),
    )


def verify_secret(db: Database, name: str, candidate: str) -> bool:
    """Constant-time check that ``candidate`` matches the stored secret."""
    row = db.conn.execute(
        "SELECT hash, salt FROM server_secrets WHERE name = ?", (name,)
    ).fetchone()
    if row is None:
        return False
    return secrets.compare_digest(_hash(candidate, row["salt"]), row["hash"])


def rotate_secret(db: Database, name: str) -> str:
    """Generate a new secret, persist it, and return the cleartext value."""
    fresh = generate_secret()
    set_secret(db, name, fresh)
    return fresh
