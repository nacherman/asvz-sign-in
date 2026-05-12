# ============================================================
# File:        src/asvz_server/storage.py
# Version:     0.3.0
# Description: server_users / server_keys helpers; bearer cap & per-user scoping.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import hashlib
import secrets
import unicodedata
from datetime import datetime, timezone

from asvz_core.storage.db import Database

# Legacy v1 schema for first-time DB bootstrap; slice-2/3 columns added by migrations.
_SCHEMA = [
    "CREATE TABLE IF NOT EXISTS server_users ("
    " id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL,"
    " is_admin INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL,"
    " encrypted_credentials BLOB, idp TEXT)",
    "CREATE TABLE IF NOT EXISTS server_keys ("
    " id INTEGER PRIMARY KEY AUTOINCREMENT,"
    " user_id INTEGER REFERENCES server_users(id) ON DELETE CASCADE,"
    " token_hash TEXT NOT NULL UNIQUE, label TEXT NOT NULL,"
    " created_at TEXT NOT NULL, revoked INTEGER NOT NULL DEFAULT 0)",
]


def ensure_server_schema(db: Database) -> None:
    for stmt in _SCHEMA:
        db.conn.execute(stmt)


# ---- token utilities ----
def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_token() -> str:
    return secrets.token_urlsafe(32)


def issue_key_for(db: Database, user_id: int, label: str = "default") -> str:
    """Legacy alias kept for tests that still import the old name."""
    _, token = issue_bearer_for(db, user_id, label=label)
    return token


# Legacy shim retained for tests that import the old `create_user` entry point.
def create_user(db: Database, name: str, is_admin: bool = False) -> int:
    cur = db.conn.cursor()
    cur.execute(
        "INSERT INTO server_users (name, is_admin, created_at) VALUES (?, ?, ?)",
        (name, int(is_admin), datetime.now(timezone.utc).isoformat()),
    )
    return int(cur.lastrowid)


# ---- username normalization ----
def normalize_username(raw: str) -> str:
    s = unicodedata.normalize("NFKC", raw or "").casefold().strip()
    return " ".join(s.split())


# ---- user CRUD ----
def upsert_user(
    db: Database,
    *,
    asvz_username: str,
    idp: str,
    encrypted_credentials: bytes,
    is_admin: bool = False,
) -> int:
    """Insert or update a user keyed by normalized asvz_username."""
    norm = normalize_username(asvz_username)
    now = datetime.now(timezone.utc).isoformat()
    cur = db.conn.execute(
        "INSERT INTO server_users "
        "  (name, is_admin, created_at, encrypted_credentials, idp, "
        "   asvz_username, asvz_username_norm) "
        "VALUES (?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(asvz_username_norm) WHERE asvz_username_norm IS NOT NULL "
        "DO UPDATE SET "
        "  encrypted_credentials = excluded.encrypted_credentials, "
        "  idp = excluded.idp, "
        "  asvz_username = excluded.asvz_username "
        "RETURNING id",
        (asvz_username, int(is_admin), now,
         encrypted_credentials, idp, asvz_username, norm),
    )
    return int(cur.fetchone()[0])


def create_admin_user(db: Database, *, label: str = "admin") -> int:
    """Idempotent: returns the (single) admin user_id, creating one if absent."""
    row = db.conn.execute(
        "SELECT id FROM server_users "
        "WHERE is_admin = 1 AND asvz_username_norm = '__admin__' "
        "LIMIT 1"
    ).fetchone()
    if row:
        return int(row["id"])
    cur = db.conn.execute(
        "INSERT INTO server_users "
        "  (name, is_admin, created_at, asvz_username, asvz_username_norm) "
        "VALUES (?, 1, ?, '__admin__', '__admin__')",
        (label, datetime.now(timezone.utc).isoformat()),
    )
    return int(cur.lastrowid)


def find_user_by_asvz_username(db: Database, asvz_username: str):
    norm = normalize_username(asvz_username)
    row = db.conn.execute(
        "SELECT * FROM server_users WHERE asvz_username_norm = ?", (norm,)
    ).fetchone()
    return dict(row) if row else None


def list_users(db: Database) -> list[dict]:
    rows = db.conn.execute(
        "SELECT id, name, asvz_username, is_admin, created_at "
        "FROM server_users ORDER BY id"
    ).fetchall()
    return [dict(r) for r in rows]


