# ============================================================
# File:        src/asvz_app/widgets/filter_editor.py
# Version:     0.2.0
# Description: Toggle row for LessonFilter fields with live preview.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from datetime import time

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QWidget
from qfluentwidgets import SwitchButton

from asvz_core.models.subscription import LessonFilter


class FilterEditor(QWidget):
    """Horizontal row of switches, one per LessonFilter field."""

    changed = pyqtSignal(object)  # LessonFilter

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._filter = LessonFilter()
        self._switches: dict[str, SwitchButton] = {}

        layout = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        field_labels = {
            "sport_name": "Sport",
            "weekday": "Weekday",
            "start_time": "Start Time",
            "facility_name": "Location",
            "title_contains": "Title",
        }

        for field, label in field_labels.items():
            switch = SwitchButton()
            switch.setText(label)
            switch.checkedChanged.connect(self._on_field_toggled)
            layout.addWidget(switch)
            self._switches[field] = switch

        layout.addStretch()
        self.setLayout(layout)

    def setSeed(self, filter_obj: LessonFilter) -> None:
        """Pre-fill all fields and turn all switches ON."""
        self._filter = filter_obj
        for field_name in self._switches.keys():
            value = getattr(filter_obj, field_name, None)
            self._switches[field_name].setChecked(value is not None)
            if value is not None:
                self._update_switch_label(field_name, value)

    def filter(self) -> LessonFilter:
        """Return current filter state."""
        result = LessonFilter()
        for field_name, switch in self._switches.items():
            if switch.isChecked():
                setattr(result, field_name, getattr(self._filter, field_name))
            else:
                setattr(result, field_name, None)
        return result

    def _update_switch_label(self, field_name: str, value) -> None:
        """Update switch label to show the seed value."""
        switch = self._switches[field_name]
        if field_name == "weekday" and value is not None:
            days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
            label = days[value % 7]
        elif field_name == "start_time" and isinstance(value, time):
            label = value.strftime("%H:%M")
        else:
            label = str(value)[:20]
        switch.setText(label)

    def _on_field_toggled(self) -> None:
        """Emit changed signal with current filter."""
        self.changed.emit(self.filter())
