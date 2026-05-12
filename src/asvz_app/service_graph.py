# ============================================================
# File:        src/asvz_app/service_graph.py
# Version:     0.4.0
# Description: Builds the asvz_core service graph and schedules auto-signin.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
import subprocess
import sys
from datetime import datetime, timezone
from typing import Callable

from asvz_core.scheduler.clock import measure_skew_seconds_precise

log = logging.getLogger(__name__)


def _linux_ntp_is_healthy() -> bool:
    """True iff timedatectl reports a synchronized clock AND active NTP.

    Only meaningful on Linux. Returns False on any other platform or
    when timedatectl is missing/errors. Conservative by design: a
    single ambiguous line means we fall back to a noisier estimator.

    NTP-truth beats the Date-header estimator on a disciplined Linux
    host (±2 ms vs ±400 ms).
    """
    if not sys.platform.startswith("linux"):
        return False
    try:
        proc = subprocess.run(
            ["timedatectl", "status"],
            capture_output=True, text=True, timeout=3,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return False
    if proc.returncode != 0:
        return False
    text = proc.stdout
    synced = "System clock synchronized: yes" in text
    active = "NTP service: active" in text
    return synced and active


def _ntp_direct_skew() -> float | None:
    """Query an NTP server directly and return the server-vs-local skew.

    Sign convention matches the SignupRunner: a positive return means
    server is ahead of local. ``ntp_check.clock_skew_seconds`` returns
    ``local_unix - server_unix`` (local-ahead positive), so we negate
    to match.

    Why this exists: the HTTP-`Date` estimator has 1-second header
    resolution and is jitter-bound (±200–400 ms on flaky networks).
    A real NTP query is accurate to ~±10 ms. On Windows the system
    w32tm offset is reported as +200 ms vs time.windows.com — the
    laptop's local clock is genuinely drifted, and the HTTP-`Date`
    estimator amplifies that into wrong skew estimates. Direct NTP
    sidesteps the whole probe.

    Returns ``None`` on any failure so the caller falls back to the
    HTTP-`Date` estimator (still better than no correction).
    """
    try:
        from asvz_core.utils.ntp_check import clock_skew_seconds
    except ImportError:
        return None
    try:
        local_minus_server = clock_skew_seconds(timeout=2.0)
    except Exception:  # ntplib raises NTPException + various socket errors
        log.warning("ntp_direct_skew: NTP query failed", exc_info=True)
        return None
    skew = -float(local_minus_server)  # flip sign to runner convention
    log.info("skew_provider: NTP direct skew=%+.3fs (vs local clock)", skew)
    return skew


def make_skew_provider(api, lessons_repo) -> Callable[[], float]:
    """Return a no-arg callable that measures server-vs-local skew.

    Strategy:

    1. **Linux + healthy local NTP** → return ``0.0``. The kernel
       clock is already disciplined to UTC (≤ ±2 ms); ASVZ is on
       ETHZ's NTP infra; total skew is ≤ ±12 ms — far tighter than
       anything we can measure remotely.

    2. **Otherwise → direct NTP query** (``ntp_check.clock_skew_seconds``).
       Accurate to ~±10 ms regardless of the OS's clock drift. On
       Windows this replaces the HTTP-Date estimator which was noisy
       enough (±200-400 ms) to *overcompensate* and add hundreds of
       milliseconds of false delay. Note that this fix doesn't change
       cold-TLS HTTPS RTT (~500 ms from a laptop) — only a server-side
       deployment fixes that.

    3. **NTP unreachable → HTTP-Date transition-edge estimator**. Last
       resort. Picks the soonest future non-cancelled lesson and
       probes ``/Lessons/<id>`` 6× at 0.4 s spacing. Returns ``0.0``
       if no probe target or any error.
    """

    def _provider() -> float:
        if _linux_ntp_is_healthy():
            log.info("skew_provider: linux+NTP synced; trusting kernel clock (skew=0.0)")
            return 0.0
        skew = _ntp_direct_skew()
        if skew is not None:
            return skew
        try:
            lessons = list(lessons_repo.list_all())
        except Exception:
            log.exception("skew_provider: list_all failed")
            return 0.0
        now = datetime.now(timezone.utc)
        future = [
            lsn for lsn in lessons
            if not getattr(lsn, "cancelled", False)
            and getattr(lsn, "start_at", None) is not None
            and lsn.start_at > now
        ]
        if not future:
            log.debug("skew_provider: no future lesson available; skew=0.0")
            return 0.0
        future.sort(key=lambda lsn: lsn.start_at)
        probe = f"/Lessons/{future[0].id}"
        try:
            return float(measure_skew_seconds_precise(
                api, probe, samples=6, spacing_seconds=0.4,
            ))
        except Exception:
            log.exception("skew_provider: measure_skew_seconds_precise failed")
            return 0.0

    return _provider


def build_service_graph(controller=None) -> dict:
    """Construct the full asvz_core service graph for all-in-one mode.

    Wires the SignupScheduler, SignupService (with a real refresh_token_fn
    closure that re-runs SAML on demand) and the subscription/sync services.
    The scheduler is created but not started; callers are responsible for
    `services['scheduler'].start()`.

    When ``controller`` is provided, the scheduler's ``on_finished``
    callback is wired to ``controller.notify_signup_finished`` so any
    completed signup attempt fans out through the ``signup_finished``
    Qt signal (and ultimately into an in-app InfoBar).
    """
    from asvz_core.api.client import ApiClient
    from asvz_core.api.enrollment import EnrollmentClient
    from asvz_core.api.lessons import LessonsClient
    from asvz_core.auth.token_store import TokenStore
    from asvz_core.scheduler.engine import SignupScheduler
    from asvz_core.services.signup_service import SignupService
    from asvz_core.services.subscription_service import SubscriptionService
    from asvz_core.services.sync_service import SyncService
    from asvz_core.storage.db import Database
    from asvz_core.storage.repos.attempts_repo import AttemptsRepo
    from asvz_core.storage.repos.lessons_repo import LessonsRepo
    from asvz_core.storage.repos.subscriptions_repo import SubscriptionsRepo

    from asvz_app.auth_wiring import make_refresh_session

    db = Database()
    subscriptions_repo = SubscriptionsRepo(db)
    lessons_repo = LessonsRepo(db)
    attempts_repo = AttemptsRepo(db)
    token_store = TokenStore()
    api = ApiClient()
    cached = token_store.load()
    if cached is not None and cached.is_fresh():
        api.attach(cached)
    lessons_client = LessonsClient(api)
    enrollment_client = EnrollmentClient(api)
    services: dict = {
        "db": db, "api": api, "token_store": token_store,
        "lessons_client": lessons_client, "enrollment_client": enrollment_client,
    }
    refresh_fn = make_refresh_session(services)
    skew_provider = make_skew_provider(api, lessons_repo)
    signup_service = SignupService(
        lessons_client=lessons_client,
        enrollment_client=enrollment_client,
        refresh_token_fn=refresh_fn,
        attempts_repo=attempts_repo,
        skew_provider=skew_provider,
        lessons_repo=lessons_repo,
    )
    # SignupScheduler needs signup_service.make_runner; close the cycle by
    # assigning the scheduler back onto the service after construction.
    on_finished = None
    if controller is not None:
        on_finished = controller.notify_signup_finished
    scheduler = SignupScheduler(
        runner_factory=signup_service.make_runner,
        on_finished=on_finished,
    )
    signup_service._scheduler = scheduler
    subscription_service = SubscriptionService(
        lessons_client, subscriptions_repo, lessons_repo
    )
    sync_service = SyncService(lessons_client, subscriptions_repo, lessons_repo)
    services.update({
        "subscriptions_repo": subscriptions_repo, "lessons_repo": lessons_repo,
        "attempts_repo": attempts_repo, "signup_service": signup_service,
        "scheduler": scheduler,
        "subscription_service": subscription_service, "sync_service": sync_service,
    })
    return services


def schedule_existing_auto_signin(services: dict) -> int:
    """Iterate persisted lessons and schedule any future auto-signin ones.

    Returns the count of lessons scheduled. Safe to call after
    `build_service_graph()` and `scheduler.start()`. Skips lessons that
    are already enrolled, cancelled, or whose enrollment_from is past.
    """
    lessons_repo = services["lessons_repo"]
    signup_service = services["signup_service"]
    now = datetime.now(timezone.utc)
    scheduled = 0
    for lesson in lessons_repo.list_all():
        if not lesson.auto_signin or lesson.is_enrolled or lesson.cancelled:
            continue
        if lesson.enrollment_from <= now:
            continue
        signup_service.schedule_auto_signup(lesson.id, lesson.enrollment_from)
        scheduled += 1
    log.info("scheduled %d existing auto_signin lessons", scheduled)
    return scheduled
