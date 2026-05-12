# ============================================================
# File:        src/asvz_app/widgets/server_pane.py
# Version:     0.1.0
# Description: Server-pane widget for joining a slice-2 server (interface mode).
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QFormLayout,
    QFrame,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import ComboBox, PrimaryPushButton

log = logging.getLogger(__name__)

_IDP_LABELS: tuple[str, ...] = ("ETH", "Switch edu-ID", "Direct ASVZ")
_IDP_VALUE_BY_LABEL: dict[str, str] = {
    "ETH": "eth",
    "Switch edu-ID": "edu_id",
    "Direct ASVZ": "asvz",
}


class ServerPane(QFrame):
    """Form for joining a slice-2 server with URL + join code + ASVZ creds."""

    connect_requested = pyqtSignal(str, str, str, str, str)
    """Emitted as (server_url, join_code, idp_value, user, password)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)

        outer = QVBoxLayout()
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(6)

        title = QLabel("Server (interface mode)")
        title.setStyleSheet("font-weight: 600;")
        outer.addWidget(title)

        form = QFormLayout()
        self._url_input = QLineEdit()
        self._url_input.setPlaceholderText("https://server.example.com")
        form.addRow("Server URL", self._url_input)

        self._code_input = QLineEdit()
        self._code_input.setEchoMode(QLineEdit.EchoMode.Password)
        self._code_input.setPlaceholderText("(from your admin)")
        form.addRow("Join code", self._code_input)

        self._user_input = QLineEdit()
        form.addRow("ASVZ username", self._user_input)

        self._password_input = QLineEdit()
        self._password_input.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("ASVZ password", self._password_input)

        self._idp_combo = ComboBox()
        self._idp_combo.addItems(list(_IDP_LABELS))
        form.addRow("IdP", self._idp_combo)

        self._connect_button = PrimaryPushButton("Connect to server")
        form.addRow("", self._connect_button)

        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        form.addRow("", self._status_label)

        outer.addLayout(form)
        self.setLayout(outer)

        self._connect_button.clicked.connect(self._on_connect_clicked)

    # ---- public helpers --------------------------------------------------
    def set_url(self, url: str) -> None:
        self._url_input.setText(url or "")

    def set_user_default(self, user: str) -> None:
        self._user_input.setText(user or "")

    def set_idp_label(self, label: str) -> None:
        idx = self._idp_combo.findText(label)
        if idx >= 0:
            self._idp_combo.setCurrentIndex(idx)

    def show_status(self, text: str, level: str = "info") -> None:
        """Show a status message; level in {info, success, error}."""
        colors = {
            "info": "#a0a0a0",
            "success": "#26a96c",
            "error": "#d24c4c",
        }
        color = colors.get(level, colors["info"])
        self._status_label.setStyleSheet(f"color: {color};")
        self._status_label.setText(text)

    # ---- internals -------------------------------------------------------
    def _on_connect_clicked(self) -> None:
        url = self._url_input.text().strip()
        code = self._code_input.text().strip()
        user = self._user_input.text().strip()
        pwd = self._password_input.text()
        idp_value = _IDP_VALUE_BY_LABEL.get(
            self._idp_combo.currentText(), "eth"
        )
        if not url:
            self.show_status("Server URL is required.", "error")
            return
        if not code:
            self.show_status("Join code is required.", "error")
            return
        if not user or not pwd:
            self.show_status("ASVZ username and password are required.", "error")
            return
        self.show_status("Connecting…", "info")
        self.connect_requested.emit(url, code, idp_value, user, pwd)
