# ============================================================
# File:        tests/asvz_app/test_settings_service.py
# Version:     0.2.1
# Description: Tests for SettingsService with keyring mocking.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from asvz_app.settings_service import SettingsService


@patch("keyring.set_password")
@patch("keyring.get_password")
def test_settings_service_save_and_load_credentials(
    mock_get, mock_set, tmp_path, monkeypatch
):
    """SettingsService saves and loads credentials via keyring."""
    monkeypatch.setenv("APPDATA", str(tmp_path))

    def get_side_effect(service, key):
        if key == "switch_username":
            return "testuser"
        elif key == "switch_password":
            return "testpass"
        return None

    mock_get.side_effect = get_side_effect

    service = SettingsService()
    service.save_credentials("testuser", "testpass")

    mock_set.assert_any_call("ASVZ_SIGN_IN", "switch_username", "testuser")
    mock_set.assert_any_call("ASVZ_SIGN_IN", "switch_password", "testpass")

    creds = service.load_credentials()
    assert creds == ("testuser", "testpass")


@patch("keyring.delete_password")
def test_settings_service_forget_credentials(mock_delete, tmp_path, monkeypatch):
    """SettingsService.forget_credentials deletes both credential keys."""
    monkeypatch.setenv("APPDATA", str(tmp_path))

    service = SettingsService()
    service.forget_credentials()

    mock_delete.assert_any_call("ASVZ_SIGN_IN", "switch_username")
    mock_delete.assert_any_call("ASVZ_SIGN_IN", "switch_password")
    assert mock_delete.call_count == 2


def test_settings_service_json_config(tmp_path, monkeypatch):
    """SettingsService saves and loads non-secret config as JSON."""
    monkeypatch.setenv("APPDATA", str(tmp_path))

    service = SettingsService()
    service.set("idp", "ETH")
    service.set("default_timeframe", "4 weeks")

    assert service.get("idp") == "ETH"
    assert service.get("default_timeframe") == "4 weeks"
    assert service.get("nonexistent", "default") == "default"


def test_settings_service_config_file_created(tmp_path, monkeypatch):
    """SettingsService creates config file."""
    monkeypatch.setenv("APPDATA", str(tmp_path))

    service = SettingsService()
    service.set("test_key", "test_value")

    config_path = tmp_path / "ASVZ_SIGN_IN" / "config.json"
    assert config_path.exists()

    data = json.loads(config_path.read_text())
    assert data["test_key"] == "test_value"


def test_settings_service_handles_corrupted_json(tmp_path, monkeypatch):
    """SettingsService handles corrupted JSON gracefully."""
    monkeypatch.setenv("APPDATA", str(tmp_path))
    app_dir = tmp_path / "ASVZ_SIGN_IN"
    app_dir.mkdir()
    config_file = app_dir / "config.json"
    config_file.write_text("{ invalid json }")

    service = SettingsService()
    assert service.get("key") is None
    assert service.get("key", "default") == "default"


def test_settings_service_server_pair_round_trip(tmp_path, monkeypatch):
    """save_server_url + save_server_token + load_server_pair round-trip."""
    monkeypatch.setenv("APPDATA", str(tmp_path))
    service = SettingsService()
    assert service.load_server_pair() is None
    service.save_server_url("https://srv.example.com")
    # url alone is not enough — both required
    assert service.load_server_pair() is None
    service.save_server_token("tok-abc")
    assert service.load_server_pair() == ("https://srv.example.com", "tok-abc")


def test_settings_service_server_pair_empty_string_treated_as_unset(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    service = SettingsService()
    service.save_server_url("")
    service.save_server_token("")
    assert service.load_server_pair() is None
