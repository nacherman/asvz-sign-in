# ============================================================
# File:        src/asvz_app/controller_runnables.py
# Version:     0.2.0
# Description: QRunnables used by AppController to do background work.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging

from PyQt6.QtCore import QRunnable

log = logging.getLogger(__name__)


class LoginRunnable(QRunnable):
    """Run _auth_login on a worker; emit auth_state_changed via controller."""

    def __init__(self, controller, idp: str, user: str, password: str) -> None:
        super().__init__()
        self._controller = controller
        self._idp = idp
        self._user = user
        self._password = password

    def run(self) -> None:
        ctrl = self._controller
        log.debug("login runnable: idp=%s user=%s start", self._idp, self._user)
        try:
            ctrl._auth_login(self._idp, self._user, self._password)
            ctrl.auth_state_changed.emit(True)
            log.debug("login runnable: success, auth_state_changed(True) emitted")
        except Exception as exc:
            log.exception("login failed")
            ctrl.auth_state_changed.emit(False)
            ctrl.log_message.emit("error", f"Login failed: {exc}")


class FetchRunnable(QRunnable):
    """Fetch one lesson detail; emit lesson_fetched or fetch_failed."""

    def __init__(self, controller, lesson_id: int) -> None:
        super().__init__()
        self._controller = controller
        self._lesson_id = lesson_id

    def run(self) -> None:
        ctrl = self._controller
        log.debug("fetch runnable: lesson_id=%s start", self._lesson_id)
        try:
            lesson = ctrl._lessons_client.detail(self._lesson_id)
        except Exception as exc:
            log.exception("fetch_lesson runnable failed")
            ctrl.fetch_failed.emit(f"Could not fetch lesson {self._lesson_id}: {exc}")
            return
        log.debug(
            "fetch runnable: lesson_id=%s OK title=%r sport=%r places=%s/%s",
            self._lesson_id, lesson.title, lesson.sport_name,
            lesson.places_available, lesson.max_participants,
        )
        ctrl.lesson_fetched.emit(lesson)


class SubscribeRunnable(QRunnable):
    """Run subscription_service.add_from_seed on a worker; emit signals.

    `add_from_seed` does paginated network IO (lessons.search) plus
    SQLite writes. Doing it on the UI thread freezes the window for
    seconds. The runnable executes on QThreadPool and emits the same
    Qt signals the synchronous path used to emit.
    """

    def __init__(self, controller, seed_id: int, filter_obj, timeframe_end,
                 auto_signin: bool) -> None:
        super().__init__()
        self._controller = controller
        self._seed_id = seed_id
        self._filter = filter_obj
        self._timeframe_end = timeframe_end
        self._auto = auto_signin

    def run(self) -> None:
        ctrl = self._controller
        log.debug(
            "subscribe runnable: seed=%s timeframe_end=%s auto=%s start",
            self._seed_id, self._timeframe_end, self._auto,
        )
        try:
            sub = ctrl._subscription_service.add_from_seed(
                self._seed_id, self._filter, self._timeframe_end,
                auto_signin=self._auto,
            )
        except Exception as exc:
            log.exception("add_subscription_from_link runnable failed")
            ctrl.log_message.emit("error", f"Add subscription failed: {exc}")
            return
        sub_id = getattr(sub, "id", 0) or 0
        if self._auto and sub_id and ctrl._lessons_repo is not None:
            try:
                ctrl._schedule_lessons_for_subscription(int(sub_id))
            except Exception:
                log.exception("scheduling matched lessons failed")
        ctrl.subscription_added.emit(int(sub_id))
        ctrl.lessons_changed.emit()


class SignupNowRunnable(QRunnable):
    """Run signup_service.sign_up_now on a worker; emit signup_finished."""

    def __init__(self, controller, lesson_id: int) -> None:
        super().__init__()
        self._controller = controller
        self._lesson_id = lesson_id

    def run(self) -> None:
        ctrl = self._controller
        log.debug("signup_now runnable: lesson_id=%s start", self._lesson_id)
        try:
            result = ctrl._signup_service.sign_up_now(self._lesson_id)
        except Exception as exc:
            log.exception("sign_up_now runnable failed")
            ctrl.signup_finished.emit(self._lesson_id, "error")
            ctrl.log_message.emit("error", f"Sign-up failed: {exc}")
            return
        outcome = (
            getattr(getattr(result, "status", None), "value", None)
            or str(result)
        )
        ctrl.signup_finished.emit(self._lesson_id, outcome)
        # SignupService already flipped is_enrolled in storage; refresh the UI.
        if outcome in ("success", "already_enrolled"):
            ctrl.lessons_changed.emit()
