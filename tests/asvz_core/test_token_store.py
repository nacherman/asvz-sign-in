# ============================================================
# File:        tests/asvz_core/test_token_store.py
# Version:     0.1.0
# Description: Unit tests for auth session storage via keyring.
# Author:      Nils Achermann
# ============================================================

from datetime import datetime
from datetime import timedelta

from asvz_core.auth.token_store import AuthSession
from asvz_core.auth.token_store import TokenStore


def test_auth_session_is_fresh():
    """Test freshness checking on AuthSession."""
    now = datetime.utcnow().isoformat()
    session = AuthSession(bearer="test_token", captured_at=now)
    assert session.is_fresh(max_age_seconds=3600)


def test_auth_session_is_stale():
    """Test that old sessions are not fresh."""
    old_time = (datetime.utcnow() - timedelta(hours=2)).isoformat()
    session = AuthSession(bearer="test_token", captured_at=old_time)
    assert not session.is_fresh(max_age_seconds=3600)


def test_auth_session_no_timestamp_not_fresh():
    """Test that session with no timestamp is not fresh."""
    session = AuthSession(bearer="test_token", captured_at="")
    assert not session.is_fresh()


def test_auth_session_invalid_timestamp_not_fresh():
    """Test that invalid ISO string is not fresh."""
    session = AuthSession(bearer="test_token", captured_at="not-a-date")
    assert not session.is_fresh()


def test_token_store_serialization():
    """Test that TokenStore can round-trip AuthSession to JSON."""
    session = AuthSession(
        bearer="eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9",
        cookies={"session_id": "abc123"},
        captured_at=datetime.utcnow().isoformat(),
    )
    store = TokenStore()

    # Save
    store.save(session)

    # Load
    loaded = store.load()
    assert loaded is not None
    assert loaded.bearer == session.bearer
    assert loaded.cookies == session.cookies
    assert loaded.captured_at == session.captured_at
