# ============================================================
# File:        tests/asvz_core/test_driver_locator.py
# Version:     0.1.0
# Description: Driver-locator picks bundled chromedriver before download.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import sys

import pytest

from asvz_core.auth import driver_locator


def test_bundled_chromedriver_exists():
    """The vendored chromedriver should be present in the source tree."""
    p = driver_locator.bundled_chromedriver()
    assert p is not None, "vendored chromedriver missing — run the build prep step"
    assert p.lower().endswith("chromedriver.exe")


def test_resolve_driver_prefers_bundled(monkeypatch):
    """When Chrome is installed, resolve_driver returns the bundled path."""
    monkeypatch.setattr(driver_locator, "has_chrome", lambda: True)
    monkeypatch.setattr(driver_locator, "has_edge", lambda: False)
    browser, path = driver_locator.resolve_driver()
    assert browser == "chrome"
    assert "chromedriver.exe" in path.lower()
    assert "vendor" in path.lower(), "should prefer the bundled (vendored) driver"


def test_resolve_driver_falls_back_to_edge(monkeypatch):
    """No Chrome but Edge present → returns ('edge', driver_path)."""
    monkeypatch.setattr(driver_locator, "has_chrome", lambda: False)
    monkeypatch.setattr(driver_locator, "has_edge", lambda: True)
    monkeypatch.setattr(driver_locator, "edgedriver_via_manager",
                        lambda: r"C:\fake\msedgedriver.exe")
    browser, path = driver_locator.resolve_driver()
    assert browser == "edge"
    assert path == r"C:\fake\msedgedriver.exe"


def test_resolve_driver_raises_with_no_browser(monkeypatch):
    """No Chrome and no Edge (and no Linux fallback) → RuntimeError with helpful message."""
    monkeypatch.setattr(driver_locator, "has_chrome", lambda: False)
    monkeypatch.setattr(driver_locator, "has_edge", lambda: False)
    monkeypatch.setattr(driver_locator, "_linux_chrome_binary", lambda: None)
    monkeypatch.setattr(driver_locator, "_linux_chromedriver_binary", lambda: None)
    with pytest.raises(RuntimeError, match="No supported browser"):
        driver_locator.resolve_driver()


def test_meipass_path_used_when_frozen(monkeypatch, tmp_path):
    """When sys._MEIPASS is set, look there first."""
    fake_meipass = tmp_path / "meipass"
    target = fake_meipass / "asvz_app" / "vendor" / "chromedriver" / "chromedriver.exe"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"fake")
    monkeypatch.setattr(sys, "_MEIPASS", str(fake_meipass), raising=False)
    p = driver_locator.bundled_chromedriver()
    assert p == str(target)


def test_resolve_driver_uses_linux_chromium_when_available(monkeypatch, tmp_path):
    """No Windows browsers, but Linux chromium + chromedriver on PATH → chrome."""
    chromium = tmp_path / "chromium"
    chromedriver = tmp_path / "chromedriver"
    chromium.write_text(""); chromium.chmod(0o755)
    chromedriver.write_text(""); chromedriver.chmod(0o755)

    monkeypatch.setattr(driver_locator, "has_chrome", lambda: False)
    monkeypatch.setattr(driver_locator, "has_edge", lambda: False)
    monkeypatch.setattr(driver_locator, "_linux_chrome_binary",
                        lambda: str(chromium))
    monkeypatch.setattr(driver_locator, "_linux_chromedriver_binary",
                        lambda: str(chromedriver))

    browser, path = driver_locator.resolve_driver()
    assert browser == "chrome"
    assert path == str(chromedriver)


def test_resolve_driver_raises_when_no_browser_anywhere(monkeypatch):
    """No Windows browsers and no Linux fallback → RuntimeError."""
    monkeypatch.setattr(driver_locator, "has_chrome", lambda: False)
    monkeypatch.setattr(driver_locator, "has_edge", lambda: False)
    monkeypatch.setattr(driver_locator, "_linux_chrome_binary", lambda: None)
    monkeypatch.setattr(driver_locator, "_linux_chromedriver_binary", lambda: None)
    with pytest.raises(RuntimeError, match="No supported browser"):
        driver_locator.resolve_driver()
