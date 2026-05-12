# ============================================================
# File:        src/asvz_server/saml_gate.py
# Version:     0.1.0
# Description: SAML join-gate; serializes Selenium and splits 401/502.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import enum
import logging
import threading
from dataclasses import dataclass
from typing import Callable

from asvz_core.auth.saml_login import SamlLoginError, perform_login
from asvz_core.auth.token_store import AuthSession

log = logging.getLogger(__name__)

_lock = threading.Lock()


class GateOutcome(enum.Enum):
    OK = "ok"
    CREDENTIALS_REJECTED = "credentials_rejected"   # -> HTTP 401
    INFRA_FAILURE = "infra_failure"                 # -> HTTP 502


@dataclass
class GateResult:
    outcome: GateOutcome
    session: AuthSession | None = None
    detail: str = ""


SamlFn = Callable[[str, str, str], AuthSession]


class SamlGate:
    """Serialize Selenium-based SAML logins; classify failures."""

    def __init__(self, saml_fn: SamlFn | None = None) -> None:
        self._saml = saml_fn or _wrap_perform_login

    def attempt(self, idp: str, username: str, password: str) -> GateResult:
        with _lock:
            try:
                session = self._saml(idp, username, password)
                return GateResult(GateOutcome.OK, session=session)
            except SamlLoginError as exc:
                log.info("SAML credentials rejected for %s: %s", username, exc)
                return GateResult(GateOutcome.CREDENTIALS_REJECTED, detail=str(exc))
            except Exception as exc:
                log.exception("SAML infrastructure failure")
                return GateResult(GateOutcome.INFRA_FAILURE, detail=str(exc))


def _wrap_perform_login(idp: str, username: str, password: str) -> AuthSession:
    """Adapter so callers pass an IdP string (matches HTTP body)."""
    from asvz_core.auth.idp_resolver import IdP
    return perform_login(IdP(idp), username, password)
