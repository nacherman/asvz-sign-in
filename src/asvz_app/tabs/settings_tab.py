# ============================================================
# File:        src/asvz_app/tabs/settings_tab.py
# Version:     0.5.0
# Description: Credentials, IdP, server pane, defaults, log viewer.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import (
    QFormLayout, QInputDialog, QLabel, QLineEdit, QMessageBox,
    QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)
from qfluentwidgets import ComboBox, PrimaryPushButton

from asvz_app.settings_service import SettingsService
from asvz_app.widgets.filter_editor import FilterEditor
from asvz_app.widgets.server_pane import ServerPane
from asvz_core.auth.idp_resolver import IdP

log = logging.getLogger(__name__)

_IDP_BY_LABEL: dict[str, IdP] = {
    "ETH": IdP.ETH,
    "Switch edu-ID": IdP.EDU_ID,
    "Direct ASVZ": IdP.ASVZ,
}
_LABEL_BY_IDP: dict[IdP, str] = {v: k for k, v in _IDP_BY_LABEL.items()}


class SettingsTab(QWidget):
    """Settings: credentials, IdP, defaults, log tail. All controls wired."""

    def __init__(self, controller=None, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._settings_service = SettingsService()
        self._log_timer: QTimer | None = None

        layout = QVBoxLayout()
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        self._server_pane = ServerPane()
        layout.addWidget(self._server_pane)

        form = QFormLayout()

        self._username_display = QLabel()
        self._update_creds_button = PrimaryPushButton("Update")
        self._forget_button = QPushButton("Forget")
        form.addRow("Username", self._username_display)
        form.addRow("", self._update_creds_button)
        form.addRow("", self._forget_button)

        self._password_display = QLabel()
        self._update_password_button = PrimaryPushButton("Update")
        form.addRow("Password", self._password_display)
        form.addRow("", self._update_password_button)

        self._idp_combo = ComboBox()
        self._idp_combo.addItems(list(_IDP_BY_LABEL.keys()))
        form.addRow("Identity Provider", self._idp_combo)

        self._timeframe_input = QLineEdit()
        self._timeframe_input.setText("4 weeks")
        form.addRow("Default Timeframe", self._timeframe_input)

        self._default_filter = FilterEditor()
        form.addRow("Default Filter", self._default_filter)

        self._ntp_check_button = PrimaryPushButton("Check Clock")
        self._ntp_status = QLabel()
        form.addRow("Clock Drift", self._ntp_check_button)
        form.addRow("", self._ntp_status)

        self._signin_button = PrimaryPushButton("Sign in to ASVZ")
        form.addRow("Sign in", self._signin_button)
        self._signin_status = QLabel()
        form.addRow("", self._signin_status)

        layout.addLayout(form)

        log_label = QLabel("Log Tail (last 200 lines)")
        layout.addWidget(log_label)

        self._log_viewer = QPlainTextEdit()
        self._log_viewer.setReadOnly(True)
        self._log_viewer.setMaximumHeight(200)
        layout.addWidget(self._log_viewer)

        layout.addStretch()
        self.setLayout(layout)

        self._wire_signals()
        self._load_settings()

    def _wire_signals(self) -> None:
        self._update_creds_button.clicked.connect(self._on_update_username)
        self._update_password_button.clicked.connect(self._on_update_password)
        self._forget_button.clicked.connect(self._on_forget)
        self._idp_combo.currentTextChanged.connect(self._on_idp_changed)
        self._timeframe_input.editingFinished.connect(self._on_timeframe_changed)
        self._ntp_check_button.clicked.connect(self._on_check_clock)
        self._signin_button.clicked.connect(self._on_sign_in)
        self._server_pane.connect_requested.connect(self._on_server_connect)
        if self.controller is not None and hasattr(self.controller, "auth_state_changed"):
            self.controller.auth_state_changed.connect(self._on_auth_state_changed)
        if self.controller is not None and hasattr(self.controller, "log_message"):
            self.controller.log_message.connect(self._on_log_message)

    def _on_auth_state_changed(self, ok: bool) -> None:
        """Update sign-in label when the controller reports auth completion."""
        if ok:
            self._signin_status.setText("Sign-in succeeded — bearer cached.")
        else:
            self._signin_status.setText("Sign-in failed — see log tail.")

    def _on_log_message(self, level: str, text: str) -> None:
        if level == "error":
            self._signin_status.setText(text)

    def _load_settings(self) -> None:
        creds = self._settings_service.load_credentials() or ("", "")
        user, pwd = creds
        self._username_display.setText(user if user else "(not set)")
        self._password_display.setText("**********" if pwd else "(not set)")

        idp_str = self._settings_service.get("idp", "ETH")
        idx = self._idp_combo.findText(idp_str)
        if idx >= 0:
            self._idp_combo.setCurrentIndex(idx)

        self._timeframe_input.setText(
            self._settings_service.get("default_timeframe", "4 weeks")
        )

        self._server_pane.set_url(
            self._settings_service.get("server_url", "") or ""
        )
        self._server_pane.set_user_default(user)
        self._server_pane.set_idp_label(idp_str)

    def _on_update_username(self) -> None:
        creds = self._settings_service.load_credentials() or ("", "")
        new, ok = QInputDialog.getText(
            self, "Update username", "Username:", QLineEdit.EchoMode.Normal, creds[0],
        )
        if not ok or not new.strip():
            return
        self._settings_service.save_credentials(new.strip(), creds[1])
        self._load_settings()

    def _on_update_password(self) -> None:
        creds = self._settings_service.load_credentials() or ("", "")
        new, ok = QInputDialog.getText(
            self, "Update password", "Password:", QLineEdit.EchoMode.Password,
        )
        if not ok or not new:
            return
        self._settings_service.save_credentials(creds[0], new)
        self._load_settings()

    def _on_forget(self) -> None:
        confirm = QMessageBox.question(
            self, "Forget credentials",
            "Remove the saved username and password from this machine?",
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        self._settings_service.forget_credentials()
        self._load_settings()

    def _on_idp_changed(self, label: str) -> None:
        if label:
            self._settings_service.set("idp", label)

    def _on_timeframe_changed(self) -> None:
        self._settings_service.set(
            "default_timeframe", self._timeframe_input.text().strip()
        )

    def _on_check_clock(self) -> None:
        self._ntp_status.setText("Checking…")
        try:
            from asvz_core.utils.ntp_check import clock_skew_seconds
            skew = clock_skew_seconds()
        except Exception as exc:
            log.exception("ntp check failed")
            self._ntp_status.setText(f"check failed: {exc}")
            return
        suffix = "  (ok)" if abs(skew) < 0.5 else "  (drift > 0.5s)"
        self._ntp_status.setText(
            f"local clock is {skew:+.2f}s vs pool.ntp.org{suffix}")

    def _on_server_connect(self, url: str, code: str, idp_value: str,
                           user: str, password: str) -> None:
        from asvz_app.widgets.server_connect import perform_server_connect
        perform_server_connect(
            remote_controller=self.controller,
            settings_service=self._settings_service,
            server_pane=self._server_pane,
            server_url=url, join_code=code, idp_value=idp_value,
            user=user, password=password,
        )

    def _on_sign_in(self) -> None:
        creds = self._settings_service.load_credentials() or ("", "")
        if not creds[0] or not creds[1]:
            self._signin_status.setText("Set username and password first.")
            return
        if self.controller is None:
            self._signin_status.setText("controller not wired")
            return
        idp = _IDP_BY_LABEL.get(self._idp_combo.currentText(), IdP.ETH)
        self._signin_status.setText("signing in…")
        try:
            self.controller.login(idp.value, creds[0], creds[1])
        except Exception as exc:
            log.exception("login dispatch failed")
            self._signin_status.setText(f"failed: {exc}")
            return
        self._signin_status.setText("dispatched (watch the log tail)")

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._log_timer is None:
            self._log_timer = QTimer(self)
            self._log_timer.timeout.connect(self._update_log_viewer)
            self._log_timer.start(2000)
        self._update_log_viewer()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        if self._log_timer:
            self._log_timer.stop()

    def _update_log_viewer(self) -> None:
        try:
            from asvz_core.config import app_data_dir

            log_path = app_data_dir() / "logs" / "app.log"
            if log_path.exists():
                lines = log_path.read_text(encoding="utf-8").splitlines()
                self._log_viewer.setPlainText("\n".join(lines[-200:]))
        except Exception:
            self._log_viewer.setPlainText("(log file not available)")
