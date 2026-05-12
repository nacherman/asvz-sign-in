# ============================================================
# File:        tests/integration/test_saml_pipeline_e2e.py
# Version:     0.1.0
# Description: Sign-in pipeline plumbing: SettingsTab click ->
#              AppController -> mocked perform_login -> TokenStore.save +
#              ApiClient.attach. Failure path surfaces via log_message.
#              Also pins IdP selectors to match what the live ASVZ /
#              SWITCH WAYF / Shibboleth pages serve today.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from asvz_core.auth.idp_resolver import IdP, resolve_idp
from asvz_core.auth.saml_login import _SWITCH_AAI_BUTTON, _WAYF_SELECT
from asvz_core.auth.token_store import AuthSession


# ----------------------------------------------------------------------
# Stateful keyring fake — same pattern as tests/asvz_app/test_settings_tab_deep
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
def fake_session() -> AuthSession:
    return AuthSession(
        bearer="ey.fake.payload",
        cookies={"asvz": "cookieval"},
        captured_at="2026-05-08T10:00:00",
    )


@pytest.fixture
def wired_controller(qtbot, fake_session):
    """An AppController wired with a closure that mirrors main.py:_auth_login.

    Patches asvz_core.auth.saml_login.perform_login (the import source used
    inside main.py's local closure). token_store and api are MagicMocks so
    we can assert .save() / .attach() were called.
    """
    from asvz_app.app_controller import AppController

    perform_patch = patch(
        "asvz_core.auth.saml_login.perform_login",
        return_value=fake_session,
    )
    perform_mock = perform_patch.start()

    token_store = MagicMock(name="TokenStore")
    api = MagicMock(name="ApiClient")

    def _auth_login(idp_str: str, user: str, password: str) -> None:
        # Mirrors main._gui_all_in_one()._auth_login lines 147-160.
        from asvz_core.auth.idp_resolver import IdP as _IdP
        from asvz_core.auth.saml_login import perform_login

        try:
            idp = _IdP(idp_str)
        except ValueError:
            idp = _IdP.ETH
        session = perform_login(idp, user, password)
        token_store.save(session)
        api.attach(session)

    controller = AppController()
    controller.attach_services(
        signup=MagicMock(),
        subscription=MagicMock(),
        lessons_repo=MagicMock(),
        auth_login=_auth_login,
    )
    yield {
        "controller": controller,
        "perform_login": perform_mock,
        "token_store": token_store,
        "api": api,
    }
    perform_patch.stop()


@pytest.fixture
def settings_tab(qtbot, kr, wired_controller):
    """Build a SettingsTab pointing at the wired controller."""
    from asvz_app.tabs.settings_tab import SettingsTab

    widget = SettingsTab(controller=wired_controller["controller"])
    qtbot.addWidget(widget)
    return widget


# ----------------------------------------------------------------------
# Plumbing scenarios (1, 2, 3)
# ----------------------------------------------------------------------


def test_signin_click_invokes_perform_login_with_eth(
    qtbot, settings_tab, kr, wired_controller
):
    """Scenario 1: click Sign in -> perform_login(IdP.ETH, user, pwd) once."""
    kr.set_password("ASVZ_SIGN_IN", "switch_username", "alice")
    kr.set_password("ASVZ_SIGN_IN", "switch_password", "hunter2")
    settings_tab._load_settings()

    # Force ETH (default after _load_settings should already be ETH).
    idx = settings_tab._idp_combo.findText("ETH")
    settings_tab._idp_combo.setCurrentIndex(idx)

    controller = wired_controller["controller"]
    with qtbot.waitSignal(controller.auth_state_changed, timeout=5000) as blocker:
        settings_tab._signin_button.click()

    assert blocker.args == [True]
    perform_mock = wired_controller["perform_login"]
    perform_mock.assert_called_once_with(IdP.ETH, "alice", "hunter2")