def revoke_user(db: Database, user_id: int) -> None:
    db.conn.execute(
        "UPDATE server_keys SET revoked = 1 WHERE user_id = ?", (user_id,)
    )


# ---- bearer CRUD ----
def issue_bearer_for(db: Database, user_id: int, label: str) -> tuple[int, str]:
    token = issue_token()
    now = datetime.now(timezone.utc).isoformat()
    cur = db.conn.execute(
        "INSERT INTO server_keys (user_id, token_hash, label, created_at) "
        "VALUES (?, ?, ?, ?) RETURNING id",
        (user_id, hash_token(token), label, now),
    )
    return int(cur.fetchone()[0]), token


def find_user_by_token(db: Database, token: str):
    """Return (user_dict, bearer_id) or None."""
    candidate = hash_token(token)
    rows = db.conn.execute(
        "SELECT u.*, k.id AS _bearer_id, k.token_hash AS _stored "
        "FROM server_users u JOIN server_keys k ON k.user_id = u.id "
        "WHERE k.revoked = 0"
    ).fetchall()
    for row in rows:
        if secrets.compare_digest(row["_stored"], candidate):
            d = dict(row); bid = int(d.pop("_bearer_id"))
            d.pop("_stored", None)
            return d, bid
    return None


def revoke_bearer(db: Database, *, bearer_id: int) -> None:
    db.conn.execute("UPDATE server_keys SET revoked = 1 WHERE id = ?", (bearer_id,))


def revoke_admin_bearers(db: Database) -> None:
    db.conn.execute(
        "UPDATE server_keys SET revoked = 1 WHERE user_id IN "
        "(SELECT id FROM server_users WHERE is_admin = 1)"
    )


def enforce_bearer_cap(db: Database, user_id: int, cap: int) -> int:
    """Revoke oldest active bearers until count <= cap. Returns # revoked."""
    if cap <= 0:
        return 0
    excess = db.conn.execute(
        "SELECT id FROM server_keys "
        "WHERE user_id = ? AND revoked = 0 "
        "ORDER BY id ASC",
        (user_id,),
    ).fetchall()
    over = len(excess) - cap
    if over <= 0:
        return 0
    ids = [r["id"] for r in excess[:over]]
    db.conn.executemany(
        "UPDATE server_keys SET revoked = 1 WHERE id = ?",
        [(i,) for i in ids],
    )
    return over


def list_bearers_for_user(db: Database, user_id: int) -> list[dict]:
    rows = db.conn.execute(
        "SELECT id, label, created_at, revoked FROM server_keys "
        "WHERE user_id = ? ORDER BY id ASC",
        (user_id,),
    ).fetchall()
    return [dict(r) for r in rows]


# ---- per-user scoping helpers (slice 3) ----
def _stamp(db: Database, table: str, where: str, args: tuple) -> int:
    """UPDATE table SET user_id, modified_at WHERE <where>; returns rowcount."""
    cur = db.conn.execute(
        f"UPDATE {table} SET user_id = ?, modified_at = ? WHERE {where}",
        (args[0], datetime.now(timezone.utc).isoformat(), *args[1:]),
    )
    return cur.rowcount or 0


def stamp_subscription_user(db: Database, sub_id: int, user_id: int) -> None:
    _stamp(db, "subscriptions", "id = ?", (user_id, sub_id))


def stamp_lessons_for_subscription(db, sub_id: int, user_id: int) -> int:
    return _stamp(db, "lessons", "subscription_id = ?", (user_id, sub_id))


def stamp_lesson_user(db: Database, lesson_id: int, user_id: int) -> None:
    _stamp(db, "lessons", "id = ?", (user_id, lesson_id))


def _get_owned(db: Database, table: str, row_id: int, user_id: int):
    """Return row dict iff (id, user_id) match, else None."""
    row = db.conn.execute(
        f"SELECT * FROM {table} WHERE id = ? AND user_id = ?",
        (row_id, user_id),
    ).fetchone()
    return dict(row) if row else None


def get_user_subscription(db: Database, sub_id: int, user_id: int):
    return _get_owned(db, "subscriptions", sub_id, user_id)


def get_user_lesson(db: Database, lesson_id: int, user_id: int):
    return _get_owned(db, "lessons", lesson_id, user_id)
