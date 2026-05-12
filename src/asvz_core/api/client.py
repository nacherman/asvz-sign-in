# ============================================================
# File:        src/asvz_core/api/client.py
# Version:     0.2.1
# Description: Shared requests.Session wrapper with auth + retry.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
from typing import Callable

import requests

from asvz_core.auth.token_store import AuthSession

log = logging.getLogger(__name__)

BASE = "https://schalter.asvz.ch"
TN_API = f"{BASE}/tn-api/api"
DEFAULT_TIMEOUT = 8.0


class ApiError(RuntimeError):
    """Raised when the API returns an unexpected status."""


class ApiClient:
    """Thin wrapper around requests.Session that knows about ASVZ auth."""

    def __init__(self, session: AuthSession | None = None) -> None:
        self._http = requests.Session()
        if session is not None:
            self.attach(session)

    def attach(self, session: AuthSession) -> None:
        self._http.headers["Authorization"] = f"Bearer {session.bearer}"
        for name, value in session.cookies.items():
            self._http.cookies.set(name, value, domain=".asvz.ch")

    def get(self, path: str, **kwargs) -> requests.Response:
        return self._http.get(self._url(path), timeout=DEFAULT_TIMEOUT, **kwargs)

    def post(self, path: str, **kwargs) -> requests.Response:
        return self._http.post(self._url(path), timeout=DEFAULT_TIMEOUT, **kwargs)

    def delete(self, path: str, **kwargs) -> requests.Response:
        return self._http.delete(self._url(path), timeout=DEFAULT_TIMEOUT, **kwargs)

    def retry_on_401(self, func: Callable, *args, **kwargs) -> requests.Response:
        """Call func; log a warning on 401 and return the response."""
        response = func(*args, **kwargs)
        if response.status_code == 401:
            log.warning("401 from ASVZ API; caller should refresh and retry")
        return response

    @staticmethod
    def _url(path: str) -> str:
        if path.startswith("http"):
            return path
        if not path.startswith("/"):
            path = "/" + path
        return TN_API + path