def test_signin_click_saves_token_and_attaches_session(
    qtbot, settings_tab, kr, wired_controller, fake_session
):
    """Scenario 2: TokenStore.save(session) and ApiClient.attach(session) both called."""
    kr.set_password("ASVZ_SIGN_IN", "switch_username", "bob")
    kr.set_password("ASVZ_SIGN_IN", "switch_password", "s3cret")
    settings_tab._load_settings()

    controller = wired_controller["controller"]
    with qtbot.waitSignal(controller.auth_state_changed, timeout=5000):
        settings_tab._signin_button.click()

    wired_controller["token_store"].save.assert_called_once_with(fake_session)
    wired_controller["api"].attach.assert_called_once_with(fake_session)


def test_signin_failure_does_not_crash_emits_log_message(
    qtbot, settings_tab, kr, wired_controller
):
    """Scenario 3: SamlLoginError is surfaced via log_message; no crash."""
    from asvz_core.auth.saml_login import SamlLoginError

    kr.set_password("ASVZ_SIGN_IN", "switch_username", "carol")
    kr.set_password("ASVZ_SIGN_IN", "switch_password", "rosebud")
    settings_tab._load_settings()

    wired_controller["perform_login"].side_effect = SamlLoginError("nope")

    controller = wired_controller["controller"]
    with qtbot.waitSignal(controller.log_message, timeout=5000) as blocker:
        settings_tab._signin_button.click()

    level, msg = blocker.args
    assert level == "error"
    assert "nope" in msg
    # Token store / api must NOT have been touched on failure.
    wired_controller["token_store"].save.assert_not_called()
    wired_controller["api"].attach.assert_not_called()


def test_signin_failure_emits_auth_state_false(
    qtbot, settings_tab, kr, wired_controller
):
    """Scenario 3 (cont.): auth_state_changed(False) is emitted on failure."""
    from asvz_core.auth.saml_login import SamlLoginError

    kr.set_password("ASVZ_SIGN_IN", "switch_username", "dave")
    kr.set_password("ASVZ_SIGN_IN", "switch_password", "pwd")
    settings_tab._load_settings()

    wired_controller["perform_login"].side_effect = SamlLoginError("offline")

    controller = wired_controller["controller"]
    with qtbot.waitSignal(controller.auth_state_changed, timeout=5000) as blocker:
        settings_tab._signin_button.click()

    assert blocker.args == [False]


# ----------------------------------------------------------------------
# Static selector pins — these mirror the live observations in the agent
# report. If ASVZ / SWITCH / Shibboleth changes its markup, these break
# fast in CI before the live run does.
# ----------------------------------------------------------------------


def test_switch_aai_button_selector_constant():
    """saml_login pins button[name=provider][value=SwitchAai] on schalter.asvz.ch."""
    assert _SWITCH_AAI_BUTTON == 'button[name="provider"][value="SwitchAai"]'


def test_wayf_select_id_constant():
    """saml_login pins #userIdPSelection on the SWITCH WAYF page."""
    assert _WAYF_SELECT == "userIdPSelection"


def test_eth_idp_form_fields_match_shibboleth_defaults():
    """ETH IdP serves a Shibboleth form with j_username + j_password + _eventId_proceed."""
    cfg = resolve_idp(IdP.ETH)
    assert cfg.entity_id == "https://aai-logon.ethz.ch/idp/shibboleth"
    assert cfg.user_field == "j_username"
    assert cfg.password_field == "j_password"
    # ETH is single-page: user + password submitted together.
    assert cfg.submit_user_selector is None
    assert cfg.submit_password_selector == 'button[name="_eventId_proceed"]'
    assert cfg.direct is False


def test_edu_id_entity_and_form_fields():
    """Switch edu-ID is two-step: split user / password pages."""
    cfg = resolve_idp(IdP.EDU_ID)
    assert cfg.entity_id == "https://eduid.ch/idp/shibboleth"
    assert cfg.user_field == "j_username"
    assert cfg.password_field == "j_password"
    assert cfg.submit_user_selector == 'button[name="_eventId_submit"]'
    assert cfg.submit_password_selector == 'button[name="_eventId_proceed"]'


def test_asvz_direct_form_fields():
    """ASVZ-ID form is on the ASVZ login page itself: #AsvzId + #Password."""
    cfg = resolve_idp(IdP.ASVZ)
    assert cfg.direct is True
    assert cfg.entity_id is None
    assert cfg.user_field == "AsvzId"
    assert cfg.password_field == "Password"
    assert cfg.submit_password_selector == 'button.btn-primary[type="submit"]'
