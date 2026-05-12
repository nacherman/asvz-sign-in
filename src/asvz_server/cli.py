# ============================================================
# File:        src/asvz_server/cli.py
# Version:     0.1.1
# Description: Server-side CLI (install / serve / rotate-* / users / status).
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import argparse
import logging
import sys

from asvz_core.storage.db import Database
from asvz_server import secrets_store, storage as st
from asvz_server.config import ServerConfig
from asvz_server.encryption import load_or_create_master_key, master_key_path
from asvz_server.migrations import ensure_v2_schema

log = logging.getLogger("asvz_server.cli")


def _open_db() -> Database:
    db = Database()
    st.ensure_server_schema(db)
    ensure_v2_schema(db)
    return db


def _has_secret(db, name: str) -> bool:
    return db.conn.execute(
        "SELECT 1 FROM server_secrets WHERE name = ?", (name,)
    ).fetchone() is not None


def _cmd_install(_args) -> int:
    db = _open_db()
    load_or_create_master_key()
    admin = None
    join = None
    if not _has_secret(db, "admin_password"):
        admin = secrets_store.rotate_secret(db, "admin_password")
    if not _has_secret(db, "join_code"):
        join = secrets_store.rotate_secret(db, "join_code")
    st.create_admin_user(db)
    print("=" * 60)
    print("ASVZ_SIGN_IN server installed.")
    if admin is not None:
        # Leading two-space prefix is grepped by install.sh - keep it.
        print(f"  admin_password : {admin}")
    else:
        print("# admin_password unchanged (already set; "
              "use set-admin-password to rotate)")
    if join is not None:
        print(f"  join_code      : {join}")
    else:
        print("# join_code unchanged (already set; "
              "use set-join-code to rotate)")
    print(f"  fernet key     : {master_key_path()}")
    print("Save the printed passwords now - they are not shown again.")
    print("=" * 60)
    return 0


def _cmd_serve(_args) -> int:
    from waitress import serve as waitress_serve
    from asvz_server.app import create_app
    cfg = ServerConfig.from_env()
    app = create_app()
    log.info("waitress serving on %s:%d", cfg.bind, cfg.port)
    waitress_serve(app, host=cfg.bind, port=cfg.port, threads=8)
    return 0


def _cmd_set_join_code(args) -> int:
    db = _open_db()
    if args.value:
        secrets_store.set_secret(db, "join_code", args.value)
        print("join_code set to provided value.")
    else:
        new = secrets_store.rotate_secret(db, "join_code")
        print(f"join_code: {new}")
    return 0


def _cmd_set_admin_password(args) -> int:
    db = _open_db()
    if args.value:
        secrets_store.set_secret(db, "admin_password", args.value)
        print("admin_password set to provided value.")
    else:
        new = secrets_store.rotate_secret(db, "admin_password")
        print(f"admin_password: {new}")
    st.revoke_admin_bearers(db)
    print("All admin bearers revoked. Re-login required.")
    return 0


def _cmd_rotate_key(_args) -> int:
    from asvz_server.encryption import re_encrypt_all
    db = _open_db()
    n = re_encrypt_all(db)
    print(f"Re-encrypted {n} credential row(s) with a fresh master key.")
    return 0


def _cmd_users_list(_args) -> int:
    db = _open_db()
    for u in st.list_users(db):
        asvz = u.get("asvz_username") if isinstance(u, dict) else None
        print(f"  {u['id']:>4}  admin={u['is_admin']}  "
              f"asvz={asvz or '-'}  ({u['name']})")
    return 0


def _find_user(db, needle: str):
    needle = needle.casefold().strip()
    for u in st.list_users(db):
        if (u.get("asvz_username") or "").casefold().strip() == needle:
            return u
        if (u.get("name") or "").casefold().strip() == needle:
            return u
    return None


def _cmd_users_revoke(args) -> int:
    db = _open_db()
    target = _find_user(db, args.name)
    if not target:
        print(f"no user matches {args.name!r}")
        return 1
    st.revoke_user(db, target["id"])
    db.conn.execute(
        "UPDATE server_users SET encrypted_credentials = NULL WHERE id = ?",
        (target["id"],),
    )
    print(f"revoked all bearers and wiped credentials "
          f"for user_id={target['id']}")
    return 0


def _cmd_bearers_list(args) -> int:
    db = _open_db()
    target = _find_user(db, args.name)
    if target is None:
        print(f"no user matches {args.name!r}")
        return 1
    for b in st.list_bearers_for_user(db, target["id"]):
        flag = "REVOKED" if b["revoked"] else "active"
        print(f"  {b['id']:>4}  {flag}  {b['label']}  ({b['created_at']})")
    return 0


def _cmd_bearers_revoke(args) -> int:
    db = _open_db()
    st.revoke_bearer(db, bearer_id=args.bearer_id)
    print(f"bearer {args.bearer_id} revoked")
    return 0


def _cmd_status(_args) -> int:
    db = _open_db()
    n = db.conn.execute("SELECT COUNT(*) FROM server_users").fetchone()[0]
    has_admin = _has_secret(db, "admin_password")
    has_join = _has_secret(db, "join_code")
    print(f"db: {db._path}")
    print(f"key: {master_key_path()}")
    print(f"users: {n}")
    print(f"admin_password set: {has_admin}")
    print(f"join_code set: {has_join}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="asvz_server")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("install").set_defaults(fn=_cmd_install)
    sub.add_parser("serve").set_defaults(fn=_cmd_serve)
    sjc = sub.add_parser("set-join-code")
    sjc.add_argument("value", nargs="?")
    sjc.set_defaults(fn=_cmd_set_join_code)
    sap = sub.add_parser("set-admin-password")
    sap.add_argument("value", nargs="?")
    sap.set_defaults(fn=_cmd_set_admin_password)
    sub.add_parser("rotate-key").set_defaults(fn=_cmd_rotate_key)

    ul = sub.add_parser("users")
    ul_sub = ul.add_subparsers(dest="users_cmd", required=True)
    ul_sub.add_parser("list").set_defaults(fn=_cmd_users_list)
    ulr = ul_sub.add_parser("revoke")
    ulr.add_argument("name")
    ulr.set_defaults(fn=_cmd_users_revoke)

    bl = sub.add_parser("bearers")
    bl_sub = bl.add_subparsers(dest="bearers_cmd", required=True)
    bll = bl_sub.add_parser("list")
    bll.add_argument("name")
    bll.set_defaults(fn=_cmd_bearers_list)
    blr = bl_sub.add_parser("revoke")
    blr.add_argument("bearer_id", type=int)
    blr.set_defaults(fn=_cmd_bearers_revoke)

    sub.add_parser("status").set_defaults(fn=_cmd_status)

    args = p.parse_args(argv if argv is not None else sys.argv[1:])
    return args.fn(args)
