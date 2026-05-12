# ============================================================
# File:        tests/asvz_server/test_cli.py
# Version:     0.1.0
# Description: CLI verbs - install idempotency, status, set-join-code.
# Author:      Nils Achermann
# ============================================================

from asvz_server import cli


def test_cli_install_creates_secrets_and_admin(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ASVZ_SERVER_DB_PATH", str(tmp_path / "x.db"))
    monkeypatch.setenv("ASVZ_SERVER_KEY_PATH", str(tmp_path / "server.key"))
    from importlib import reload
    from asvz_core import config
    reload(config)
    rc = cli.main(["install"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "admin_password" in out and "join_code" in out
    rc2 = cli.main(["install"])
    assert rc2 == 0


def test_cli_status(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ASVZ_SERVER_DB_PATH", str(tmp_path / "x.db"))
    monkeypatch.setenv("ASVZ_SERVER_KEY_PATH", str(tmp_path / "server.key"))
    from importlib import reload
    from asvz_core import config
    reload(config)
    cli.main(["install"])
    rc = cli.main(["status"])
    assert rc == 0
    assert "users:" in capsys.readouterr().out


def test_cli_set_join_code_idempotent(tmp_path, monkeypatch):
    monkeypatch.setenv("ASVZ_SERVER_DB_PATH", str(tmp_path / "x.db"))
    monkeypatch.setenv("ASVZ_SERVER_KEY_PATH", str(tmp_path / "server.key"))
    from importlib import reload
    from asvz_core import config
    reload(config)
    cli.main(["install"])
    assert cli.main(["set-join-code"]) == 0
    assert cli.main(["set-join-code", "MYJOINMYJOINMYJOINMYJOINMY"]) == 0
