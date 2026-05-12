# ============================================================
# File:        src/asvz_app/tabs/lectures_tab.py
# Version:     0.5.0
# Description: Hierarchical list of subscribed lessons with toggles.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
from datetime import timezone
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from PyQt6.QtCore import Qt, pyqtSlot
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QMenu,
    QMessageBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import SwitchButton

_LOCAL_TZ = ZoneInfo("Europe/Zurich")


def _format_local(start_at) -> str:
    """Return ``Mon 19:15`` in Europe/Zurich — never the raw UTC value.

    ``Lesson.start_at`` is stored UTC-aware (see ``_iso`` in
    ``asvz_core.api.lessons``). The previous implementation called
    ``start_at.strftime`` directly, which printed UTC time — so a
    19:15 CEST lesson showed up as "Mon 17:15" in the Lectures tab.
    """
    if start_at is None:
        return ""
    if start_at.tzinfo is None:
        # Untagged datetime — treat as UTC, the asvz_core default.
        start_at = start_at.replace(tzinfo=timezone.utc)
    return start_at.astimezone(_LOCAL_TZ).strftime("%a %H:%M")

from asvz_core.models.lesson import Lesson, LessonStatus

from asvz_app.widgets.signin_toggle import SigninToggle

if TYPE_CHECKING:
    from asvz_app.app_controller import AppController

log = logging.getLogger(__name__)

_HEADERS = ["Sport", "Time", "Location", "Status", "Auto", "Action"]
_AUTO_COL = 4
_ACTION_COL = 5


class LecturesTab(QWidget):
    """Hierarchical list grouped by sport with per-row Auto + Action widgets."""

    def __init__(self, controller: AppController | None = None, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._lessons: list[Lesson] = []

        layout = QVBoxLayout()
        layout.setContentsMargins(8, 8, 8, 8)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(len(_HEADERS))
        self.tree.setHeaderLabels(_HEADERS)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_context_menu)
        layout.addWidget(self.tree)

        self.setLayout(layout)

        if self.controller is not None:
            self.controller.lessons_changed.connect(self._on_lessons_changed)

        self._populate_tree()

    def setLessons(self, lessons: list[Lesson]) -> None:
        """Replace the tab's lesson set and rebuild the tree."""
        self._lessons = list(lessons)
        self._populate_tree()

    def _populate_tree(self) -> None:
        """Populate tree with lessons grouped by sport_name."""
        self.tree.clear()
        lessons = self._fetch_lessons()
        if not lessons:
            return

        groups: dict[str, list[Lesson]] = {}
        for lesson in lessons:
            groups.setdefault(lesson.sport_name or "", []).append(lesson)

        for sport_name in sorted(groups.keys()):
            sport_item = QTreeWidgetItem([sport_name])
            self.tree.addTopLevelItem(sport_item)
            for lesson in sorted(groups[sport_name], key=lambda lv: lv.start_at):
                child = QTreeWidgetItem(
                    sport_item,
                    [
                        "",
                        _format_local(lesson.start_at),
                        lesson.facility_name or "",
                        lesson.status.value,
                        "",
                        "",
                    ],
                )
                # Stash lesson_id on the item so the context menu can find it
                # without re-querying the repo.
                child.setData(0, Qt.ItemDataRole.UserRole, int(lesson.id))
                sport_item.addChild(child)
                self._attach_row_widgets(child, lesson)
            sport_item.setExpanded(True)

    def _attach_row_widgets(self, child: QTreeWidgetItem, lesson: Lesson) -> None:
        """Embed a SwitchButton (Auto) and SigninToggle (Action) per row."""
        auto_switch = SwitchButton()
        auto_switch.setChecked(bool(lesson.auto_signin))
        lesson_id = lesson.id
        auto_switch.checkedChanged.connect(
            lambda checked, lid=lesson_id: self._on_auto_toggled(lid, bool(checked))
        )
        self.tree.setItemWidget(child, _AUTO_COL, auto_switch)

        action = SigninToggle()
        action.setStatus(lesson.status)
        action.signin_clicked.connect(
            lambda lid=lesson_id: self._on_signin_clicked(lid)
        )
        action.cancel_clicked.connect(
            lambda lid=lesson_id: self._on_cancel_clicked(lid)
        )
        self.tree.setItemWidget(child, _ACTION_COL, action)

    def _fetch_lessons(self) -> list[Lesson]:
        """Return lessons from explicit set, else from the controller.

        Uses ``controller.list_all_lessons()`` which AppController (local
        mode) and RemoteController (interface mode) both expose. The
        previous version poked the private ``_lessons_repo`` attribute,
        which AppController has but RemoteController doesn't — so in
        interface mode the Lectures tab silently rendered empty even
        when the server had lessons.
        """
        if self._lessons:
            return self._lessons
        if self.controller is None:
            return []
        lister = getattr(self.controller, "list_all_lessons", None)
        if callable(lister):
            try:
                return list(lister())
            except Exception:
                log.exception("controller.list_all_lessons failed")
        return []

    def _on_auto_toggled(self, lesson_id: int, enabled: bool) -> None:
        if self.controller is None:
            return
        self.controller.set_auto_signin(lesson_id, enabled)

    def _on_signin_clicked(self, lesson_id: int) -> None:
        if self.controller is None:
            return
        self.controller.sign_up_now(lesson_id)

    def _on_cancel_clicked(self, lesson_id: int) -> None:
        if self.controller is None:
            return
        self.controller.cancel_signup(lesson_id)

    def _show_context_menu(self, pos) -> None:
        """Right-click menu: Delete (only on lesson rows, not sport groups)."""
        item = self.tree.itemAt(pos)
        if item is None:
            return
        lesson_id = item.data(0, Qt.ItemDataRole.UserRole)
        if lesson_id is None:
            return  # sport group header, no action
        menu = QMenu(self.tree)
        delete_action = menu.addAction("Delete lesson")
        chosen = menu.exec(self.tree.viewport().mapToGlobal(pos))
        if chosen is delete_action:
            self._delete_lesson(int(lesson_id))

    def _delete_lesson(self, lesson_id: int) -> None:
        """Confirm + dispatch the delete via controller."""
        if self.controller is None:
            return
        confirm = QMessageBox.question(
            self,
            "Delete lesson?",
            f"Remove lesson {lesson_id} from your list?\n\n"
            "This does NOT cancel an existing ASVZ enrollment — use the "
            "Cancel action for that.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        delete_fn = getattr(self.controller, "delete_lesson", None)
        if not callable(delete_fn):
            log.warning("controller has no delete_lesson method")
            return
        delete_fn(int(lesson_id))

    @pyqtSlot()
    def _on_lessons_changed(self) -> None:
        """Refresh tree when lessons change."""
        log.info("Lessons changed; refreshing lectures tab")
        self._populate_tree()
