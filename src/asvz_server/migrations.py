# ============================================================
# File:        src/asvz_server/migrations.py
# Version:     0.2.0
# Description: Schema upgrades (asvz_username cols, server_secrets, user_id).
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
import sqlite3

log = logging.getLogger(__name__)

_V2_SECRETS_TABLE = """
CREATE TABLE IF NOT EXISTS server_secrets (
    name        TEXT PRIMARY KEY,
    hash        TEXT NOT NULL,
    salt        TEXT NOT NULL,
    rotated_at  TEXT NOT NULL
)
"""

_V2_USERS_INDEX = """
CREATE UNIQUE INDEX IF NOT EXISTS ix_users_asvz_norm
  ON server_users(asvz_username_norm)
  WHERE asvz_username_norm IS NOT NULL
"""

_V2_USER_COLUMN_ADDS = (
    ("server_users", "asvz_username",      "TEXT"),
    ("server_users", "asvz_username_norm", "TEXT"),
)

# Slice 3: per-user scoping for the all-in-one tables that the server reuses.
# SQLite's ALTER TABLE does not enforce REFERENCES on existing rows but new
# rows inherit the FK; ON DELETE CASCADE flows from server_users.
_V3_PER_USER_COLUMN_ADDS = (
    ("subscriptions", "user_id",
     "INTEGER REFERENCES server_users(id) ON DELETE CASCADE"),
    ("subscriptions", "modified_at", "TEXT"),
    ("lessons",       "user_id",
     "INTEGER REFERENCES server_users(id) ON DELETE CASCADE"),
    ("lessons",       "modified_at", "TEXT"),
)

_V3_INDEXES = (
    "CREATE INDEX IF NOT EXISTS ix_subs_user    ON subscriptions(user_id)",
    "CREATE INDEX IF NOT EXISTS ix_lessons_user ON lessons(user_id)",
)


def _safe_add_column(db, table: str, column: str, decl: str) -> None:
    try:
        db.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
    except sqlite3.OperationalError as exc:
        if "duplicate column name" in str(exc).lower():
            return
        raise


def ensure_v2_schema(db) -> None:
    """Idempotent migration to slice-2 + slice-3 schema. Safe on every startup."""
    for table, col, decl in _V2_USER_COLUMN_ADDS:
        _safe_add_column(db, table, col, decl)
    db.conn.execute(_V2_SECRETS_TABLE)
    db.conn.execute(_V2_USERS_INDEX)

    for table, col, decl in _V3_PER_USER_COLUMN_ADDS:
        _safe_add_column(db, table, col, decl)
    for stmt in _V3_INDEXES:
        db.conn.execute(stmt)

    has_secrets = db.conn.execute(
        "SELECT COUNT(*) FROM server_secrets"
    ).fetchone()[0]
    if has_secrets:
        db.conn.execute(
            "DELETE FROM server_users "
            "WHERE name = 'admin' AND asvz_username_norm IS NULL"
        )
