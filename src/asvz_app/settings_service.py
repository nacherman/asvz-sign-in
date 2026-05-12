# ============================================================
# File:        src/asvz_app/settings_service.py
# Version:     0.2.0
# Description: Wraps keyring and JSON config in %APPDATA%.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import json
from pathlib import Path

import keyring

from asvz_core.config import KEYRING_SERVICE, app_data_dir

_USER_KEY = "switch_username"
_PWD_KEY = "switch_password"
_CONFIG_FILE = "config.json"


class SettingsService:
    """Credentials in keyring; non-secret config in JSON."""

    def __init__(self) -> None:
        self._config_path: Path = app_data_dir() / _CONFIG_FILE

    # --- credentials ---------------------------------------------------

    def save_credentials(self, user: str, password: str) -> None:
        keyring.set_password(KEYRING_SERVICE, _USER_KEY, user)
        keyring.set_password(KEYRING_SERVICE, _PWD_KEY, password)

    def load_credentials(self) -> tuple[str, str] | None:
        """Return (username, password) if either is set; None if both empty.

        Each field may be the empty string when only the other has been
        entered. Callers must check the individual fields, not just truthiness.
        """
        u = keyring.get_password(KEYRING_SERVICE, _USER_KEY) or ""
        p = keyring.get_password(KEYRING_SERVICE, _PWD_KEY) or ""
        if not u and not p:
            return None
        return (u, p)

    def forget_credentials(self) -> None:
        for key in (_USER_KEY, _PWD_KEY):
            try:
                keyring.delete_password(KEYRING_SERVICE, key)
            except keyring.errors.PasswordDeleteError:
                pass

    # --- non-secret config --------------------------------------------

    def get(self, key: str, default=None):
        if not self._config_path.exists():
            return default
        try:
            data = json.loads(self._config_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return default
        return data.get(key, default)

    def set(self, key: str, value) -> None:
        data = {}
        if self._config_path.exists():
            try:
                data = json.loads(self._config_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                data = {}
        data[key] = value
        self._config_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    # --- server (interface-mode) pairing ------------------------------

    def save_server_url(self, url: str) -> None:
        """Persist the server base URL for interface mode."""
        self.set("server_url", url)

    def save_server_token(self, token: str) -> None:
        """Persist the bearer issued by the server."""
        self.set("server_token", token)

    def load_server_pair(self) -> tuple[str, str] | None:
        """Return (url, token) if both are set; None otherwise."""
        url = self.get("server_url", "") or ""
        token = self.get("server_token", "") or ""
        if url and token:
            return (url, token)
        return None
