# ============================================================
# File:        tests/fakes/fake_saml.py
# Version:     0.1.0
# Description: Injectable SAML adapter for unit tests; no Selenium.
# Author:      Nils Achermann
# ============================================================

from asvz_core.auth.saml_login import SamlLoginError
from asvz_core.auth.token_store import AuthSession


class FakeSaml:
    def __init__(self):
        self.calls = []
        self._behaviour = ("ok",
            AuthSession(bearer="ey.bear", cookies={}, captured_at="t"))

    def returns_ok(self, bearer="ey.bear"):
        self._behaviour = ("ok",
            AuthSession(bearer=bearer, cookies={}, captured_at="t"))

    def rejects_credentials(self):
        self._behaviour = ("creds", SamlLoginError("bad credentials"))

    def infra_failure(self):
        self._behaviour = ("infra", RuntimeError("chromedriver crashed"))

    def __call__(self, idp, username, password):
        self.calls.append((idp, username, password))
        kind, payload = self._behaviour
        if kind == "ok":
            return payload
        if kind == "creds":
            raise payload
        raise payload
