# ============================================================
# File:        src/asvz_app/windows/login_dialog.py
# Version:     0.2.2
# Description: First-run / re-auth dialog for SwitchEdu credentials.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from dataclasses import dataclass

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QFormLayout,
    QLabel,
    QPushButton,
)
from qfluentwidgets import (
    LineEdit,
    ComboBox,
    PrimaryPushButton,
)

from asvz_core.auth.idp_resolver import IdP


@dataclass
class Credentials:
    """Holds login credentials selected in the dialog."""

    idp: IdP
    username: str
    password: str


class LoginDialog(QDialog):
    """Credential prompt: IdP + username + password."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Sign in to ASVZ")
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.resize(400, 200)

        self._idp_combo = None
        self._username_input = None
        self._password_input = None
        self._credentials = None

        self._build_ui()

    def _build_ui(self) -> None:
        """Construct the form."""
        layout = QVBoxLayout()

        # Instructions.
        label = QLabel("Enter your SwitchEdu credentials:")
        layout.addWidget(label)

        # Form fields.
        form = QFormLayout()

        # IdP selector.
        self._idp_combo = ComboBox()
        self._idp_combo.addItems([
            "ETH",
            "Switch edu-ID",
            "Direct ASVZ",
        ])
        self._idp_combo.setCurrentIndex(0)  # Default to ETH.
        form.addRow("Identity Provider:", self._idp_combo)

        # Username.
        self._username_input = LineEdit()
        self._username_input.setPlaceholderText("username")
        form.addRow("Username:", self._username_input)

        # Password.
        self._password_input = LineEdit()
        self._password_input.setEchoMode(LineEdit.EchoMode.Password)
        self._password_input.setPlaceholderText("password")
        form.addRow("Password:", self._password_input)

        layout.addLayout(form)

        # Buttons.
        button_layout = QVBoxLayout()
        sign_in_button = PrimaryPushButton("Sign in")
        sign_in_button.clicked.connect(self.accept)
        button_layout.addWidget(sign_in_button)

        cancel_button = QPushButton("Cancel")
        cancel_button.clicked.connect(self.reject)
        button_layout.addWidget(cancel_button)

        layout.addLayout(button_layout)
        self.setLayout(layout)

    def credentials(self) -> Credentials | None:
        """Return the credentials if accepted, else None."""
        if self._credentials is None:
            return None

        return self._credentials

    def accept(self) -> None:
        """Collect input and accept."""
        idp_map = {0: IdP.ETH, 1: IdP.EDU_ID, 2: IdP.ASVZ}
        idp_idx = self._idp_combo.currentIndex()
        idp = idp_map.get(idp_idx, IdP.ETH)

        self._credentials = Credentials(
            idp=idp,
            username=self._username_input.text().strip(),
            password=self._password_input.text(),
        )
        super().accept()
