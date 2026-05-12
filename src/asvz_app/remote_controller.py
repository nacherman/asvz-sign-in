# ============================================================
# File:        src/asvz_app/remote_controller.py
# Version:     0.4.0
# Description: AppController-shaped facade that talks HTTP to a server.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, time, timezone

import requests
from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal

from asvz_core.models.lesson import Lesson, LessonStatus
from asvz_core.models.subscription import LessonFilter, Subscription

log = logging.getLogger(__name__)

_LESSON_URL_RE = re.compile(r"lessons/(\d+)", re.IGNORECASE)
# The JSON API endpoint — the older /Lessons/{id} (no /tn-api/api/ prefix) is
# the **HTML page** which returns 406 Not Acceptable when asked for JSON.
_PUBLIC_DETAIL_URL = "https://schalter.asvz.ch/tn-api/api/Lessons/{lesson_id}"


def _server_dict_to_subscription(d: dict) -> Subscription | None:
    """Convert a /api/me/subscriptions row dict back into the Subscription
    model. The server stores ``filter`` as a JSON string, so we parse it
    here and rebuild the ``LessonFilter`` dataclass with proper types.
    """
    try:
        raw_filter = d.get("filter")
        if isinstance(raw_filter, str):
            raw_filter = json.loads(raw_filter)
        if not isinstance(raw_filter, dict):
            raw_filter = {}
        start_time_raw = raw_filter.get("start_time")
        start_time_val = time.fromisoformat(start_time_raw) if start_time_raw else None
        filt = LessonFilter(
            sport_id=raw_filter.get("sport_id"),
            sport_name=raw_filter.get("sport_name"),
            weekday=raw_filter.get("weekday"),
            start_time=start_time_val,
            facility_id=raw_filter.get("facility_id"),
            facility_name=raw_filter.get("facility_name"),
            instructor=raw_filter.get("instructor"),
            title_contains=raw_filter.get("title_contains"),
        )
        tf_end = d.get("timeframe_end")
        if isinstance(tf_end, str):
            tf_end_val = date.fromisoformat(tf_end[:10])
        else:
            tf_end_val = date.today()
        created = d.get("created_at")
        created_dt = (
            datetime.fromisoformat(created) if isinstance(created, str)
            else datetime.now(timezone.utc)
        )
        return Subscription(
            id=int(d["id"]),
            created_at=created_dt,
            seed_lesson_id=d.get("seed_lesson_id"),
            filter=filt,
            timeframe_end=tf_end_val,
            auto_signin=bool(d.get("auto_signin", True)),
        )
    except (KeyError, TypeError, ValueError):
        log.exception("could not parse server subscription dict: %r", d)
        return None


def _server_dict_to_lesson(d: dict) -> Lesson | None:
    """Convert a /api/me/lessons row dict (see routes/lessons.py:_row_to_lesson_dict)
    back into the desktop's Lesson model. Returns None on parse failure.
    """
    try:
        return Lesson(
            id=int(d["id"]),
            title=d.get("title", "") or "",
            sport_id=d.get("sport_id"),
            sport_name=d.get("sport_name", "") or "",
            facility_id=d.get("facility_id"),
            facility_name=d.get("facility_name", "") or "",
            start_at=datetime.fromisoformat(d["start_at"]),
            end_at=datetime.fromisoformat(d["end_at"]),
            enrollment_from=datetime.fromisoformat(d["enrollment_from"]),
            enrollment_until=datetime.fromisoformat(d["enrollment_until"]),
            places_available=int(d.get("places_available", 0) or 0),
            max_participants=int(d.get("max_participants", 0) or 0),
            status=LessonStatus(d.get("status", "pending")),
            auto_signin=bool(d.get("auto_signin", False)),
            cancelled=False,
            is_enrolled=bool(d.get("is_enrolled", False)),
            subscription_id=None,
            raw={},
        )
    except (KeyError, TypeError, ValueError):
        log.exception("could not parse server lesson dict")
        return None


