# ============================================================
# File:        src/asvz_app/tabs/sports_tab.py
# Version:     0.4.0
# Description: Per-subscription list with per-lesson toggles + delete.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging

from PyQt6.QtCore import Qt, pyqtSlot
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from asvz_core.models.lesson import Lesson
from asvz_core.models.subscription import Subscription

from asvz_app.widgets.lecture_card import LectureCard

log = logging.getLogger(__name__)


class SportsTab(QWidget):
    """Expandable list: subscriptions + matched lessons with toggles."""

    def __init__(self, controller=None, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        layout = QVBoxLayout()
        layout.setContentsMargins(12, 12, 12, 12)

        self._subscriptions_list = QListWidget()
        self._subscriptions_list.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self._subscriptions_list.itemClicked.connect(self._on_subscription_clicked)
        self._subscriptions_list.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu,
        )
        self._subscriptions_list.customContextMenuRequested.connect(
            self._show_context_menu,
        )
        layout.addWidget(self._subscriptions_list)

        self._lessons_list = QListWidget()
        self._lessons_list.setSelectionMode(
            QAbstractItemView.SelectionMode.NoSelection
        )
        layout.addWidget(self._lessons_list)

        self.setLayout(layout)
        self._subscriptions: list[Subscription] = []
        self._lessons_by_subscription: dict[int, list[Lesson]] = {}

        if self.controller is not None:
            self.controller.lessons_changed.connect(self._on_lessons_changed)
            if hasattr(self.controller, "subscription_added"):
                self.controller.subscription_added.connect(
                    lambda _id: self._refresh_from_controller()
                )
            self._refresh_from_controller()

    def setSubscriptions(self, subscriptions: list[Subscription]) -> None:
        """Populate subscription list.

        Hides subscriptions with no matched lessons left — when the user
        deletes every lesson of a sport type, that row vanishes from
        the sidebar instead of lingering as an empty entry.
        """
        # Filter: keep subscriptions that have at least one lesson
        # (or whose matched-lessons map hasn't been populated yet —
        # ``_refresh_from_controller`` fills the map before rendering).
        visible = [
            sub for sub in subscriptions
            if (
                sub.id not in self._lessons_by_subscription
                or len(self._lessons_by_subscription[sub.id]) > 0
            )
        ]
        self._subscriptions = visible
        self._subscriptions_list.clear()
        for sub in visible:
            label = self._format_subscription_label(sub)
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, sub.id)
            self._subscriptions_list.addItem(item)

    def setLessonsForSubscription(
        self, subscription_id: int, lessons: list[Lesson]
    ) -> None:
        """Set lessons for a subscription; refresh right pane if shown."""
        self._lessons_by_subscription[subscription_id] = lessons
        current = self._subscriptions_list.currentItem()
        if current is not None and current.data(Qt.ItemDataRole.UserRole) == subscription_id:
            self._render_lessons(lessons)

    def _format_subscription_label(self, sub: Subscription) -> str:
        """Format subscription for display."""
        sport = sub.filter.sport_name or "Any Sport"
        weekday = self._format_weekday(sub.filter.weekday)
        time_str = (
            f" {sub.filter.start_time.strftime('%H:%M')}"
            if sub.filter.start_time
            else ""
        )
        location = (
            f" {sub.filter.facility_name}" if sub.filter.facility_name else ""
        )
        return f"{sport}{weekday}{time_str}{location}, until {sub.timeframe_end}"

    def _format_weekday(self, weekday: int | None) -> str:
        """Format weekday for display."""
        if weekday is None:
            return ""
        days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        return f" {days[weekday % 7]}"

    def _on_subscription_clicked(self, item: QListWidgetItem) -> None:
        """Show lessons for selected subscription."""
        sub_id = item.data(Qt.ItemDataRole.UserRole)
        self._subscriptions_list.setCurrentItem(item)
        self._render_lessons(self._lessons_by_subscription.get(sub_id, []))

    def _render_lessons(self, lessons: list[Lesson]) -> None:
        """Render the right-hand lesson list with LectureCards."""
        self._lessons_list.clear()
        for lesson in lessons:
            card = LectureCard()
            card.setLesson(lesson)
            card_item = QListWidgetItem()
            card_item.setSizeHint(card.sizeHint())
            self._lessons_list.addItem(card_item)
            self._lessons_list.setItemWidget(card_item, card)

    @pyqtSlot()
    def _on_lessons_changed(self) -> None:
        """Pull subscriptions + lessons from the controller and re-render."""
        log.debug("SportsTab._on_lessons_changed: refreshing")
        self._refresh_from_controller()

    def _refresh_from_controller(self) -> None:
        """Fetch fresh subscriptions/lessons from controller, render.

        Order matters: fetch lessons BEFORE ``setSubscriptions`` so the
        empty-subscription filter can see which ones have content.
        """
        if self.controller is None:
            return
        subs = self.controller.list_subscriptions() if hasattr(
            self.controller, "list_subscriptions"
        ) else []
        # Populate the lessons-by-subscription map first so setSubscriptions
        # can filter out empty rows.
        self._lessons_by_subscription = {}
        for sub in subs:
            lessons = (
                self.controller.list_lessons_for_subscription(sub.id)
                if hasattr(self.controller, "list_lessons_for_subscription")
                else []
            )
            self._lessons_by_subscription[sub.id] = lessons
        log.debug("SportsTab: %d subscriptions fetched (visible: %d)",
                  len(subs),
                  sum(1 for s in subs if self._lessons_by_subscription.get(s.id)))
        self.setSubscriptions(subs)
        if self._subscriptions and self._subscriptions_list.count() > 0:
            first = self._subscriptions_list.item(0)
            self._subscriptions_list.setCurrentItem(first)
            self._render_lessons(
                self._lessons_by_subscription.get(self._subscriptions[0].id, []),
            )
        else:
            self._lessons_list.clear()

    def _show_context_menu(self, pos) -> None:
        """Right-click on a subscription row → Delete sport."""
        item = self._subscriptions_list.itemAt(pos)
        if item is None:
            return
        sub_id = item.data(Qt.ItemDataRole.UserRole)
        if sub_id is None:
            return
        menu = QMenu(self._subscriptions_list)
        delete_action = menu.addAction("Delete sport (removes all its lessons)")
        chosen = menu.exec(
            self._subscriptions_list.viewport().mapToGlobal(pos),
        )
        if chosen is delete_action:
            self._delete_subscription(int(sub_id))

    def _delete_subscription(self, sub_id: int) -> None:
        """Confirm + dispatch the delete via the controller."""
        if self.controller is None:
            return
        confirm = QMessageBox.question(
            self,
            "Delete sport?",
            f"Remove this sport subscription and ALL its matched lessons?\n\n"
            "This does NOT cancel any active ASVZ enrollment — use the "
            "Cancel action on each lesson first if you're already signed up.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        delete_fn = getattr(self.controller, "delete_subscription", None)
        if not callable(delete_fn):
            log.warning("controller has no delete_subscription method")
            return
        delete_fn(int(sub_id))
