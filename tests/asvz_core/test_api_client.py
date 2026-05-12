# ============================================================
# File:        tests/asvz_core/test_api_client.py
# Version:     0.1.0
# Description: Unit tests for API client routing and auth attachment.
# Author:      Nils Achermann
# ============================================================

from unittest.mock import MagicMock
from unittest.mock import patch

from asvz_core.api.client import ApiClient
from asvz_core.auth.token_store import AuthSession


def test_api_client_url_construction():
    """Test that relative paths are routed to /tn-api/api."""
    client = ApiClient()
    url = client._url("/Lessons/123")
    assert url == "https://schalter.asvz.ch/tn-api/api/Lessons/123"


def test_api_client_url_full_http():
    """Test that full HTTP URLs are passed through."""
    client = ApiClient()
    url = client._url("https://example.com/path")
    assert url == "https://example.com/path"


def test_api_client_attach_bearer():
    """Test that attaching a session adds Authorization header."""
    session = AuthSession(bearer="test_token_123")
    client = ApiClient()
    client.attach(session)

    assert client._http.headers["Authorization"] == "Bearer test_token_123"


def test_api_client_attach_cookies():
    """Test that attaching a session adds cookies."""
    session = AuthSession(
        bearer="token",
        cookies={"session_id": "abc123", "other": "value"},
    )
    client = ApiClient()
    client.attach(session)

    # Cookies are set on the session
    assert "session_id" in client._http.cookies
    assert client._http.cookies.get("session_id") == "abc123"


def test_api_client_retry_on_401():
    """Test retry_on_401 logs warning on 401 and returns the response."""
    client = ApiClient()

    mock_func = MagicMock()
    mock_response = MagicMock()
    mock_response.status_code = 401
    mock_func.return_value = mock_response

    with patch("asvz_core.api.client.log") as mock_log:
        result = client.retry_on_401(mock_func, "arg1", kwarg="value")
        assert result == mock_response
        mock_log.warning.assert_called_once()
        mock_func.assert_called_once_with("arg1", kwarg="value")