class RemoteController(QObject):
    """Drop-in for AppController in interface mode."""

    lessons_changed = pyqtSignal()
    subscription_added = pyqtSignal(int)
    signup_finished = pyqtSignal(int, str)
    auth_state_changed = pyqtSignal(bool)
    lesson_fetched = pyqtSignal(object)
    fetch_failed = pyqtSignal(str)
    log_message = pyqtSignal(str, str)

    def __init__(self, server_url: str, token: str,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._url = server_url.rstrip("/")
        self._sess = requests.Session()
        if token:
            self._sess.headers["Authorization"] = f"Bearer {token}"
        self.thread_pool = QThreadPool.globalInstance()

    # ---- join + identity --------------------------------------------------
    def join(self, server_url: str, join_code: str, idp: str,
             user: str, password: str) -> bool:
        """First-time registration. Returns True on success; stores bearer."""
        try:
            r = requests.post(
                f"{server_url.rstrip('/')}/api/join",
                json={"join_code": join_code, "idp": idp,
                      "asvz_username": user, "asvz_password": password},
                timeout=30,
            )
        except requests.RequestException as exc:
            self.log_message.emit("error", f"join failed: {exc}")
            return False
        if not r.ok:
            self.log_message.emit(
                "error", f"join failed: {r.status_code} {r.text[:100]}"
            )
            return False
        try:
            body = r.json()
        except ValueError:
            self.log_message.emit("error", "join: malformed response")
            return False
        bearer = body.get("bearer")
        if not bearer:
            self.log_message.emit("error", "join: no bearer in response")
            return False
        self._url = server_url.rstrip("/")
        self._sess.headers["Authorization"] = f"Bearer {bearer}"
        self.auth_state_changed.emit(True)
        return True

    def me(self) -> dict | None:
        """GET /api/me — identity check; returns dict or None."""
        try:
            r = self._sess.get(f"{self._url}/api/me", timeout=10)
        except requests.RequestException:
            return None
        if not self._check_response(r):
            return None
        try:
            return r.json()
        except ValueError:
            return None

    def update_credentials(self, idp: str, password: str) -> bool:
        """PUT /api/me/credentials — re-upload ASVZ password."""
        try:
            r = self._sess.put(
                f"{self._url}/api/me/credentials",
                json={"idp": idp, "asvz_password": password},
                timeout=30,
            )
        except requests.RequestException as exc:
            self.log_message.emit("error", f"update_credentials: {exc}")
            return False
        if not self._check_response(r):
            self.log_message.emit(
                "error", f"update_credentials: {r.status_code}"
            )
            return False
        return True

    # ---- public API mirroring AppController ------------------------------
    def login(self, idp: str, user: str, password: str) -> None:
        """Soft alias for `update_credentials`; only works if a bearer is set.

        First-time registration must go through `join()` from the Server
        pane in Settings. The legacy "Sign in to ASVZ" button calls this
        method, so we route it to the credentials-update endpoint when a
        bearer is already present.
        """
        if "Authorization" not in self._sess.headers:
            self.log_message.emit(
                "error",
                "Not connected to a server yet — use Settings > Server first.",
            )
            self.auth_state_changed.emit(False)
            return
        ok = self.update_credentials(idp, password)
        self.auth_state_changed.emit(ok)

    def add_subscription_from_link(self, url: str, timeframe: str,
                                   filter_obj=None,
                                   auto_signin: bool = True) -> None:
        """POST /api/me/subscriptions with the GUI's seed-derived filter.

        Prior to v0.5 this method silently dropped ``filter_obj`` and
        ``auto_signin`` on the wire, so the server fell back to an empty
        filter and matched every lesson in the timeframe. The GUI's Fetch
        step builds a tight filter from the seed lesson; that information
        must survive transport for the matched set to be a proper subset.
        """
        try:
            payload_filter = None
            if filter_obj is not None:
                if hasattr(filter_obj, "__dataclass_fields__"):
                    from dataclasses import asdict
                    payload_filter = asdict(filter_obj)
                elif isinstance(filter_obj, dict):
                    payload_filter = dict(filter_obj)
                # Normalise time → ISO so the JSON encoder doesn't crash.
                st = payload_filter.get("start_time") if payload_filter else None
                if st is not None and hasattr(st, "isoformat"):
                    payload_filter["start_time"] = st.isoformat()
            body = {
                "url": url,
                "timeframe": timeframe,
                "auto_signin": bool(auto_signin),
            }
            if payload_filter:
                body["filter"] = payload_filter
            r = self._sess.post(
                f"{self._url}/api/me/subscriptions",
                json=body,
                timeout=30,
            )
            if not self._check_response(r):
                self.log_message.emit("error", f"add subscription: {r.status_code} {r.text[:120]}")
                return
            try:
                payload = r.json()
            except ValueError:
                payload = {}
            self.subscription_added.emit(int(payload.get("id", 0)))
            self.lessons_changed.emit()
        except Exception as exc:
            self.log_message.emit("error", str(exc))

    def sign_up_now(self, lesson_id: int) -> None:
        self._fire_signup(lesson_id, "/signup")

    def cancel_signup(self, lesson_id: int) -> None:
        self._fire_signup(lesson_id, "/cancel")

    def set_auto_signin(self, lesson_id: int, enabled: bool) -> None:
        """PUT /api/me/lessons/{id}/auto_signin — toggle the flag on the server.

        On success: re-emit ``lessons_changed`` so all tabs repaint
        (the calendar chip color depends on auto_signin). On failure:
        log via ``log_message`` so the UI's status surface can show it.
        """
        if "Authorization" not in self._sess.headers:
            self.log_message.emit(
                "error",
                "Not connected to a server — use Settings > Server first.",
            )
            return
        try:
            r = self._sess.put(
                f"{self._url}/api/me/lessons/{lesson_id}/auto_signin",
                json={"enabled": bool(enabled)},
                timeout=8,
            )
        except requests.RequestException as exc:
            self.log_message.emit("error", f"auto_signin toggle: {exc}")
            return
        if not self._check_response(r):
            self.log_message.emit(
                "error",
                f"auto_signin toggle failed: {r.status_code} {r.text[:140]}",
            )
            return
        self.lessons_changed.emit()

    def fetch_lesson(self, url: str) -> None:
        """Fetch lesson detail from public ASVZ; emit lesson_fetched/fetch_failed."""
        seed_id = _parse_lesson_id(url)
        if seed_id is None:
            self.fetch_failed.emit(f"Could not parse lesson id from URL: {url}")
            return
        runnable = _RemoteFetchRunnable(self, seed_id)
        self.thread_pool.start(runnable)

    def attach_services(self, **_kw) -> None:
        """No-op so MainWindow can construct the same way in either mode."""

    # ---- read-side accessors (mirror AppController) -----------------------
    # These are called by the GUI tabs on init and on lessons_changed. The
    # server is the source of truth in interface mode; we fetch + parse.

    def list_all_lessons(self) -> list[Lesson]:
        """GET /api/me/lessons; parse rows into Lesson objects."""
        if "Authorization" not in self._sess.headers:
            return []
        try:
            r = self._sess.get(f"{self._url}/api/me/lessons", timeout=8)
        except requests.RequestException:
            log.warning("list_all_lessons: transport failure", exc_info=True)
            return []
        if not r.ok:
            log.warning("list_all_lessons: %s", r.status_code)
            return []
        try:
            rows = r.json()
        except ValueError:
            return []
        out = []
        for d in rows:
            lesson = _server_dict_to_lesson(d)
            if lesson is not None:
                out.append(lesson)
        return out

    def list_lessons_between(self, start_iso: str, end_iso: str) -> list[Lesson]:
        """In-memory filter over list_all_lessons. Cheap; tab uses it for
        the dashboard pane."""
        all_lessons = self.list_all_lessons()
        return [
            l for l in all_lessons
            if start_iso <= l.start_at.isoformat() < end_iso
        ]

    def list_lessons_for_subscription(self, subscription_id: int) -> list[Lesson]:
        """In-memory filter; server doesn't expose per-sub today, so we
        filter by subscription_id locally. Stub returns all when filter
        absent."""
        return [
            l for l in self.list_all_lessons()
            if l.subscription_id == subscription_id
        ]

    def list_subscriptions(self) -> list[Subscription]:
        """GET /api/me/subscriptions; parse rows into Subscription objects.

        SportsTab/DashboardTab read ``sub.filter.sport_name`` and similar
        attribute paths, so we must hand back the dataclass — not the
        raw dict the server returns. JSON-encoded ``filter`` is decoded
        inside ``_server_dict_to_subscription``.
        """
        if "Authorization" not in self._sess.headers:
            return []
        try:
            r = self._sess.get(f"{self._url}/api/me/subscriptions", timeout=8)
        except requests.RequestException:
            log.warning("list_subscriptions: transport failure", exc_info=True)
            return []
        if not r.ok:
            return []
        try:
            rows = r.json()
        except ValueError:
            return []
        out = []
        for d in rows:
            sub = _server_dict_to_subscription(d)
            if sub is not None:
                out.append(sub)
        return out

    def list_recent_attempts(self, limit: int = 20):
        """GET /api/me/attempts — server-side attempt history.

        Each attempt is a dict with ``id``, ``lesson_id``, ``fired_at``,
        ``outcome``, ``http_status``, ``response_excerpt``,
        ``duration_ms``. Returned as plain dicts (not the asvz_core
        ``Attempt`` dataclass) — the Dashboard's "Recent Attempts"
        panel only reads dict-style keys for display, so this is
        sufficient.
        """
        if "Authorization" not in self._sess.headers:
            return []
        try:
            r = self._sess.get(
                f"{self._url}/api/me/attempts",
                params={"limit": limit},
                timeout=8,
            )
        except requests.RequestException:
            log.warning("list_recent_attempts: transport failure", exc_info=True)
            return []
        if not r.ok:
            return []
        try:
            return r.json()
        except ValueError:
            return []

    def delete_subscription(self, subscription_id: int) -> None:
        """DELETE /api/me/subscriptions/{id} — remove a subscription and
        cascade-delete its matched lessons (FK ON DELETE CASCADE on
        ``lessons.subscription_id``)."""
        if "Authorization" not in self._sess.headers:
            self.log_message.emit(
                "error",
                "Not connected to a server — use Settings > Server first.",
            )
            return
        try:
            r = self._sess.delete(
                f"{self._url}/api/me/subscriptions/{subscription_id}", timeout=10,
            )
        except requests.RequestException as exc:
            self.log_message.emit("error", f"delete subscription: {exc}")
            return
        if not self._check_response(r):
            self.log_message.emit(
                "error",
                f"delete subscription failed: {r.status_code} {r.text[:140]}",
            )
            return
        log.info("subscription %s deleted on server", subscription_id)
        self.lessons_changed.emit()

    def delete_lesson(self, lesson_id: int) -> None:
        """DELETE /api/me/lessons/{id} — remove a lesson from the server.

        The LecturesTab right-click "Delete lesson" calls this. Without
        this method existing on the remote controller, the action was
        a silent no-op (LecturesTab guards with ``hasattr``). Server
        local-deletes the row; ASVZ-side enrollment is untouched —
        Cancel for that.
        """
        if "Authorization" not in self._sess.headers:
            self.log_message.emit(
                "error",
                "Not connected to a server — use Settings > Server first.",
            )
            return
        try:
            r = self._sess.delete(
                f"{self._url}/api/me/lessons/{lesson_id}", timeout=8,
            )
        except requests.RequestException as exc:
            self.log_message.emit("error", f"delete lesson: {exc}")
            return
        if not self._check_response(r):
            self.log_message.emit(
                "error",
                f"delete lesson failed: {r.status_code} {r.text[:140]}",
            )
            return
        log.info("lesson %s deleted on server", lesson_id)
        self.lessons_changed.emit()

    def health(self) -> bool:
        try:
            r = self._sess.get(f"{self._url}/api/health", timeout=3)
        except Exception:
            return False
        if not r.ok:
            return False
        try:
            return bool(r.json().get("ok"))
        except ValueError:
            return False

    # ---- internals ------------------------------------------------------
    def _check_response(self, r: requests.Response) -> bool:
        """Emit auth_state_changed on 401; return whether response is ok."""
        if r.status_code == 401:
            self.auth_state_changed.emit(False)
        return r.ok

    def _fire_signup(self, lesson_id: int, suffix: str) -> None:
        """POST /api/me/lessons/{id}/signup or /cancel; emit the real outcome.

        The server returns `{"lesson_id": ..., "outcome": "success|full|...",
        "http_status": ...}` (see asvz_server.routes.lessons._result_to_payload).
        Previously this code looked for `queued`/`cancelled` keys that
        don't exist, so the UI always saw "unknown" even on success. Now
        we read `outcome` directly and emit lessons_changed on terminal
        positive outcomes so the calendar repaints (green → blue).
        """
        timeout = 90 if suffix == "/signup" else 30  # SAML+enroll can take ~15s
        try:
            r = self._sess.post(
                f"{self._url}/api/me/lessons/{lesson_id}{suffix}", timeout=timeout,
            )
            if not self._check_response(r):
                self.signup_finished.emit(lesson_id, "error")
                self.log_message.emit(
                    "error", f"signup {suffix}: {r.status_code} {r.text[:140]}",
                )
                return
            try:
                payload = r.json()
            except ValueError:
                payload = {}
            outcome = str(payload.get("outcome", "unknown"))
            self.signup_finished.emit(lesson_id, outcome)
            if outcome in ("success", "already_enrolled"):
                self.lessons_changed.emit()
        except Exception as exc:
            self.signup_finished.emit(lesson_id, "error")
            self.log_message.emit("error", str(exc))


def _parse_lesson_id(url: str) -> int | None:
    if not url:
        return None
    m = _LESSON_URL_RE.search(url)
    return int(m.group(1)) if m else None


class _RemoteFetchRunnable(QRunnable):
    """Hits the public ASVZ detail endpoint; emits via the controller."""

    def __init__(self, controller: "RemoteController", lesson_id: int) -> None:
        super().__init__()
        self._controller = controller
        self._lesson_id = lesson_id

    def run(self) -> None:
        ctrl = self._controller
        try:
            r = requests.get(
                _PUBLIC_DETAIL_URL.format(lesson_id=self._lesson_id),
                timeout=10,
                headers={"Accept": "application/json"},
            )
        except requests.RequestException as exc:
            ctrl.fetch_failed.emit(f"Network error fetching lesson: {exc}")
            return
        if not r.ok:
            ctrl.fetch_failed.emit(
                f"Could not fetch lesson {self._lesson_id}: HTTP {r.status_code}"
            )
            return
        try:
            body = r.json()
        except ValueError as exc:
            ctrl.fetch_failed.emit(f"Bad lesson response: {exc}")
            return
        try:
            from asvz_core.api.lessons import LessonsClient
            raw = body.get("data", body) if isinstance(body, dict) else body
            lesson = LessonsClient._parse_lesson(raw)
        except Exception as exc:
            log.exception("remote fetch_lesson parse failed")
            ctrl.fetch_failed.emit(f"Could not parse lesson: {exc}")
            return
        ctrl.lesson_fetched.emit(lesson)
