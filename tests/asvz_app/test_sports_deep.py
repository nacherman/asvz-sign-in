# ============================================================
# File:        tests/asvz_app/test_sports_deep.py
# Version:     0.1.0
# Description: Deep tests for SportsTab, LectureCard, SigninToggle widgets.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import pytest

from asvz_core.models.lesson import Lesson, LessonStatus
from asvz_core.models.subscription import LessonFilter, Subscription
from asvz_app.tabs.sports_tab import SportsTab
from asvz_app.widgets.lecture_card import LectureCard
from asvz_app.widgets.signin_toggle import SigninToggle


def _make_lesson(
    lesson_id: int = 1,
    title: str = "Volleyball",
    facility: str = "Polyterrasse",
    status: LessonStatus = LessonStatus.PENDING,
    auto: bool = True,
) -> Lesson:
    now = datetime(2026, 5, 8, 18, 0, 0)
    return Lesson(
        id=lesson_id,
        title=title,
        sport_id=1,
        sport_name=title,
        facility_id=10,
        facility_name=facility,
        start_at=now,
        end_at=now + timedelta(hours=1),
        enrollment_from=now - timedelta(hours=1),
        enrollment_until=now + timedelta(hours=2),
        status=status,
        auto_signin=auto,
    )


def _make_subscription(
    sub_id: int = 1,
    sport: str = "Volleyball",
    weekday: int | None = 0,
    start_time: time | None = time(18, 0),
    facility: str | None = "Polyterrasse",
) -> Subscription:
    return Subscription(
        id=sub_id,
        created_at=datetime(2026, 1, 1, 0, 0),
        seed_lesson_id=None,
        filter=LessonFilter(
            sport_name=sport,
            weekday=weekday,
            start_time=start_time,
            facility_name=facility,
        ),
        timeframe_end=date(2026, 12, 31),
    )


# --- SportsTab ---
def test_sports_tab_set_subscriptions_label(qtbot):
    """Each subscription gets a useful label (sport, weekday, time, location, end)."""
    tab = SportsTab()
    qtbot.addWidget(tab)

    sub = _make_subscription()
    tab.setSubscriptions([sub])

    assert tab._subscriptions_list.count() == 1
    text = tab._subscriptions_list.item(0).text()
    for token in ("Volleyball", "Mon", "18:00", "Polyterrasse", "2026-12-31"):
        assert token in text, f"missing {token!r} in {text!r}"


def test_sports_tab_label_with_empty_filter(qtbot):
    """Subscription with no filter still gets a non-empty label."""
    tab = SportsTab()
    qtbot.addWidget(tab)

    sub = _make_subscription(
        sport=None, weekday=None, start_time=None, facility=None  # type: ignore[arg-type]
    )
    sub.filter = LessonFilter()
    tab.setSubscriptions([sub])

    text = tab._subscriptions_list.item(0).text()
    assert "Any Sport" in text
    assert "2026-12-31" in text


def test_sports_tab_click_populates_lessons(qtbot):
    """Clicking a subscription shows its lessons as LectureCards in the right list."""
    tab = SportsTab()
    qtbot.addWidget(tab)

    sub = _make_subscription(sub_id=7)
    tab.setSubscriptions([sub])
    tab.setLessonsForSubscription(
        7,
        [_make_lesson(1, "Volleyball"), _make_lesson(2, "Volleyball")],
    )

    item = tab._subscriptions_list.item(0)
    tab._subscriptions_list.itemClicked.emit(item)

    assert tab._lessons_list.count() == 2
    widget = tab._lessons_list.itemWidget(tab._lessons_list.item(0))
    assert isinstance(widget, LectureCard)
    assert "Volleyball" in widget._title_label.text()


def test_sports_tab_set_lessons_after_click_refreshes(qtbot):
    """Late lesson update for the currently-shown subscription refreshes the list."""
    tab = SportsTab()
    qtbot.addWidget(tab)

    sub = _make_subscription(sub_id=3)
    tab.setSubscriptions([sub])
    tab.setLessonsForSubscription(3, [_make_lesson(1)])
    tab._subscriptions_list.itemClicked.emit(tab._subscriptions_list.item(0))
    assert tab._lessons_list.count() == 1

    tab.setLessonsForSubscription(
        3, [_make_lesson(1), _make_lesson(2), _make_lesson(3)]
    )
    assert tab._lessons_list.count() == 3


