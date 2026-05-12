# ============================================================
# File:        tests/asvz_core/test_dev_credentials.py
# Version:     0.1.0
# Description: Unit tests for the dev/test credentials loader.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import json

import pytest

from asvz_core.dev_credentials import (
    MissingCredentialsError,
    DevCredentials,
    load,
)


@pytest.fixture(autouse=True)
def _no_repo_secrets(monkeypatch, tmp_path):
    """Force the loader to NOT find the repo's secrets/credentials.json
    by pointing every override to an empty tmp dir, so we test the
    isolated behaviour."""
    monkeypatch.setenv("ASVZ_SIGN_IN_CREDENTIALS", str(tmp_path / "nothing.json"))
    # Strip any pre-existing env so the env path doesn't accidentally win.
    for var in (
        "ASVZ_USERNAME", "ASVZ_PASSWORD", "ASVZ_IDP",
        "ASVZ_TEST_LESSON_ID", "ASVZ_SERVER_HOST", "ASVZ_SERVER_JOIN_CODE",
    ):
        monkeypatch.delenv(var, raising=False)
    # Redirect the home/appdata candidates so they can't accidentally hit
    # a real file on the test machine.
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(
        "asvz_core.dev_credentials._candidate_paths",
        lambda: [tmp_path / "nothing.json"],
    )


def test_env_vars_take_precedence(monkeypatch):
    monkeypatch.setenv("ASVZ_USERNAME", "alice")
    monkeypatch.setenv("ASVZ_PASSWORD", "p4ss")
    creds = load()
    assert creds.asvz_username == "alice"
    assert creds.asvz_password == "p4ss"
    assert creds.asvz_idp == "ETH"  # default
    assert creds.test_lesson_id == 0


def test_env_vars_with_overrides(monkeypatch):
    monkeypatch.setenv("ASVZ_USERNAME", "bob")
    monkeypatch.setenv("ASVZ_PASSWORD", "x")
    monkeypatch.setenv("ASVZ_IDP", "Switch")
    monkeypatch.setenv("ASVZ_TEST_LESSON_ID", "42")
    creds = load()
    assert creds.asvz_idp == "Switch"
    assert creds.test_lesson_id == 42


def test_file_when_no_env(monkeypatch, tmp_path):
    cred_file = tmp_path / "creds.json"
    cred_file.write_text(json.dumps({
        "asvz_username": "carol",
        "asvz_password": "y",
        "asvz_idp": "Direct",
        "test_lesson_id": 999,
    }))
    monkeypatch.setattr(
        "asvz_core.dev_credentials._candidate_paths",
        lambda: [cred_file],
    )
    creds = load()
    assert creds.asvz_username == "carol"
    assert creds.asvz_idp == "Direct"
    assert creds.test_lesson_id == 999


def test_raises_when_no_source():
    with pytest.raises(MissingCredentialsError):
        load()


def test_skips_partial_file(monkeypatch, tmp_path):
    """A file with username but no password is invalid; loader must skip it."""
    cred_file = tmp_path / "creds.json"
    cred_file.write_text(json.dumps({"asvz_username": "x"}))
    monkeypatch.setattr(
        "asvz_core.dev_credentials._candidate_paths",
        lambda: [cred_file],
    )
    with pytest.raises(MissingCredentialsError):
        load()


def test_empty_env_falls_back_to_file(monkeypatch, tmp_path):
    """ASVZ_USERNAME='' should not be treated as 'set'."""
    monkeypatch.setenv("ASVZ_USERNAME", "")
    monkeypatch.setenv("ASVZ_PASSWORD", "")
    cred_file = tmp_path / "creds.json"
    cred_file.write_text(json.dumps({
        "asvz_username": "fileuser",
        "asvz_password": "filepw",
    }))
    monkeypatch.setattr(
        "asvz_core.dev_credentials._candidate_paths",
        lambda: [cred_file],
    )
    creds = load()
    assert creds.asvz_username == "fileuser"


def test_dataclass_is_frozen():
    """Credentials are immutable so callers can't accidentally mutate them."""
    c = DevCredentials(asvz_username="x", asvz_password="y")
    with pytest.raises(Exception):
        c.asvz_password = "z"  # type: ignore
