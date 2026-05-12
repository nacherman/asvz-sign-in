# ============================================================
# File:        src/asvz_app/main.py
# Version:     0.7.0
# Description: Qt entry point with all-in-one / server / interface modes.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import asyncio
import json
import logging
import sys
import traceback
from pathlib import Path

from asvz_core.config import app_data_dir
from asvz_core.logging_setup import configure as configure_logging
from asvz_app.service_graph import (
    build_service_graph as _build_service_graph,
    schedule_existing_auto_signin as _schedule_existing_auto_signin,
)

log = logging.getLogger("asvz_app.main")

CONFIG_PATH = app_data_dir() / "config.json"


def _load_config() -> dict:
    if not CONFIG_PATH.exists():
        return {}
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _save_config(cfg: dict) -> None:
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def _load_stylesheet(theme: str = "dark") -> str:
    here = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    for p in (here / "asvz_app" / "styles" / f"{theme}.qss",
              Path(__file__).parent / "styles" / f"{theme}.qss"):
        if p.exists():
            return p.read_text(encoding="utf-8")
    return ""


def _asset_path(name: str) -> Path | None:
    """Return a bundled asset path that works in both source and PyInstaller-frozen modes."""
    here = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    candidates = [
        here / "asvz_app" / "assets" / name,           # frozen layout
        Path(__file__).parent / "assets" / name,       # source layout
    ]
    for p in candidates:
        if p.exists():
            return p
    return None


def _apply_window_icon(app) -> None:
    """Set the QApplication window icon so Qt uses our bundled .ico for
    the title-bar + taskbar. AppUserModelID is set earlier by
    ``_set_aumi_early`` (before any window is created)."""
    from PyQt6.QtGui import QIcon
    ico = _asset_path("icon.ico")
    if ico is not None:
        app.setWindowIcon(QIcon(str(ico)))
    else:
        log.warning("icon.ico not found in asset path; using Qt default")


def _selftest() -> int:
    configure_logging()
    log.info("Running self-test...")
    import importlib, pkgutil
    failures = []
    for pkg in ("asvz_core", "asvz_app", "asvz_server"):
        try:
            m = importlib.import_module(pkg)
        except ImportError:
            continue
        for _, name, _ in pkgutil.walk_packages(m.__path__, m.__name__ + "."):
            try:
                importlib.import_module(name)
            except Exception:
                failures.append((name, traceback.format_exc()))
    if failures:
        for n, tb in failures:
            log.error("FAIL %s\n%s", n, tb)
        return 1
    services = _build_service_graph()
    log.info("Service graph: %s", list(services.keys()))
    log.info("Self-test OK.")
    return 0


def _resolve_mode(cli_args: list[str]) -> str:
    for arg in cli_args:
        if arg.startswith("--mode="):
            return arg.split("=", 1)[1]
    cfg = _load_config()
    if cfg.get("mode"):
        return cfg["mode"]
    return ""


def _gui_all_in_one() -> int:
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication
    from qasync import QEventLoop

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("ASVZ_SIGN_IN")
    _apply_window_icon(app)
    qss = _load_stylesheet("dark")
    if qss:
        app.setStyleSheet(qss)
    loop = QEventLoop(app)
    asyncio.set_event_loop(loop)

    from asvz_core.config import Defaults

    from asvz_app.app_controller import AppController
    from asvz_app.auth_wiring import make_auth_login
    from asvz_app.sync_runner import PeriodicSync
    from asvz_app.windows.main_window import MainWindow

    controller = AppController()
    services = _build_service_graph(controller=controller)
    services["scheduler"].start()
    _schedule_existing_auto_signin(services)
    controller.attach_services(
        signup=services["signup_service"],
        subscription=services["subscription_service"],
        lessons_repo=services["lessons_repo"],
        auth_login=make_auth_login(services),
        lessons_client=services["lessons_client"],
        attempts_repo=services.get("attempts_repo"),
    )
    win = MainWindow(controller, scheduler=services["scheduler"])
    win.show()

    interval = int(getattr(Defaults(), "sync_interval_seconds", 1800))
    periodic = PeriodicSync(
        services,
        interval_seconds=interval,
        on_done=lambda _n: controller.lessons_changed.emit(),
        parent=win,
    )
    periodic.start()

    def _shutdown() -> None:
        """Stop background threads before Qt tears down the C++ objects."""
        try:
            periodic.stop()
        except Exception:
            log.exception("periodic sync stop failed")
        try:
            services["scheduler"].stop()
        except Exception:
            log.exception("scheduler stop failed")
        try:
            services["db"].close()
        except Exception:
            log.exception("db close failed")

    app.aboutToQuit.connect(_shutdown)
    log.info("ASVZ_SIGN_IN (all-in-one) launched")
    with loop:
        loop.run_forever()
    return 0


