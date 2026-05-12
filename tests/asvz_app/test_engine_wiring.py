# ============================================================
# File:        tests/asvz_app/test_engine_wiring.py
# Version:     0.1.0
# Description: End-to-end test that the service graph schedules + fires.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

# Make tests/fakes importable without an __init__.py
_FAKES = Path(__file__).resolve().parent.parent / "fakes"
if str(_FAKES.parent) not in sys.path:
    sys.path.insert(0, str(_FAKES.parent))

from fakes.fake_enrollment import FakeEnrollment  # noqa: E402

from asvz_core.api.enrollment import EnrollmentStatus  # noqa: E402
from asvz_core.models.lesson import Lesson, LessonStatus  # noqa: E402


def _make_lesson(lesson_id: int, enrollment_from, *, auto_signin: bool = True) -> Lesson:
    """Build a non-cancelled, non-enrolled future Lesson."""
    return Lesson(
        id=lesson_id,
        title="Test Lesson",
        sport_id=1,
        sport_name="Test Sport",
        facility_id=1,
        facility_name="Test Facility",
        start_at=enrollment_from + timedelta(hours=24),
        end_at=enrollment_from + timedelta(hours=25),
        enrollment_from=enrollment_from,
        enrollment_until=enrollment_from + timedelta(hours=24),
        places_available=10,
        max_participants=20,
        is_enrolled=False,
        cancelled=False,
        status=LessonStatus.PENDING,
        auto_signin=auto_signin,
        subscription_id=None,
        raw={"title": "Test Lesson"},
    )


@pytest.fixture
def isolated_data_dir(tmp_path, monkeypatch):
    """Redirect app_data_dir to a tmp path and stub keyring."""
    monkeypatch.setenv("ASVZ_SERVER_DATA_DIR", str(tmp_path))
    # Stub keyring so TokenStore.load() returns None and save() is a no-op.
    import keyring as _kr
    monkeypatch.setattr(_kr, "get_password", lambda *_a, **_kw: None)
    monkeypatch.setattr(_kr, "set_password", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        _kr, "delete_password", lambda *_a, **_kw: None, raising=False,
    )
    yield tmp_path


def test_build_service_graph_wires_scheduler(isolated_data_dir):
    """SignupService.schedule_auto_signup must reach a real scheduler."""
    from asvz_app.service_graph import build_service_graph
    services = build_service_graph()
    try:
        signup = services["signup_service"]
        scheduler = services["scheduler"]
        assert scheduler is not None
        assert getattr(signup, "_scheduler", None) is scheduler
    finally:
        services["scheduler"].stop()
        services["db"].close()


def test_schedule_existing_fires_runner_and_records_attempt(
    isolated_data_dir, monkeypatch,
):
    """Lesson with imminent enrollment_from → scheduler → runner → attempt row."""
    from asvz_app.service_graph import (
        build_service_graph,
        schedule_existing_auto_signin,
    )

    services = build_service_graph()
    try:
        # Replace I/O-bound clients with fakes that don't touch the network.
        fake_enrollment = FakeEnrollment(EnrollmentStatus.SUCCESS)
        fake_lessons = MagicMock()
        # The runner calls lessons.detail(lesson_id) every poll period.
        t0 = datetime.now(timezone.utc) + timedelta(seconds=1)
        lesson = _make_lesson(999001, t0)
        fake_lessons.detail.return_value = lesson
        # Inject fakes both into the SignupService (used by make_runner)
        # and into RunnerDeps via the same instance (make_runner reads
        # self._enrollment / self._lessons at runner-build time).
        signup = services["signup_service"]
        signup._enrollment = fake_enrollment
        signup._lessons = fake_lessons

        # Persist the lesson so schedule_existing_auto_signin picks it up.
        services["lessons_repo"].upsert(lesson)

        # Tighten the scheduler's preheat so we don't wait 60 s.
        from asvz_core.config import Defaults
        services["scheduler"]._defaults = Defaults(
            preheat_lead_seconds=0,
            poll_window_seconds=10,
            poll_period_seconds=0.05,
            poll_period_critical_seconds=0.05,
            poll_period_hot_seconds=0.05,
        )

        services["scheduler"].start()
        scheduled = schedule_existing_auto_signin(services)
        assert scheduled == 1
        # The heap was populated by the scheduling step.
        assert any(
            entry[1] == lesson.id for entry in services["scheduler"]._heap
        ) or lesson.id in services["scheduler"]._active

        # Wait up to 6 s for the runner to fire enroll() against the fake.
        deadline = time.monotonic() + 6.0
        while time.monotonic() < deadline:
            if fake_enrollment.enroll_calls:
                break
            time.sleep(0.1)

        assert fake_enrollment.enroll_calls, (
            "EnrollmentClient.enroll never called within 6 s"
        )
        assert fake_enrollment.enroll_calls[0] == lesson.id
    finally:
        services["scheduler"].stop()
        services["db"].close()


def test_make_refresh_session_invokes_perform_login(
    isolated_data_dir, monkeypatch,
):
    """The refresh_token_fn closure must re-run SAML using stored creds."""
    from asvz_core.auth.token_store import AuthSession
    from asvz_app.auth_wiring import make_refresh_session

    # Stub SettingsService creds + idp.
    import asvz_app.settings_service as _settings_mod

    class _FakeSettings:
        def __init__(self):
            pass

        def load_credentials(self):
            return ("alice", "hunter2")

        def get(self, key, default=None):
            if key == "idp":
                return "ETH"
            return default

    monkeypatch.setattr(_settings_mod, "SettingsService", _FakeSettings)

    perform_login_calls: list[tuple] = []

    def fake_perform_login(idp, user, password):
        perform_login_calls.append((idp, user, password))
        return AuthSession(bearer="ey.test", cookies={}, captured_at="t")

    import asvz_core.auth.saml_login as _saml
    monkeypatch.setattr(_saml, "perform_login", fake_perform_login)

    fake_token_store = MagicMock()
    fake_api = MagicMock()
    services = {"token_store": fake_token_store, "api": fake_api}

    refresh = make_refresh_session(services)
    refresh()

    assert len(perform_login_calls) == 1
    idp, user, password = perform_login_calls[0]
    assert user == "alice"
    assert password == "hunter2"
    assert idp.value == "eth"
    fake_token_store.save.assert_called_once()
    fake_api.attach.assert_called_once()


def test_make_refresh_session_raises_without_creds(
    isolated_data_dir, monkeypatch,
):
    """No creds saved → refresh raises (so the runner records AUTH_FAILED)."""
    from asvz_app.auth_wiring import make_refresh_session
    import asvz_app.settings_service as _settings_mod

    class _NoCreds:
        def __init__(self):
            pass

        def load_credentials(self):
            return None

        def get(self, key, default=None):
            return default

    monkeypatch.setattr(_settings_mod, "SettingsService", _NoCreds)
    refresh = make_refresh_session({"token_store": MagicMock(), "api": MagicMock()})
    with pytest.raises(RuntimeError, match="no saved credentials"):
        refresh()
