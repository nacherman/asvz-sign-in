# ============================================================
# File:        src/asvz_app/widgets/server_connect.py
# Version:     0.1.0
# Description: Helper that runs server-join + me() against a RemoteController.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging

log = logging.getLogger(__name__)


def perform_server_connect(
    *,
    remote_controller,
    settings_service,
    server_pane,
    server_url: str,
    join_code: str,
    idp_value: str,
    user: str,
    password: str,
) -> bool:
    """Drive a slice-2 join + identity check; persist on success.

    Returns True on success, False otherwise. The status label on
    `server_pane` is updated for both branches. Persists `server_url`
    and `server_token` via `settings_service` on success.
    """
    if remote_controller is None:
        server_pane.show_status(
            "Cannot connect: no remote controller available "
            "(start the app in interface mode).",
            "error",
        )
        return False

    ok = False
    try:
        ok = remote_controller.join(
            server_url, join_code, idp_value, user, password,
        )
    except Exception as exc:
        log.exception("server join raised")
        server_pane.show_status(f"Connect failed: {exc}", "error")
        return False

    if not ok:
        server_pane.show_status(
            "Connect failed — see log tail for details.", "error",
        )
        return False

    bearer = remote_controller._sess.headers.get("Authorization", "")
    token = bearer.split(" ", 1)[1] if bearer.startswith("Bearer ") else ""
    settings_service.save_server_url(server_url)
    if token:
        settings_service.save_server_token(token)

    identity = None
    try:
        identity = remote_controller.me()
    except Exception:
        log.exception("me() raised after successful join")

    if identity:
        username = identity.get("asvz_username") or user
        role = "admin" if identity.get("is_admin") else "user"
        server_pane.show_status(
            f"Connected as {username} ({role}).", "success",
        )
    else:
        server_pane.show_status(
            "Joined the server, but identity check failed.", "error",
        )
    return True