@pytest.mark.parametrize("count", [0, 1, 50])
def test_sports_tab_renders_various_sizes(qtbot, count):
    """SportsTab renders cleanly for 0, 1 and 50 subscriptions/lessons."""
    tab = SportsTab()
    qtbot.addWidget(tab)

    subs = [_make_subscription(sub_id=i + 1) for i in range(count)]
    tab.setSubscriptions(subs)
    assert tab._subscriptions_list.count() == count

    if count:
        lessons = [_make_lesson(i + 1) for i in range(count)]
        tab.setLessonsForSubscription(1, lessons)
        tab._subscriptions_list.itemClicked.emit(tab._subscriptions_list.item(0))
        assert tab._lessons_list.count() == count


# --- LectureCard ---
def test_lecture_card_fills_title_datetime_location(qtbot):
    """setLesson populates title, datetime range, and location labels."""
    card = LectureCard()
    qtbot.addWidget(card)
    lesson = _make_lesson(title="Yoga", facility="Sport Center")
    card.setLesson(lesson)

    assert card._title_label.text() == "Yoga"
    assert "Sport Center" in card._location_label.text()
    assert "18:00" in card._datetime_label.text()
    assert "19:00" in card._datetime_label.text()


@pytest.mark.parametrize(
    "status,color",
    [
        (LessonStatus.SIGNED_UP, "#2da44e"),
        (LessonStatus.SCHEDULED, "#1f6feb"),
        (LessonStatus.FAILED, "#cf222e"),
        (LessonStatus.CANCELLED, "#8b949e"),
        (LessonStatus.FULL, "#d4a72c"),
        (LessonStatus.PENDING, "#6e7681"),
        (LessonStatus.CLOSED, "#cf222e"),
        (LessonStatus.SKIPPED, "#8b949e"),
    ],
)
def test_lecture_card_status_pill_colors(qtbot, status, color):
    """Status pill colour matches the LessonStatus enum mapping."""
    card = LectureCard()
    qtbot.addWidget(card)
    card.setLesson(_make_lesson(status=status))
    assert color in card._status_pill.styleSheet()


def test_lecture_card_signin_signal_in_pending(qtbot):
    """signin_requested(int) fires when action button is clicked in PENDING."""
    card = LectureCard()
    qtbot.addWidget(card)
    card.setLesson(_make_lesson(lesson_id=99, status=LessonStatus.PENDING))

    with qtbot.waitSignal(card.signin_requested, timeout=1000) as blocker:
        card._action_button._button.click()
    assert blocker.args == [99]


def test_lecture_card_cancel_signal_in_signed_up(qtbot):
    """cancel_requested(int) fires when action button is clicked in SIGNED_UP."""
    card = LectureCard()
    qtbot.addWidget(card)
    card.setLesson(_make_lesson(lesson_id=77, status=LessonStatus.SIGNED_UP))

    with qtbot.waitSignal(card.cancel_requested, timeout=1000) as blocker:
        card._action_button._button.click()
    assert blocker.args == [77]


def test_lecture_card_auto_toggled_signal(qtbot):
    """auto_toggled emits (lesson_id, bool) when the SwitchButton is toggled."""
    card = LectureCard()
    qtbot.addWidget(card)
    card.setLesson(_make_lesson(lesson_id=55, auto=False))

    with qtbot.waitSignal(card.auto_toggled, timeout=1000) as blocker:
        card._auto_switch.setChecked(True)
    assert blocker.args == [55, True]


# --- SigninToggle ---
def test_signin_toggle_pending_text(qtbot):
    """PENDING status shows 'Sign in now' enabled."""
    t = SigninToggle()
    qtbot.addWidget(t)
    t.setStatus(LessonStatus.PENDING)
    assert t._button.text() == "Sign in now"
    assert t._button.isEnabled()


def test_signin_toggle_signed_up_text(qtbot):
    """SIGNED_UP status shows 'Cancel' enabled."""
    t = SigninToggle()
    qtbot.addWidget(t)
    t.setStatus(LessonStatus.SIGNED_UP)
    assert t._button.text() == "Cancel"
    assert t._button.isEnabled()


def test_signin_toggle_failed_text(qtbot):
    """FAILED status shows '—' disabled."""
    t = SigninToggle()
    qtbot.addWidget(t)
    t.setStatus(LessonStatus.FAILED)
    assert t._button.text() == "—"
    assert not t._button.isEnabled()
