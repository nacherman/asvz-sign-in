# ============================================================
# File:        src/asvz_app/auth_wiring.py
# Version:     0.2.0
# Description: Builds the callables that run the real SAML login flow.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
from typing import Callable

log = logging.getLogger(__name__)

_IDP_LABEL_TO_VALUE: dict[str, str] = {
    "ETH": "eth",
    "Switch edu-ID": "edu_id",
    "Direct ASVZ": "asvz",
}


def _label_to_idp(label: str):
    """Map a user-facing IdP label to an IdP enum (defaulting to ETH)."""
    from asvz_core.auth.idp_resolver import IdP
    if not label:
        return IdP.ETH
    if label in _IDP_LABEL_TO_VALUE:
        return IdP(_IDP_LABEL_TO_VALUE[label])
    try:
        return IdP(label)
    except ValueError:
        return IdP.ETH


def _run_saml(services: dict, idp_str: str, user: str, password: str) -> None:
    """Run perform_login and persist the resulting session."""
    from asvz_core.auth.idp_resolver import IdP
    from asvz_core.auth.saml_login import perform_login
    try:
        idp = IdP(idp_str)
    except ValueError:
        idp = _label_to_idp(idp_str)
    session = perform_login(idp, user, password)
    services["token_store"].save(session)
    services["api"].attach(session)
    log.info(
        "auth: bearer captured (%d chars), cookies=%d",
        len(session.bearer or ""),
        len(session.cookies or {}),
    )


def make_auth_login(services: dict) -> Callable[[str, str, str], None]:
    """Return the callable AppController invokes on a worker thread."""
    def _auth_login(idp_str: str, user: str, password: str) -> None:
        _run_saml(services, idp_str, user, password)
    return _auth_login


def make_refresh_session(services: dict) -> Callable[[], None]:
    """Return a no-arg callable that re-runs SAML using stored credentials.

    Used by SignupRunner when its bearer is rejected (HTTP 401). Reads
    username/password from the keyring-backed SettingsService and the
    IdP label from JSON config (default 'ETH'). Raises if no creds saved.
    """
    def _refresh() -> None:
        from asvz_app.settings_service import SettingsService
        settings = SettingsService()
        creds = settings.load_credentials()
        if creds is None:
            raise RuntimeError("auth refresh: no saved credentials")
        user, password = creds
        if not user or not password:
            raise RuntimeError("auth refresh: incomplete saved credentials")
        idp_label = settings.get("idp", "ETH")
        idp = _label_to_idp(idp_label)
        log.info("auth refresh: re-running SAML for idp=%s user=%s", idp.value, user)
        _run_saml(services, idp.value, user, password)
    return _refresh
