# ============================================================
# File:        tests/asvz_app/test_lectures_deep.py
# Version:     0.1.0
# Description: Deep tests for LecturesTab tree population and signals.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QApplication

from asvz_app.tabs.lectures_tab import LecturesTab
from asvz_core.models.lesson import Lesson, LessonStatus


class _StubController(QObject):
    """Minimal controller exposing the signals LecturesTab expects."""

    lessons_changed = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        self._lessons_repo = None


def _mk_lesson(
    lesson_id: int,
    sport: str,
    start: datetime,
    *,
    location: str = "Polyterrasse",
    status: LessonStatus = LessonStatus.PENDING,
    auto: bool = True,
) -> Lesson:
    return Lesson(
        id=lesson_id,
        title=sport,
        sport_id=lesson_id,
        sport_name=sport,
        facility_id=1,
        facility_name=location,
        start_at=start,
        end_at=start + timedelta(hours=1),
        enrollment_from=start - timedelta(hours=1),
        enrollment_until=start + timedelta(hours=2),
        status=status,
        auto_signin=auto,
    )


@pytest.fixture
def app(qapp: QApplication) -> QApplication:
    """Fixture providing QApplication via pytest-qt."""
    return qapp


def test_tree_has_six_columns_and_headers(app: QApplication, qtbot) -> None:
    """Tree must have 6 columns with the documented header labels."""
    tab = LecturesTab()
    qtbot.addWidget(tab)

    assert tab.tree.columnCount() == 6
    header = tab.tree.headerItem()
    labels = [header.text(i) for i in range(6)]
    assert labels == ["Sport", "Time", "Location", "Status", "Auto", "Action"]


def test_lessons_changed_signal_clears_placeholder(app: QApplication, qtbot) -> None:
    """Emitting controller.lessons_changed must call _populate_tree and remove stale rows."""
    controller = _StubController()
    tab = LecturesTab(controller=controller)
    qtbot.addWidget(tab)

    # Inject a stale placeholder item directly into the tree.
    from PyQt6.QtWidgets import QTreeWidgetItem
    tab.tree.addTopLevelItem(QTreeWidgetItem(["StalePlaceholder"]))
    assert tab.tree.topLevelItemCount() == 1

    controller.lessons_changed.emit()

    # No lessons in the stub repo -> tree should be empty after refresh.
    assert tab.tree.topLevelItemCount() == 0


def test_set_lessons_groups_by_sport(app: QApplication, qtbot) -> None:
    """3 lessons across 2 sports yield 2 sorted top-level items with right child counts."""
    tab = LecturesTab()
    qtbot.addWidget(tab)

    base = datetime(2026, 5, 11, 18, 0)
    lessons = [
        _mk_lesson(1, "Volleyball", base),
        _mk_lesson(2, "Volleyball", base + timedelta(days=2)),
        _mk_lesson(3, "Aikido", base + timedelta(days=1)),
    ]
    tab.setLessons(lessons)

    assert tab.tree.topLevelItemCount() == 2
    top0 = tab.tree.topLevelItem(0)
    top1 = tab.tree.topLevelItem(1)
    # Sorted alphabetically: Aikido before Volleyball.
    assert top0.text(0) == "Aikido"
    assert top1.text(0) == "Volleyball"
    assert top0.childCount() == 1
    assert top1.childCount() == 2


def test_status_value_appears_in_status_column(app: QApplication, qtbot) -> None:
    """LessonStatus values render as text in the Status column."""
    tab = LecturesTab()
    qtbot.addWidget(tab)

    base = datetime(2026, 5, 11, 18, 0)
    lessons = [
        _mk_lesson(1, "Volleyball", base, status=LessonStatus.SIGNED_UP),
        _mk_lesson(2, "Aikido", base + timedelta(days=1), status=LessonStatus.FAILED),
    ]
    tab.setLessons(lessons)

    found_statuses = set()
    for i in range(tab.tree.topLevelItemCount()):
        parent = tab.tree.topLevelItem(i)
        for j in range(parent.childCount()):
            found_statuses.add(parent.child(j).text(3))

    assert LessonStatus.SIGNED_UP.value in found_statuses
    assert LessonStatus.FAILED.value in found_statuses


def test_selecting_row_does_not_crash(app: QApplication, qtbot) -> None:
    """Selecting a child row should not raise."""
    tab = LecturesTab()
    qtbot.addWidget(tab)

    base = datetime(2026, 5, 11, 18, 0)
    tab.setLessons([_mk_lesson(1, "Volleyball", base)])

    parent = tab.tree.topLevelItem(0)
    child = parent.child(0)
    tab.tree.setCurrentItem(child)

    assert tab.tree.currentItem() is child


def test_set_lessons_replaces_previous(app: QApplication, qtbot) -> None:
    """Calling setLessons a second time replaces, not appends."""
    tab = LecturesTab()
    qtbot.addWidget(tab)

    base = datetime(2026, 5, 11, 18, 0)
    tab.setLessons([_mk_lesson(1, "Volleyball", base)])
    assert tab.tree.topLevelItemCount() == 1

    tab.setLessons([_mk_lesson(2, "Aikido", base)])
    assert tab.tree.topLevelItemCount() == 1
    assert tab.tree.topLevelItem(0).text(0) == "Aikido"
