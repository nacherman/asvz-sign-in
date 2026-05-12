# ============================================================
# File:        src/asvz_app/windows/mode_picker.py
# Version:     0.1.0
# Description: First-run dialog: choose all-in-one / server / interface.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout


class ModePicker(QDialog):
    """First-run dialog — pick the install mode."""

    MODE_ALL = "all"
    MODE_SERVER = "server"
    MODE_INTERFACE = "interface"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Choose ASVZ_SIGN_IN mode")
        self.setMinimumWidth(520)
        self._chosen: str = self.MODE_ALL

        layout = QVBoxLayout(self)
        title = QLabel("How do you want to run ASVZ_SIGN_IN?")
        title.setStyleSheet("font-size: 14pt; font-weight: bold;")
        layout.addWidget(title)
        layout.addWidget(QLabel(
            "All-in-one: everything on this machine.\n"
            "Server: this machine hosts the signup engine; other machines "
            "connect to it.\nInterface: this is a thin client that connects "
            "to a server."
        ))

        row = QHBoxLayout()
        for label, mode in (("All-in-one", self.MODE_ALL),
                            ("Server", self.MODE_SERVER),
                            ("Interface", self.MODE_INTERFACE)):
            btn = QPushButton(label)
            btn.setMinimumHeight(48)
            btn.clicked.connect(lambda _, m=mode: self._pick(m))
            row.addWidget(btn)
        layout.addLayout(row)

    def _pick(self, mode: str) -> None:
        self._chosen = mode
        self.accept()

    def chosen_mode(self) -> str:
        return self._chosen
