# ============================================================
# File:        tests/asvz_app/test_settings_tab_deep.py
# Version:     0.1.0
# Description: Deep interaction tests for SettingsTab (pytest-qt).
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PyQt6.QtWidgets import QLineEdit, QMessageBox

from asvz_core.auth.idp_resolver import IdP


# ----------------------------------------------------------------------
# Stateful keyring fake — shared dict so save/load/forget round-trip
# ----------------------------------------------------------------------


class _KeyringFake:
    def __init__(self) -> None:
        self.store: dict[tuple[str, str], str] = {}

    def set_password(self, service: str, key: str, value: str) -> None:
        self.store[(service, key)] = value

    def get_password(self, service: str, key: str):
        return self.store.get((service, key))

    def delete_password(self, service: str, key: str) -> None:
        if (service, key) in self.store:
            del self.store[(service, key)]
        else:
            import keyring as _k
            raise _k.errors.PasswordDeleteError("not found")


@pytest.fixture
def kr(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    fake = _KeyringFake()
    monkeypatch.setattr("keyring.set_password", fake.set_password)
    monkeypatch.setattr("keyring.get_password", fake.get_password)
    monkeypatch.setattr("keyring.delete_password", fake.delete_password)
    return fake


@pytest.fixture
def tab(qtbot, kr):
    """Build a fresh SettingsTab with a stub controller."""
    # Imported here so APPDATA env var is set first.
    from asvz_app.tabs.settings_tab import SettingsTab

    controller = MagicMock()
    widget = SettingsTab(controller=controller)
    qtbot.addWidget(widget)
    return widget


def _config(tmp_path: Path) -> dict:
    p = tmp_path / "ASVZ_SIGN_IN" / "config.json"
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


# ----------------------------------------------------------------------
# Credentials interactions
# ----------------------------------------------------------------------


def test_update_username_only_persists(tab, kr):
    """Update Username persists when only username is provided."""
    with patch(
        "asvz_app.tabs.settings_tab.QInputDialog.getText",
        return_value=("alice", True),
    ):
        tab._update_creds_button.click()

    assert kr.store.get(("ASVZ_SIGN_IN", "switch_username")) == "alice"
    assert tab._username_display.text() == "alice"
    assert tab._password_display.text() == "(not set)"


def test_update_password_only_persists(tab, kr):
    """Update Password persists when only password is provided.

    Previously, this path was gated on a non-empty username; ensure the
    setter no longer requires one.
    """
    with patch(
        "asvz_app.tabs.settings_tab.QInputDialog.getText",
        return_value=("hunter2", True),
    ):
        tab._update_password_button.click()

    assert kr.store.get(("ASVZ_SIGN_IN", "switch_password")) == "hunter2"
    assert tab._password_display.text() == "**********"
    assert tab._username_display.text() == "(not set)"


def test_update_user_then_password_round_trips(tab, kr, qtbot, tmp_path):
    """Username then password set independently both persist on reload."""
    with patch(
        "asvz_app.tabs.settings_tab.QInputDialog.getText",
        return_value=("alice", True),
    ):
        tab._update_creds_button.click()
    with patch(
        "asvz_app.tabs.settings_tab.QInputDialog.getText",
        return_value=("hunter2", True),
    ):
        tab._update_password_button.click()

    # Build a fresh tab to verify load_credentials path picks both up.
    from asvz_app.tabs.settings_tab import SettingsTab

    tab2 = SettingsTab(controller=None)
    qtbot.addWidget(tab2)
    assert tab2._username_display.text() == "alice"
    assert tab2._password_display.text() == "**********"


def test_forget_clears_credentials(tab, kr):
    """Forget removes both keyring entries when the user confirms."""
    kr.set_password("ASVZ_SIGN_IN", "switch_username", "alice")
    kr.set_password("ASVZ_SIGN_IN", "switch_password", "hunter2")
    tab._load_settings()
    assert tab._username_display.text() == "alice"

    with patch(
        "asvz_app.tabs.settings_tab.QMessageBox.question",
        return_value=QMessageBox.StandardButton.Yes,
    ):
        tab._forget_button.click()

    assert ("ASVZ_SIGN_IN", "switch_username") not in kr.store
    assert ("ASVZ_SIGN_IN", "switch_password") not in kr.store
    assert tab._username_display.text() == "(not set)"
    assert tab._password_display.text() == "(not set)"


# ----------------------------------------------------------------------
# IdP combobox + timeframe
# ----------------------------------------------------------------------


def test_idp_combobox_writes_idp_to_config(tab, tmp_path):
    """Selecting a different IdP persists to config.json."""
    # Loaded default is "ETH"; pick a different one to force a change signal.
    target = "Switch edu-ID"
    idx = tab._idp_combo.findText(target)
    assert idx >= 0
    tab._idp_combo.setCurrentIndex(idx)

    cfg = _config(tmp_path)
    assert cfg.get("idp") == target


def test_timeframe_editing_finished_writes_config(tab, tmp_path):
    """editingFinished on the timeframe input writes default_timeframe."""
    tab._timeframe_input.setText("8 weeks")
    tab._timeframe_input.editingFinished.emit()

    cfg = _config(tmp_path)
    assert cfg.get("default_timeframe") == "8 weeks"


# ----------------------------------------------------------------------
# Clock check
# ----------------------------------------------------------------------


def test_check_clock_success_updates_status(tab):
    """Successful skew measurement is rendered in the status label."""
    with patch(
        "asvz_core.utils.ntp_check.clock_skew_seconds", return_value=0.1
    ):
        tab._ntp_check_button.click()

    text = tab._ntp_status.text()
    assert "+0.10s" in text
    assert "(ok)" in text


def test_check_clock_failure_updates_status(tab):
    """An exception from the NTP probe is surfaced to the status label."""
    with patch(
        "asvz_core.utils.ntp_check.clock_skew_seconds",
        side_effect=RuntimeError("dns boom"),
    ):
        tab._ntp_check_button.click()

    assert "check failed" in tab._ntp_status.text()
    assert "dns boom" in tab._ntp_status.text()


# ----------------------------------------------------------------------
# Sign-in button
# ----------------------------------------------------------------------


def test_signin_without_credentials_prompts_user(tab):
    """No creds saved → status nudges the user; controller.login not called."""
    tab._signin_button.click()
    assert "Set username and password first" in tab._signin_status.text()
    tab.controller.login.assert_not_called()


def test_signin_with_credentials_dispatches_to_controller(tab, kr):
    """With creds and a controller, login() is dispatched once with the IdP value."""
    kr.set_password("ASVZ_SIGN_IN", "switch_username", "alice")
    kr.set_password("ASVZ_SIGN_IN", "switch_password", "hunter2")

    # Force the combobox to a known IdP so the assert is deterministic.
    idx = tab._idp_combo.findText("ETH")
    tab._idp_combo.setCurrentIndex(idx)

    tab._signin_button.click()

    tab.controller.login.assert_called_once_with(IdP.ETH.value, "alice", "hunter2")
    assert "dispatched" in tab._signin_status.text()
