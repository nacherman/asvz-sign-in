# ============================================================
# File:        tests/asvz_app/test_skew_wiring.py
# Version:     0.1.0
# Description: build_service_graph wires a skew_provider on SignupService.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

# Reuse the engine_wiring fixture by importing it cleanly.
_FAKES = Path(__file__).resolve().parent.parent / "fakes"
if str(_FAKES.parent) not in sys.path:
    sys.path.insert(0, str(_FAKES.parent))


@pytest.fixture
def isolated_data_dir(tmp_path, monkeypatch):
    """Redirect app_data_dir to a tmp path and stub keyring."""
    monkeypatch.setenv("ASVZ_SERVER_DATA_DIR", str(tmp_path))
    import keyring as _kr
    monkeypatch.setattr(_kr, "get_password", lambda *_a, **_kw: None)
    monkeypatch.setattr(_kr, "set_password", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        _kr, "delete_password", lambda *_a, **_kw: None, raising=False,
    )
    yield tmp_path


def test_service_graph_wires_skew_provider(isolated_data_dir):
    """SignupService built by the graph must carry a callable skew_provider."""
    from asvz_app.service_graph import build_service_graph
    services = build_service_graph()
    try:
        signup = services["signup_service"]
        provider = getattr(signup, "_skew_provider", None)
        assert provider is not None, "build_service_graph did not wire skew_provider"
        assert callable(provider)
        # With an empty lessons_repo, provider must still return a numeric value.
        skew = provider()
        assert isinstance(skew, float)
    finally:
        services["scheduler"].stop()
        services["db"].close()


@pytest.fixture
def force_date_probe(monkeypatch):
    """Force the Date-header path so the per-lesson tests are deterministic."""
    import asvz_app.service_graph as sg
    monkeypatch.setattr(sg, "_linux_ntp_is_healthy", lambda: False)
    monkeypatch.setattr(sg, "_ntp_direct_skew", lambda: None)
    yield


def test_make_skew_provider_returns_zero_without_lessons(
    isolated_data_dir, force_date_probe,
):
    """No persisted lessons → provider must NOT call the api; returns 0.0."""
    from asvz_app.service_graph import make_skew_provider
    api = MagicMock()
    lessons_repo = MagicMock()
    lessons_repo.list_all.return_value = []
    provider = make_skew_provider(api, lessons_repo)
    assert provider() == 0.0
    api.get.assert_not_called()


def test_make_skew_provider_uses_future_lesson_as_probe(
    isolated_data_dir, monkeypatch, force_date_probe,
):
    """When a future lesson exists, probe path is /Lessons/<id> and skew flows."""
    from asvz_app.service_graph import make_skew_provider
    api = MagicMock()

    future = datetime.now(timezone.utc) + timedelta(days=1)
    lesson = MagicMock()
    lesson.id = 731793
    lesson.start_at = future
    lesson.cancelled = False
    lessons_repo = MagicMock()
    lessons_repo.list_all.return_value = [lesson]

    calls: list[tuple] = []

    def fake_measure(api_, probe_path, samples=6, spacing_seconds=0.4):
        calls.append((probe_path, samples, spacing_seconds))
        return 0.42

    import asvz_app.service_graph as sg
    monkeypatch.setattr(sg, "measure_skew_seconds_precise", fake_measure)

    provider = make_skew_provider(api, lessons_repo)
    skew = provider()
    assert skew == 0.42
    assert calls == [("/Lessons/731793", 6, 0.4)]


def test_make_skew_provider_skips_cancelled_and_past_lessons(
    isolated_data_dir, monkeypatch, force_date_probe,
):
    """Cancelled or already-past lessons must not be used as probes."""
    from asvz_app.service_graph import make_skew_provider
    api = MagicMock()

    past = datetime.now(timezone.utc) - timedelta(days=1)
    future = datetime.now(timezone.utc) + timedelta(days=1)
    past_lesson = MagicMock(id=1, start_at=past, cancelled=False)
    cancelled_lesson = MagicMock(id=2, start_at=future, cancelled=True)
    good_lesson = MagicMock(id=3, start_at=future, cancelled=False)
    lessons_repo = MagicMock()
    lessons_repo.list_all.return_value = [past_lesson, cancelled_lesson, good_lesson]

    seen: list[str] = []

    def fake_measure(api_, probe_path, **_kw):
        seen.append(probe_path)
        return 0.0

    import asvz_app.service_graph as sg
    monkeypatch.setattr(sg, "measure_skew_seconds_precise", fake_measure)

    provider = make_skew_provider(api, lessons_repo)
    provider()
    assert seen == ["/Lessons/3"]


# ---- NTP-trust gate (added 2026-05-11) -------------------------------------


