# ============================================================
# File:        src/asvz_server/encryption.py
# Version:     0.2.0
# Description: Fernet symmetric encryption for stored user credentials.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import os
from pathlib import Path

from cryptography.fernet import Fernet

from asvz_core.config import app_data_dir


def master_key_path() -> Path:
    """Resolve master-key path; honours ASVZ_SERVER_KEY_PATH for tests."""
    override = os.environ.get("ASVZ_SERVER_KEY_PATH")
    if override:
        return Path(override)
    return app_data_dir() / "server.key"


def load_or_create_master_key() -> bytes:
    path = master_key_path()
    if path.exists():
        return path.read_bytes()
    path.parent.mkdir(parents=True, exist_ok=True)
    key = Fernet.generate_key()
    path.write_bytes(key)
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return key


def encrypt(plaintext: str) -> bytes:
    return Fernet(load_or_create_master_key()).encrypt(plaintext.encode("utf-8"))


def decrypt(ciphertext: bytes) -> str:
    return Fernet(load_or_create_master_key()).decrypt(ciphertext).decode("utf-8")


def re_encrypt_all(db) -> int:
    """Rotate the master Fernet key and re-encrypt every encrypted_credentials.

    Atomic and crash-safe:
      1. Decrypt all rows under the OLD key (read-only, no tx).
      2. Stage the NEW key file under server.key.new (NOT yet swapped in).
      3. BEGIN IMMEDIATE; UPDATE all rows with NEW-key ciphertext; COMMIT.
      4. Only after COMMIT: os.replace(server.key.new, server.key) — atomic
         on POSIX, so a crash here leaves the new key on disk and the new
         ciphertext in the DB (consistent), or the old key + a stranded
         server.key.new file (consistent — startup ignores .new).

    A crash at any earlier point leaves the OLD key file + OLD ciphertext
    in the DB — fully recoverable.
    """
    key_path = master_key_path()
    old_fernet = Fernet(load_or_create_master_key())

    # 1. Decrypt all rows up front, outside any transaction.
    rows = db.conn.execute(
        "SELECT id, encrypted_credentials FROM server_users "
        "WHERE encrypted_credentials IS NOT NULL"
    ).fetchall()
    plaintexts: list[tuple[int, str]] = []
    for row in rows:
        pt = old_fernet.decrypt(row["encrypted_credentials"]).decode("utf-8")
        plaintexts.append((int(row["id"]), pt))

    # 2. Stage the new key on disk WITHOUT swapping it in.
    new_key = Fernet.generate_key()
    new_fernet = Fernet(new_key)
    staged = key_path.with_suffix(key_path.suffix + ".new")
    staged.write_bytes(new_key)
    try:
        staged.chmod(0o600)
    except OSError:
        pass

    # 3. Re-encrypt + persist atomically.
    db.conn.execute("BEGIN IMMEDIATE")
    try:
        for uid, pt in plaintexts:
            db.conn.execute(
                "UPDATE server_users SET encrypted_credentials = ? WHERE id = ?",
                (new_fernet.encrypt(pt.encode("utf-8")), uid),
            )
        db.conn.execute("COMMIT")
    except Exception:
        db.conn.execute("ROLLBACK")
        try:
            staged.unlink()
        except FileNotFoundError:
            pass
        raise

    # 4. Atomic swap of the key file.
    os.replace(str(staged), str(key_path))
    return len(plaintexts)
