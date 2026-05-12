# ============================================================
# File:        src/asvz_app/app_controller.py
# Version:     0.8.0
# Description: Bridges UI <-> asvz_core; emits Qt signals.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
import re
from datetime import date, datetime, timezone

from PyQt6.QtCore import QObject, QThreadPool, pyqtSignal, pyqtSlot

from asvz_core.matching.timeframe import parse_timeframe
from asvz_core.models.subscription import LessonFilter

from asvz_app.controller_runnables import (
    FetchRunnable, LoginRunnable, SignupNowRunnable, SubscribeRunnable,
)

log = logging.getLogger(__name__)

_LESSON_URL_RE = re.compile(r"lessons/(\d+)", re.IGNORECASE)


def _parse_lesson_url(url: str) -> int | None:
    """Extract a lesson id from an ASVZ schalter URL. Returns None on failure."""
    if not url:
        return None
    m = _LESSON_URL_RE.search(url)
    return int(m.group(1)) if m else None


def _parse_timeframe(text: str, today: date | None = None) -> date:
    """Wrap core parse_timeframe so the controller doesn't import deeply elsewhere."""
    return parse_timeframe(text, today=today)


class AppController(QObject):
    """Single point of contact between the UI and asvz_core."""

    lessons_changed = pyqtSignal()
    subscription_added = pyqtSignal(int)
    signup_finished = pyqtSignal(int, str)
    auth_state_changed = pyqtSignal(bool)
    lesson_fetched = pyqtSignal(object)  # Lesson | None
    fetch_failed = pyqtSignal(str)
    log_message = pyqtSignal(str, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._signup_service = None
        self._subscription_service = None
        self._lessons_repo = None
        self._lessons_client = None
        self._auth_login = None
        self._attempts_repo = None
        self.thread_pool = QThreadPool.globalInstance()

    def attach_services(self, signup, subscription, lessons_repo, auth_login,
                        lessons_client=None, attempts_repo=None):
        """Inject asvz_core services. Called from main.py once they exist."""
        self._signup_service = signup
        self._subscription_service = subscription
        self._lessons_repo = lessons_repo
        self._lessons_client = lessons_client
        self._auth_login = auth_login
        self._attempts_repo = attempts_repo
        log.debug(
            "services attached: signup=%s subscription=%s lessons_repo=%s "
            "lessons_client=%s auth_login=%s attempts_repo=%s",
            type(signup).__name__, type(subscription).__name__,
            type(lessons_repo).__name__, type(lessons_client).__name__,
            "callable" if callable(auth_login) else None,
            type(attempts_repo).__name__ if attempts_repo else None,
        )

    @pyqtSlot(str)
    def fetch_lesson(self, url: str) -> None:
        """Fetch lesson detail by URL; emit lesson_fetched on success."""
        log.debug("fetch_lesson url=%r", url)
        seed_id = _parse_lesson_url(url)
        if seed_id is None:
            log.warning("fetch_lesson: could not parse id from %r", url)
            self.fetch_failed.emit(f"Could not parse lesson id from URL: {url}")
            return
        if self._lessons_client is None:
            log.warning("fetch_lesson: lessons_client not wired")
            self.fetch_failed.emit("Lesson client not wired (call attach_services).")
            return
        runnable = FetchRunnable(self, seed_id)
        self.thread_pool.start(runnable)
        log.debug("fetch_lesson: dispatched runnable for id=%s", seed_id)

    @pyqtSlot(str, str, str)
    def login(self, idp: str, user: str, password: str) -> None:
        """Run the SAML login on a worker thread; emit auth_state_changed."""
        if self._auth_login is None:
            log.warning("auth_login not wired")
            self.auth_state_changed.emit(False)
            self.log_message.emit("error", "Login not wired")
            return
        runnable = LoginRunnable(self, idp, user, password)
        self.thread_pool.start(runnable)

    @pyqtSlot(str, str)
    @pyqtSlot(str, str, object, bool)
    def add_subscription_from_link(self, url: str, timeframe: str,
                                   filter_obj=None, auto_signin: bool = True) -> None:
        """Parse an ASVZ lesson link and add a subscription seeded from it.

        Validation runs synchronously on the UI thread, but the actual
        ``add_from_seed`` call (paginated network IO + SQLite writes)
        is dispatched to ``SubscribeRunnable`` so the GUI stays
        responsive. Result/error reaches the UI via the existing
        ``subscription_added`` / ``lessons_changed`` / ``log_message``
        signals.
        """
        if self._subscription_service is None:
            log.warning("subscription_service not wired")
            return
        seed_id = _parse_lesson_url(url)
        if seed_id is None:
            log.warning("could not parse lesson id from url: %s", url)
            self.log_message.emit("error", f"Bad lesson URL: {url}")
            return
        try:
            timeframe_end = _parse_timeframe(timeframe)
        except ValueError as exc:
            log.warning("bad timeframe %r: %s", timeframe, exc)
            self.log_message.emit("error", f"Bad timeframe: {timeframe}")
            return
        if filter_obj is None:
            filter_obj = LessonFilter()
        log.debug(
            "add_subscription_from_link: seed=%s timeframe_end=%s filter=%r auto=%s",
            seed_id, timeframe_end, filter_obj, auto_signin,
        )
        runnable = SubscribeRunnable(
            self, seed_id, filter_obj, timeframe_end, auto_signin,
        )
        self.thread_pool.start(runnable)

    def _schedule_lessons_for_subscription(self, subscription_id: int) -> int:
        """Schedule auto-signup for upcoming lessons newly matched to a sub."""
        if self._signup_service is None or self._lessons_repo is None:
            return 0
        now = datetime.now(timezone.utc)
        count = 0
        for lesson in self._lessons_repo.list_for_subscription(subscription_id):
            if not lesson.auto_signin or lesson.is_enrolled or lesson.cancelled:
                continue
            if lesson.enrollment_from <= now:
                continue
            try:
                self._signup_service.schedule_auto_signup(
                    lesson.id, lesson.enrollment_from,
                )
                count += 1
            except Exception:
                log.exception("schedule_auto_signup failed for lesson %s", lesson.id)
        log.info("scheduled %d lessons for subscription %s", count, subscription_id)
        return count

    @pyqtSlot(int)
    def sign_up_now(self, lesson_id: int) -> None:
        """Trigger a one-shot signup attempt on a worker; emit outcome."""
        if self._signup_service is None:
            log.warning("signup_service not wired")
            return
        runnable = SignupNowRunnable(self, lesson_id)
        self.thread_pool.start(runnable)

    @pyqtSlot(int)
    def cancel_signup(self, lesson_id: int) -> None:
        """Cancel an existing enrollment for lesson_id."""
        if self._signup_service is None:
            log.warning("signup_service not wired")
            return
        try:
            self._signup_service.cancel(lesson_id)
        except Exception as exc:
            log.exception("cancel_signup failed")
            self.log_message.emit("error", f"Cancel failed: {exc}")

    def list_all_lessons(self):
        """Public accessor: every persisted lesson row, sorted."""
        if self._lessons_repo is None:
            return []
        return self._lessons_repo.list_all()

    def list_lessons_between(self, start_iso: str, end_iso: str):
        """Public accessor: lessons in [start, end)."""
        if self._lessons_repo is None:
            return []
        return self._lessons_repo.list_between(start_iso, end_iso)

    def list_subscriptions(self):
        """Public accessor: every stored subscription."""
        if self._subscription_service is None:
            return []
        try:
            return self._subscription_service._subscriptions.list_all()
        except Exception:
            log.exception("list_subscriptions failed")
            return []

    def list_lessons_for_subscription(self, subscription_id: int):
        """Public accessor: lessons matched to one subscription."""
        if self._lessons_repo is None:
            return []
        return self._lessons_repo.list_for_subscription(subscription_id)

    def list_recent_attempts(self, limit: int = 20):
        """Public accessor: recent signup attempts (most recent first)."""
        if self._attempts_repo is None:
            return []
        try:
            return self._attempts_repo.recent(limit=limit)
        except Exception:
            log.exception("list_recent_attempts failed")
            return []

    def notify_signup_finished(self, lesson_id: int, outcome) -> None:
        """Emit ``signup_finished`` from any thread.

        Used by the SignupScheduler's ``on_finished`` callback (runs on
        a worker thread). PyQt's queued connection delivery makes this
        safe to call from a non-GUI thread; widgets receive the signal
        on the GUI thread. Accepts either a string outcome or a
        ``SignupOutcome`` enum and normalises to its ``.value``.

        On a SUCCESS outcome we also flip is_enrolled=True locally and
        emit lessons_changed so calendar chips repaint from green
        (auto-signin armed) to blue (enrolled). Without this the UI
        only catches up at the next 30-min sync.
        """
        value = getattr(outcome, "value", None) or str(outcome)
        try:
            self.signup_finished.emit(int(lesson_id), str(value))
        except Exception:
            log.exception(
                "notify_signup_finished: emit failed for lesson %s", lesson_id,
            )
        if str(value) == "success" and self._lessons_repo is not None:
            try:
                self._lessons_repo.mark_enrolled(int(lesson_id))
            except Exception:
                log.exception(
                    "mark_enrolled failed for lesson %s", lesson_id,
                )
            try:
                self.lessons_changed.emit()
            except Exception:
                log.exception("lessons_changed emit failed")

    @pyqtSlot(int)
    def delete_subscription(self, subscription_id: int) -> None:
        """Remove a subscription and cascade-delete its matched lessons.

        Local-mode: use the SubscriptionService which deletes from
        the subscriptions table; the lessons FK ``ON DELETE CASCADE``
        on ``subscription_id`` handles the lesson rows.
        """
        if self._subscription_service is None:
            log.warning("delete_subscription: subscription_service not wired")
            return
        try:
            self._subscription_service.remove(int(subscription_id))
        except Exception as exc:
            log.exception("delete_subscription failed for %s", subscription_id)
            self.log_message.emit("error", f"Delete failed: {exc}")
            return
        log.info("subscription %s deleted locally", subscription_id)
        self.lessons_changed.emit()

    @pyqtSlot(int)
    def delete_lesson(self, lesson_id: int) -> None:
        """Remove a lesson row from local storage and refresh the UI.

        Local-only: does NOT cancel an existing ASVZ enrollment. The
        user should explicitly hit Cancel first if they want to drop
        out of an enrolled lesson.
        """
        if self._lessons_repo is None:
            log.warning("delete_lesson: lessons_repo not wired")
            return
        try:
            self._lessons_repo.delete(int(lesson_id))
        except Exception as exc:
            log.exception("delete_lesson failed for %s", lesson_id)
            self.log_message.emit("error", f"Delete failed: {exc}")
            return
        log.info("lesson %s deleted from local storage", lesson_id)
        self.lessons_changed.emit()

    @pyqtSlot(int, bool)
    def set_auto_signin(self, lesson_id: int, enabled: bool) -> None:
        """Toggle the auto-signin flag on a stored lesson."""
        if self._lessons_repo is None:
            log.warning("lessons_repo not wired")
            return
        lesson = self._lessons_repo.get(lesson_id)
        if lesson is None:
            log.warning("set_auto_signin: lesson %s not found", lesson_id)
            return
        lesson.auto_signin = bool(enabled)
        self._lessons_repo.upsert(lesson)
        if enabled and self._signup_service is not None:
            now = datetime.now(timezone.utc)
            if (
                not lesson.is_enrolled
                and not lesson.cancelled
                and lesson.enrollment_from > now
            ):
                try:
                    self._signup_service.schedule_auto_signup(
                        lesson.id, lesson.enrollment_from,
                    )
                except Exception:
                    log.exception(
                        "schedule_auto_signup failed for lesson %s", lesson.id,
                    )
        self.lessons_changed.emit()
