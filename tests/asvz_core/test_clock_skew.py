# ============================================================
# File:        tests/asvz_core/test_clock_skew.py
# Version:     0.1.0
# Description: Unit tests for measure_skew_seconds.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from unittest.mock import MagicMock, patch

import pytest

from asvz_core.api.client import ApiClient
from asvz_core.scheduler.clock import (
    measure_skew_seconds,
    measure_skew_seconds_precise,
)


def _resp_with_date(server_dt: datetime) -> MagicMock:
    r = MagicMock()
    r.headers = {"Date": format_datetime(server_dt.astimezone(timezone.utc), usegmt=True)}
    return r


@pytest.fixture
def fake_api():
    api = MagicMock(spec=ApiClient)
    return api


def test_skew_zero_when_server_matches_local(fake_api):
    """Server clock = local clock -> skew ~0."""
    api_responses = []
    def get(_path):
        now = datetime.now(timezone.utc)
        api_responses.append(now)
        return _resp_with_date(now)
    fake_api.get.side_effect = get
    with patch("asvz_core.scheduler.clock.time.sleep"):
        skew = measure_skew_seconds(fake_api, "/probe", samples=3, spacing_seconds=0)
    assert abs(skew) < 1.5  # 1-second resolution + jitter


def test_skew_positive_when_server_ahead(fake_api):
    """Server clock 5s ahead of local -> skew ~+5s."""
    def get(_path):
        return _resp_with_date(datetime.now(timezone.utc) + timedelta(seconds=5))
    fake_api.get.side_effect = get
    with patch("asvz_core.scheduler.clock.time.sleep"):
        skew = measure_skew_seconds(fake_api, "/probe", samples=3, spacing_seconds=0)
    assert 4.0 < skew < 6.0


def test_skew_zero_when_no_date_header(fake_api):
    """Probes without Date header -> 0.0 (no usable samples)."""
    r = MagicMock()
    r.headers = {}
    fake_api.get.return_value = r
    with patch("asvz_core.scheduler.clock.time.sleep"):
        skew = measure_skew_seconds(fake_api, "/probe", samples=3, spacing_seconds=0)
    assert skew == 0.0


def test_skew_zero_when_all_probes_raise(fake_api):
    """Probes that raise -> caught + ignored; 0.0 if none succeed."""
    fake_api.get.side_effect = ConnectionError("boom")
    with patch("asvz_core.scheduler.clock.time.sleep"):
        skew = measure_skew_seconds(fake_api, "/probe", samples=3, spacing_seconds=0)
    assert skew == 0.0


def test_skew_uses_median_not_mean(fake_api):
    """One outlier sample shouldn't pull the estimate; median is robust."""
    delays = iter([0, 0, 30])  # third sample is a 30s outlier
    def get(_path):
        offset = next(delays)
        return _resp_with_date(datetime.now(timezone.utc) + timedelta(seconds=offset))
    fake_api.get.side_effect = get
    with patch("asvz_core.scheduler.clock.time.sleep"):
        skew = measure_skew_seconds(fake_api, "/probe", samples=3, spacing_seconds=0)
    # Mean would be ~10; median must be ~0.
    assert abs(skew) < 1.5


def test_skew_zero_samples(fake_api):
    """samples<1 -> no probes, skew 0."""
    with patch("asvz_core.scheduler.clock.time.sleep"):
        skew = measure_skew_seconds(fake_api, "/probe", samples=0, spacing_seconds=0)
    assert skew == 0.0
    fake_api.get.assert_not_called()


# ---- precise (transition-edge) estimator -----------------------------------


def _resp_at_local(local_unix: float, server_unix: float):
    """Response whose Date header reflects floor(server_unix) seconds."""
    server_dt = datetime.fromtimestamp(int(server_unix), tz=timezone.utc)
    return _resp_with_date(server_dt)


def test_precise_falls_back_when_no_transition(fake_api):
    """All samples within the same server second -> fall back to simple median."""
    # All probes happen at t=0, server says t=10s (always the same second).
    server_t = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(seconds=10)

    def get(_path):
        return _resp_with_date(server_t)

    fake_api.get.side_effect = get
    with patch("asvz_core.scheduler.clock.time.sleep"):
        skew = measure_skew_seconds_precise(
            fake_api, "/probe", samples=3, spacing_seconds=0.4
        )
    # Skew should still be ~10s (within ±2s due to second-resolution noise).
    assert 8.0 < skew < 12.0


def test_precise_detects_transition(monkeypatch):
    """Simulate a server-second transition between samples; verify
    transition midpoint gives sub-second skew."""
    # Server starts at 100.000s server-time, local starts at 0.000s.
    # True skew = +100.000 s (server is 100s ahead of local).
    # Local samples at t=0.0, 0.4, 0.8, 1.2, 1.6 (5 samples, 400ms spacing).
    # Server-time at those locals: 100.0, 100.4, 100.8, 101.2, 101.6.
    # Date headers (integer seconds): 100, 100, 100, 101, 101.
    # Transition between sample 3 (local=0.8, srv=100) and sample 4 (local=1.2, srv=101).
    # Midpoint local = 1.0; the estimator says server-second 101 == local 1.0,
    # so skew = 101 - 1.0 = +100.0 s. Excellent.

    server_seconds = [100, 100, 100, 101, 101]
    local_times = [0.0, 0.4, 0.8, 1.2, 1.6]
    idx = {"i": 0}

    fake_api = MagicMock(spec=ApiClient)

    def fake_now(tz=None):
        return datetime.fromtimestamp(local_times[idx["i"]], tz=timezone.utc)

    def fake_get(_path):
        srv_dt = datetime.fromtimestamp(server_seconds[idx["i"]], tz=timezone.utc)
        idx["i"] += 1
        r = MagicMock()
        r.headers = {"Date": format_datetime(srv_dt, usegmt=True)}
        return r

    fake_api.get.side_effect = fake_get

    monkeypatch.setattr("asvz_core.scheduler.clock.datetime", _FakeDatetime(fake_now))
    with patch("asvz_core.scheduler.clock.time.sleep"):
        skew = measure_skew_seconds_precise(
            fake_api, "/probe", samples=5, spacing_seconds=0.4
        )
    # Expected: ~+100.0 s, well within ±0.5 s precision.
    assert abs(skew - 100.0) < 0.5


def test_precise_clamps_spacing_below_floor(fake_api):
    """Caller passing spacing < 0.4 s must be clamped up; never trip rate limit."""
    server_t = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(seconds=10)
    fake_api.get.return_value = _resp_with_date(server_t)
    sleeps: list[float] = []
    with patch("asvz_core.scheduler.clock.time.sleep", side_effect=sleeps.append):
        measure_skew_seconds_precise(
            fake_api, "/probe", samples=3, spacing_seconds=0.01,
        )
    # Each between-sample sleep should have been clamped to >= 0.4s.
    for s in sleeps:
        assert s >= 0.4


class _FakeDatetime:
    """Helper that lets us inject a controllable `now()` while preserving
    all other datetime.* attributes."""
    def __init__(self, now_fn):
        self._now = now_fn

    def now(self, tz=None):
        return self._now(tz)

    def __getattr__(self, name):
        from datetime import datetime as _dt
        return getattr(_dt, name)