def test_make_skew_provider_returns_zero_when_linux_ntp_healthy(
    isolated_data_dir, monkeypatch,
):
    """Linux + NTP synced + active → skip Date probe entirely, return 0.0."""
    from asvz_app.service_graph import make_skew_provider
    import asvz_app.service_graph as sg

    monkeypatch.setattr(sg, "_linux_ntp_is_healthy", lambda: True)
    probe_calls: list[tuple] = []
    def fake_measure(*a, **kw):
        probe_calls.append((a, kw))
        return 9.99
    monkeypatch.setattr(sg, "measure_skew_seconds_precise", fake_measure)

    api = MagicMock()
    lessons_repo = MagicMock()
    # Even if a future lesson exists, NTP-healthy short-circuits the path.
    future = datetime.now(timezone.utc) + timedelta(days=1)
    lesson = MagicMock(id=42, start_at=future, cancelled=False)
    lessons_repo.list_all.return_value = [lesson]

    provider = make_skew_provider(api, lessons_repo)
    assert provider() == 0.0
    assert probe_calls == [], "Date-header probe must not run when NTP is healthy"
    lessons_repo.list_all.assert_not_called()


def test_make_skew_provider_uses_ntp_direct_when_available(
    isolated_data_dir, monkeypatch,
):
    """Non-linux fallback path tries NTP direct first; uses its value."""
    from asvz_app.service_graph import make_skew_provider
    import asvz_app.service_graph as sg

    monkeypatch.setattr(sg, "_linux_ntp_is_healthy", lambda: False)
    monkeypatch.setattr(sg, "_ntp_direct_skew", lambda: -0.215)
    probe_calls: list[tuple] = []
    def fake_measure(*a, **kw):
        probe_calls.append((a, kw))
        return 0.0
    monkeypatch.setattr(sg, "measure_skew_seconds_precise", fake_measure)

    api = MagicMock()
    lessons_repo = MagicMock()
    provider = make_skew_provider(api, lessons_repo)
    assert provider() == -0.215
    assert probe_calls == [], "Date-header probe must not run when NTP direct succeeds"
    lessons_repo.list_all.assert_not_called()


def test_ntp_direct_skew_returns_none_when_ntplib_fails(monkeypatch):
    """If ntplib raises, return None so caller falls through to Date probe."""
    import asvz_app.service_graph as sg

    def boom(*a, **kw):
        raise OSError("simulated NTP failure")
    import asvz_core.utils.ntp_check as ntp_check
    monkeypatch.setattr(ntp_check, "clock_skew_seconds", boom)
    assert sg._ntp_direct_skew() is None


def test_ntp_direct_skew_flips_sign(monkeypatch):
    """clock_skew_seconds returns local-ahead; provider must negate."""
    import asvz_app.service_graph as sg
    import asvz_core.utils.ntp_check as ntp_check
    monkeypatch.setattr(ntp_check, "clock_skew_seconds", lambda **kw: 0.200)
    # local-ahead +0.200 means server-behind by 0.200, runner-convention skew=-0.200.
    assert sg._ntp_direct_skew() == -0.200


def test_linux_ntp_is_healthy_non_linux(monkeypatch):
    """Non-linux platforms always return False (Date-probe fallback)."""
    import asvz_app.service_graph as sg
    monkeypatch.setattr(sg.sys, "platform", "win32")
    assert sg._linux_ntp_is_healthy() is False


def test_linux_ntp_is_healthy_synced_and_active(monkeypatch):
    """Linux + both green markers → True."""
    import asvz_app.service_graph as sg
    monkeypatch.setattr(sg.sys, "platform", "linux")
    class _P:
        returncode = 0
        stdout = (
            "               Local time: Mon 2026-05-11 09:42:01 CEST\n"
            "System clock synchronized: yes\n"
            "              NTP service: active\n"
        )
    monkeypatch.setattr(sg.subprocess, "run", lambda *a, **kw: _P())
    assert sg._linux_ntp_is_healthy() is True


def test_linux_ntp_is_healthy_unsynced(monkeypatch):
    """Linux + NTP not synchronized → False."""
    import asvz_app.service_graph as sg
    monkeypatch.setattr(sg.sys, "platform", "linux")
    class _P:
        returncode = 0
        stdout = (
            "System clock synchronized: no\n"
            "              NTP service: active\n"
        )
    monkeypatch.setattr(sg.subprocess, "run", lambda *a, **kw: _P())
    assert sg._linux_ntp_is_healthy() is False


def test_linux_ntp_is_healthy_no_timedatectl(monkeypatch):
    """Missing timedatectl binary → False (conservative)."""
    import asvz_app.service_graph as sg
    monkeypatch.setattr(sg.sys, "platform", "linux")
    def _raise(*a, **kw):
        raise FileNotFoundError("timedatectl")
    monkeypatch.setattr(sg.subprocess, "run", _raise)
    assert sg._linux_ntp_is_healthy() is False
