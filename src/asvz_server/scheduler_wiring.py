# ============================================================
# File:        src/asvz_server/scheduler_wiring.py
# Version:     0.1.0
# Description: Server-side SignupScheduler — fire-at-T0 for auto_signin lessons.
# Author:      Nils Achermann
# ============================================================

"""Wires `asvz_core.scheduler.SignupScheduler` into the Flask server.

The scheduler holds an in-memory heap of pending lessons keyed by
``enrollment_from``. When a job's fire window opens (`T0 - preheat_lead`),
the scheduler calls the runner factory; the factory returns a wrapper
that runs SAML against the user's stored credentials, builds an
authenticated `SignupRunner`, and delegates to it.

State recovery: the heap is rebuilt on app startup by scanning the
`lessons` table for rows with ``auto_signin=1``, ``is_enrolled=0``,
``cancelled=0``, and ``enrollment_from > now``. Each surviving row gets
re-scheduled. This means a systemd restart loses no work.

Concurrency: a single SignupScheduler instance is created per Flask app
and shared across blueprints via ``app.config["SCHEDULER"]``. The
scheduler caps concurrent runners via ``Defaults.max_concurrent_runners``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from asvz_core.api.client import ApiClient
from asvz_core.api.enrollment import EnrollmentClient
from asvz_core.api.lessons import LessonsClient
from asvz_core.auth.idp_resolver import IdP
from asvz_core.auth.saml_login import perform_login
from asvz_core.config import Defaults
from asvz_core.models.attempt import Attempt, AttemptOutcome
from asvz_core.scheduler.engine import SignupScheduler
from asvz_core.scheduler.worker import RunnerDeps, SignupOutcome, SignupRunner
from asvz_core.storage.db import Database
from asvz_core.storage.repos.attempts_repo import AttemptsRepo
from asvz_server.encryption import decrypt

log = logging.getLogger(__name__)


_IDP_MAP = {"ETH": IdP.ETH, "EDU_ID": IdP.EDU_ID, "ASVZ": IdP.ASVZ,
            "eth": IdP.ETH, "edu_id": IdP.EDU_ID, "asvz": IdP.ASVZ}


_OUTCOME_MAP: dict = {
    SignupOutcome.SUCCESS: AttemptOutcome.SUCCESS,
    SignupOutcome.FULL: AttemptOutcome.FULL,
    SignupOutcome.CLOSED: AttemptOutcome.CLOSED,
    SignupOutcome.CANCELLED: AttemptOutcome.CANCELLED,
    SignupOutcome.NOT_ELIGIBLE: AttemptOutcome.NOT_ELIGIBLE,
    SignupOutcome.TIMEOUT: AttemptOutcome.TIMEOUT,
    SignupOutcome.AUTH_FAILED: AttemptOutcome.AUTH_REFRESH_FAILED,
    SignupOutcome.ERROR: AttemptOutcome.HTTP_ERROR,
}


def _outcome_to_attempt(outcome) -> AttemptOutcome:
    return _OUTCOME_MAP.get(outcome, AttemptOutcome.HTTP_ERROR)


@dataclass
class _ServerScheduledRun:
    """Per-fire wrapper. Defers SAML to ``run()`` so the bearer is fresh.

    Bearers from ETH SAML typically live ~30 min. Auto-signin lessons can
    be scheduled days in advance, so capturing a bearer at scheduling
    time would expire by T0. We capture it at ``run()`` time, ~60s before
    T0 (the scheduler's ``preheat_lead_seconds`` default), giving SAML
    its ~15 s budget and still leaving 45 s for the inner runner's
    pre-warm + sleep + POST.
    """

    db: Database
    user_row: dict
    lesson_id: int
    t0_utc: datetime
    defaults: Defaults

    def run(self) -> SignupOutcome:
        username = self.user_row.get("asvz_username") or self.user_row.get("name")
        encrypted = self.user_row.get("encrypted_credentials")
        if not encrypted:
            log.error("lesson %s: user %s has no stored credentials",
                      self.lesson_id, username)
            return SignupOutcome.AUTH_FAILED
        try:
            password = decrypt(encrypted)
        except Exception:
            log.exception("lesson %s: decrypt failed for user %s",
                          self.lesson_id, username)
            return SignupOutcome.AUTH_FAILED
        idp_raw = self.user_row.get("idp") or "eth"
        idp = _IDP_MAP.get(idp_raw, IdP.ETH)

        log.info("lesson %s: running SAML for user=%s idp=%s",
                 self.lesson_id, username, idp.value)
        try:
            session = perform_login(idp, username, password)
        except Exception:
            log.exception("lesson %s: SAML failed", self.lesson_id)
            return SignupOutcome.AUTH_FAILED

        api = ApiClient(session=session)
        lessons = LessonsClient(api)
        enrollment = EnrollmentClient(api)
        deps = RunnerDeps(
            lessons=lessons,
            enrollment=enrollment,
            refresh_token=lambda: None,
            defaults=self.defaults,
            skew_seconds=0.0,  # NTP-disciplined Linux host; no probe needed
        )
        inner = SignupRunner(
            lesson_id=self.lesson_id, t0_utc=self.t0_utc, deps=deps,
        )
        outcome = inner.run()
        log.info("lesson %s: outcome=%s", self.lesson_id, outcome.value)

        # Record an attempt row so the desktop's Recent Attempts panel
        # has data to show. Maps SignupOutcome → AttemptOutcome.
        try:
            AttemptsRepo(self.db).append(Attempt(
                id=None,
                lesson_id=self.lesson_id,
                fired_at=datetime.now(timezone.utc),
                outcome=_outcome_to_attempt(outcome),
                http_status=None,
                response_excerpt="",
                duration_ms=0,
            ))
        except Exception:
            log.exception("could not append attempt row for lesson %s",
                          self.lesson_id)

        if outcome is SignupOutcome.SUCCESS:
            try:
                self.db.conn.execute(
                    "UPDATE lessons SET is_enrolled = 1, status = 'signed_up' "
                    "WHERE id = ?",
                    (self.lesson_id,),
                )
            except Exception:
                log.exception("could not mark lesson %s enrolled", self.lesson_id)
        elif outcome in (
            SignupOutcome.NOT_ELIGIBLE,
            SignupOutcome.CLOSED,
            SignupOutcome.CANCELLED,
        ):
            # Permanent rejection — disable auto_signin so a server
            # restart doesn't keep re-firing against ASVZ for a lesson
            # the user will never get into.
            try:
                self.db.conn.execute(
                    "UPDATE lessons SET auto_signin = 0, "
                    "status = ? WHERE id = ?",
                    (outcome.value, self.lesson_id),
                )
            except Exception:
                log.exception("could not disable auto_signin on lesson %s",
                              self.lesson_id)
        return outcome


def _lookup_user_for_lesson(db: Database, lesson_id: int) -> dict | None:
    """Return the user row that owns ``lesson_id``. Joins lessons → server_users.

    Used at fire time so we always see the current encrypted password
    (e.g. if the user rotated credentials between scheduling and T0).
    """
    row = db.conn.execute(
        "SELECT u.id, u.name, u.asvz_username, u.idp, u.encrypted_credentials "
        "FROM lessons l "
        "JOIN server_users u ON u.id = l.user_id "
        "WHERE l.id = ?",
        (lesson_id,),
    ).fetchone()
    if row is None:
        return None
    return {k: row[k] for k in row.keys()}


def build_scheduler(db: Database, defaults: Defaults | None = None) -> SignupScheduler:
    """Construct a SignupScheduler wired to the server's per-user data."""
    defaults = defaults or Defaults()

    def factory(lesson_id: int, t0: datetime):
        user_row = _lookup_user_for_lesson(db, lesson_id)
        if user_row is None:
            log.error("lesson %s: no owning user; refusing to schedule", lesson_id)
            raise RuntimeError(f"no user for lesson {lesson_id}")
        return _ServerScheduledRun(
            db=db, user_row=user_row, lesson_id=lesson_id,
            t0_utc=t0, defaults=defaults,
        )

    scheduler = SignupScheduler(runner_factory=factory, defaults=defaults)
    return scheduler


def schedule_pending_lessons(db: Database, scheduler: SignupScheduler) -> int:
    """Scan the lessons table for fire-worthy rows; schedule each. Returns count.

    A row is fire-worthy when ``auto_signin = 1``, ``is_enrolled = 0``,
    ``cancelled = 0``, AND ``enrollment_until > now`` (so the window
    hasn't closed). We deliberately do **not** filter on
    ``enrollment_from > now`` — if T0 is in the past but enrollment is
    still open (e.g. server was offline at the original T0, or the user
    added a subscription mid-window), the SignupRunner will detect the
    past T0, skip its sleep, and fire immediately. That's the safe
    behaviour: never miss an open window.
    """
    now = datetime.now(timezone.utc)
    rows = db.conn.execute(
        "SELECT id, enrollment_from, enrollment_until FROM lessons "
        "WHERE auto_signin = 1 AND is_enrolled = 0 AND cancelled = 0"
    ).fetchall()
    scheduled = 0
    for row in rows:
        try:
            t0 = datetime.fromisoformat(row["enrollment_from"])
        except (TypeError, ValueError):
            log.warning("lesson %s: malformed enrollment_from %r",
                        row["id"], row["enrollment_from"])
            continue
        if t0.tzinfo is None:
            t0 = t0.replace(tzinfo=timezone.utc)

        # Past enrollment-window check
        until_raw = row["enrollment_until"]
        if until_raw:
            try:
                until = datetime.fromisoformat(until_raw)
                if until.tzinfo is None:
                    until = until.replace(tzinfo=timezone.utc)
                if until <= now:
                    log.debug("lesson %s: enrollment_until %s is past; skipping",
                              row["id"], until.isoformat())
                    continue
            except (TypeError, ValueError):
                pass

        scheduler.add(int(row["id"]), t0)
        scheduled += 1
        log.info("lesson %s armed (t0=%s, t0_in_past=%s)",
                 row["id"], t0.isoformat(), t0 <= now)
    log.info("schedule_pending_lessons: armed %d lessons", scheduled)
    return scheduled


def schedule_lesson(scheduler: SignupScheduler, lesson_id: int,
                    enrollment_from_iso: str) -> bool:
    """Schedule a single lesson by ID; returns True if armed.

    Past-T0 lessons are still armed (the runner handles them by firing
    immediately). The caller should pre-filter by ``enrollment_until``
    if a hard cutoff matters.
    """
    try:
        t0 = datetime.fromisoformat(enrollment_from_iso)
    except (TypeError, ValueError):
        return False
    if t0.tzinfo is None:
        t0 = t0.replace(tzinfo=timezone.utc)
    scheduler.add(int(lesson_id), t0)
    return True