def _run_server(host: str = "0.0.0.0", port: int = 5180) -> int:
    from asvz_server import create_app
    app = create_app()
    log.info("Server listening on %s:%s", host, port)
    app.run(host=host, port=port, threaded=True)
    return 0


def _gui_interface(server_url: str, token: str) -> int:
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtWidgets import QApplication
    from qasync import QEventLoop

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("ASVZ_SIGN_IN (interface)")
    _apply_window_icon(app)
    qss = _load_stylesheet("dark")
    if qss:
        app.setStyleSheet(qss)
    loop = QEventLoop(app)
    asyncio.set_event_loop(loop)

    from asvz_app.remote_controller import RemoteController
    from asvz_app.windows.main_window import MainWindow

    controller = RemoteController(server_url, token)
    if not controller.health():
        log.warning("server %s not reachable yet", server_url)
    win = MainWindow(controller)
    win.show()

    # Periodic refresh: the server's scheduler may flip is_enrolled at T0
    # without the desktop's knowledge, and another client (or admin) may
    # toggle auto_signin. Re-poll every 30 s so the calendar / lectures
    # tab repaint without the user having to restart the app.
    refresh_timer = QTimer(win)
    refresh_timer.setInterval(30_000)
    refresh_timer.timeout.connect(controller.lessons_changed.emit)
    refresh_timer.start()

    with loop:
        loop.run_forever()
    return 0


def _ask_mode_via_dialog() -> str:
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    from asvz_app.windows.mode_picker import ModePicker
    dlg = ModePicker()
    dlg.exec()
    return dlg.chosen_mode()


def _set_aumi_early() -> None:
    """Tell Windows to group this app's taskbar/start-menu icon under a
    distinct AppUserModelID. **Must run before any Qt/Win32 window is
    created** — otherwise Windows binds the window to the default
    Python-bundled AUMI and shows the wrong icon in the taskbar.
    """
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "ASVZSignIn.Desktop.1",
        )
    except Exception:
        log.exception("could not set Windows AppUserModelID")


def main() -> int:
    _set_aumi_early()
    configure_logging()
    crash_log = app_data_dir() / "logs" / "crash.log"
    crash_log.parent.mkdir(parents=True, exist_ok=True)

    if "--selftest" in sys.argv:
        try:
            return _selftest()
        except Exception:
            crash_log.write_text(traceback.format_exc(), encoding="utf-8")
            return 2

    mode = _resolve_mode(sys.argv)
    if not mode:
        mode = _ask_mode_via_dialog()
        if mode:
            cfg = _load_config()
            cfg["mode"] = mode
            _save_config(cfg)

    log.info("starting in mode=%s", mode)
    try:
        if mode == "server":
            return _run_server()
        if mode == "interface":
            cfg = _load_config()
            return _gui_interface(
                cfg.get("server_url", "http://localhost:5180"),
                cfg.get("server_token", ""),
            )
        return _gui_all_in_one()
    except Exception:
        crash_log.write_text(traceback.format_exc(), encoding="utf-8")
        log.exception("startup crash; trace at %s", crash_log)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
