# ============================================================
# File:        src/asvz_core/dev_credentials.py
# Version:     0.1.0
# Description: Single source of truth for diagnostic / dev credentials.
# Author:      Nils Achermann
# ============================================================

"""Loader for test / dev credentials. NOT used by production code.

Production code reads credentials from environment variables (the
all-in-one app uses Windows keyring; the server stores Fernet-encrypted
credentials in SQLite). This module exists so diagnostic scripts and
manual integration tests have one place to point at — instead of
hardcoding a real password into many scratch files.

Resolution order (first match wins):
1. Environment variables (`ASVZ_USERNAME`, `ASVZ_PASSWORD`, `ASVZ_IDP`,
   `ASVZ_TEST_LESSON_ID`, `ASVZ_SERVER_HOST`, `ASVZ_SERVER_JOIN_CODE`)
2. `$ASVZ_SIGN_IN_CREDENTIALS` file path
3. `<repo>/secrets/credentials.json`
4. `%APPDATA%/ASVZ_SIGN_IN/credentials.json` on Windows
5. `~/.config/asvz_sign_in/credentials.json` on Linux

The file format is JSON — see `secrets/credentials.example.json` for
the schema.

`load()` raises `MissingCredentialsError` if nothing is set; tests can
catch this to skip themselves.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path


class MissingCredentialsError(RuntimeError):
    """Raised when no credentials source is configured."""


@dataclass(frozen=True)
class DevCredentials:
    asvz_username: str
    asvz_password: str
    asvz_idp: str = "ETH"
    test_lesson_id: int = 0
    asvz_server_host: str = ""
    asvz_server_join_code: str = ""


def _candidate_paths() -> list[Path]:
    candidates: list[Path] = []
    override = os.environ.get("ASVZ_SIGN_IN_CREDENTIALS")
    if override:
        candidates.append(Path(override))
    here = Path(__file__).resolve()
    # Walk up to find the repo root (contains secrets/credentials.json)
    for parent in [here.parent, *here.parents]:
        candidates.append(parent / "secrets" / "credentials.json")
    appdata = os.environ.get("APPDATA")
    if appdata:
        candidates.append(Path(appdata) / "ASVZ_SIGN_IN" / "credentials.json")
    home_cfg = Path.home() / ".config" / "asvz_sign_in" / "credentials.json"
    candidates.append(home_cfg)
    seen: set[Path] = set()
    out: list[Path] = []
    for c in candidates:
        if c in seen:
            continue
        seen.add(c)
        out.append(c)
    return out


def _from_env() -> DevCredentials | None:
    user = os.environ.get("ASVZ_USERNAME", "").strip()
    pw = os.environ.get("ASVZ_PASSWORD", "").strip()
    if not user or not pw:
        return None
    return DevCredentials(
        asvz_username=user,
        asvz_password=pw,
        asvz_idp=os.environ.get("ASVZ_IDP", "ETH").strip() or "ETH",
        test_lesson_id=int(os.environ.get("ASVZ_TEST_LESSON_ID", "0") or 0),
        asvz_server_host=os.environ.get("ASVZ_SERVER_HOST", "").strip(),
        asvz_server_join_code=os.environ.get("ASVZ_SERVER_JOIN_CODE", "").strip(),
    )


def _from_file() -> DevCredentials | None:
    for path in _candidate_paths():
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        user = (data.get("asvz_username") or "").strip()
        pw = (data.get("asvz_password") or "").strip()
        if not user or not pw:
            continue
        return DevCredentials(
            asvz_username=user,
            asvz_password=pw,
            asvz_idp=(data.get("asvz_idp") or "ETH").strip() or "ETH",
            test_lesson_id=int(data.get("test_lesson_id") or 0),
            asvz_server_host=(data.get("asvz_server_host") or "").strip(),
            asvz_server_join_code=(data.get("asvz_server_join_code") or "").strip(),
        )
    return None


def load() -> DevCredentials:
    """Return credentials from env or file. Raise MissingCredentialsError if neither."""
    creds = _from_env() or _from_file()
    if creds is None:
        paths = "\n  ".join(str(p) for p in _candidate_paths())
        raise MissingCredentialsError(
            "No ASVZ test credentials found. Either set ASVZ_USERNAME and "
            "ASVZ_PASSWORD env vars, or write a JSON file at one of:\n  "
            + paths
            + "\nSee secrets/credentials.example.json for the schema."
        )
    return creds
