# ============================================================
# File:        tests/asvz_core/test_config.py
# Version:     0.1.0
# Description: app_data_dir env precedence (server override + XDG).
# Author:      Nils Achermann
# ============================================================

import os
from importlib import reload
from pathlib import Path

def test_app_data_dir_prefers_asvz_server_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("ASVZ_SERVER_DATA_DIR", str(tmp_path / "srv"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    from asvz_core import config as cfg
    reload(cfg)
    assert cfg.app_data_dir() == tmp_path / "srv" / "ASVZ_SIGN_IN"
    assert (tmp_path / "srv" / "ASVZ_SIGN_IN").is_dir()

def test_app_data_dir_uses_appdata_on_windows_when_no_override(tmp_path, monkeypatch):
    monkeypatch.delenv("ASVZ_SERVER_DATA_DIR", raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    from asvz_core import config as cfg
    reload(cfg)
    assert cfg.app_data_dir() == tmp_path / "appdata" / "ASVZ_SIGN_IN"

def test_app_data_dir_falls_back_to_xdg_when_appdata_missing(tmp_path, monkeypatch):
    monkeypatch.delenv("ASVZ_SERVER_DATA_DIR", raising=False)
    monkeypatch.delenv("APPDATA", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    from asvz_core import config as cfg
    reload(cfg)
    assert cfg.app_data_dir() == tmp_path / "xdg" / "ASVZ_SIGN_IN"
