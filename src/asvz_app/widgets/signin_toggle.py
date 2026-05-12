# ============================================================
# File:        src/asvz_app/widgets/signin_toggle.py
# Version:     0.3.0
# Description: State-aware action button (sign in / cancel).
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QWidget

try:
    from qfluentwidgets import PrimaryPushButton as _Button
except Exception:
    from PyQt6.QtWidgets import QPushButton as _Button

from asvz_core.models.lesson import LessonStatus


class SigninToggle(QWidget):
    """Action button whose text and enabled state reflect a LessonStatus."""

    signin_clicked = pyqtSignal()
    cancel_clicked = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._status: LessonStatus = LessonStatus.PENDING
        self._button = _Button(self)
        self._button.clicked.connect(self._on_clicked)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._button)
        self.setStatus(LessonStatus.PENDING)

    def setStatus(self, status: LessonStatus) -> None:
        self._status = status
        if status == LessonStatus.PENDING:
            self._button.setText("Sign in now")
            self._button.setEnabled(True)
        elif status in (LessonStatus.SCHEDULED, LessonStatus.SIGNED_UP):
            self._button.setText("Cancel")
            self._button.setEnabled(True)
        else:
            self._button.setText("—")
            self._button.setEnabled(False)

    def status(self) -> LessonStatus:
        return self._status

    def _on_clicked(self) -> None:
        if self._status == LessonStatus.PENDING:
            self.signin_clicked.emit()
        else:
            self.cancel_clicked.emit()
