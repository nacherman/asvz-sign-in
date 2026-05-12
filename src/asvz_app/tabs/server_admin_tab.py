# ============================================================
# File:        src/asvz_app/tabs/server_admin_tab.py
# Version:     0.1.0
# Description: Server-mode admin: list users, create, kick.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging

from PyQt6.QtCore import pyqtSlot
from PyQt6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QPushButton, QVBoxLayout, QWidget,
)

log = logging.getLogger(__name__)


class ServerAdminTab(QWidget):
    """Visible only in server mode; manages users + tokens."""

    def __init__(self, controller=None, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller

        self._list = QListWidget()
        self._name_input = QLineEdit()
        self._name_input.setPlaceholderText("New user name")
        self._create_btn = QPushButton("Create + issue token")
        self._create_btn.clicked.connect(self._on_create)
        self._kick_btn = QPushButton("Kick selected")
        self._kick_btn.clicked.connect(self._on_kick)
        self._info = QLabel("Tokens are shown ONCE. Copy now or re-issue.")

        top = QHBoxLayout()
        top.addWidget(self._name_input, 1)
        top.addWidget(self._create_btn)
        top.addWidget(self._kick_btn)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self._info)
        layout.addWidget(self._list, 1)

    @pyqtSlot()
    def _on_create(self) -> None:
        name = self._name_input.text().strip()
        if name and self.controller and hasattr(self.controller, "admin_create_user"):
            self.controller.admin_create_user(name)
        self._name_input.clear()

    @pyqtSlot()
    def _on_kick(self) -> None:
        item = self._list.currentItem()
        if item and self.controller and hasattr(self.controller, "admin_kick_user"):
            self.controller.admin_kick_user(item.data(0x0100))
