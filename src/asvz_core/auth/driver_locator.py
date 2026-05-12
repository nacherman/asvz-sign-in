# ============================================================
# File:        src/asvz_core/auth/driver_locator.py
# Version:     0.2.0
# Description: Resolve a chromedriver/edgedriver path; prefer bundled.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
import os
import shutil
import sys
from pathlib import Path

log = logging.getLogger(__name__)

_CHROME_PATHS = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
)
_EDGE_PATHS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)

_LINUX_CHROME_CANDIDATES = ("chromium", "chromium-browser", "google-chrome", "chrome")
_LINUX_DRIVER_CANDIDATES = ("chromedriver",)


def _linux_chrome_binary() -> str | None:
    """Return a Linux Chromium-family binary on PATH, or None."""
    for name in _LINUX_CHROME_CANDIDATES:
        p = shutil.which(name)
        if p:
            return p
    return None


def _linux_chromedriver_binary() -> str | None:
    """Return a chromedriver binary on PATH, or None."""
    for name in _LINUX_DRIVER_CANDIDATES:
        p = shutil.which(name)
        if p:
            return p
    return None


def _meipass_root() -> Path | None:
    """Return PyInstaller's runtime extraction dir, or None when not frozen."""
    base = getattr(sys, "_MEIPASS", None)
    return Path(base) if base else None


def bundled_chromedriver() -> str | None:
    """Return the path to the chromedriver shipped inside the .exe, or None."""
    candidates: list[Path] = []
    base = _meipass_root()
    if base is not None:
        candidates.append(base / "asvz_app" / "vendor" / "chromedriver" / "chromedriver.exe")
    repo_root = Path(__file__).resolve().parents[3]
    candidates.append(
        repo_root / "src" / "asvz_app" / "vendor" / "chromedriver" / "chromedriver.exe"
    )
    for c in candidates:
        if c.exists():
            log.debug("bundled chromedriver: %s", c)
            return str(c)
    return None


def has_chrome() -> bool:
    """True if a Google Chrome install is present on this machine."""
    return any(os.path.exists(p) for p in _CHROME_PATHS)


def has_edge() -> bool:
    """True if Microsoft Edge is present on this machine."""
    return any(os.path.exists(p) for p in _EDGE_PATHS)


def edge_browser_path() -> str | None:
    """Return the msedge.exe path, or None."""
    for p in _EDGE_PATHS:
        if os.path.exists(p):
            return p
    return None


def chromedriver_via_manager() -> str | None:
    """Last-resort: ask webdriver-manager to download. Network required."""
    try:
        from webdriver_manager.chrome import ChromeDriverManager
        return ChromeDriverManager().install()
    except Exception as exc:
        log.warning("webdriver-manager chromedriver install failed: %s", exc)
        return None


def edgedriver_via_manager() -> str | None:
    """Fallback: ask webdriver-manager to install msedgedriver. Network required."""
    try:
        from webdriver_manager.microsoft import EdgeChromiumDriverManager
        return EdgeChromiumDriverManager().install()
    except Exception as exc:
        log.warning("webdriver-manager edge driver install failed: %s", exc)
        return None


def resolve_driver() -> tuple[str, str]:
    """Pick a (browser, driver_path) pair.

    Resolution order:
      1. Bundled chromedriver + Chrome (preferred — fully offline, Windows).
      2. webdriver-manager chromedriver + Chrome.
      3. webdriver-manager edgedriver + Edge.
      4. Linux Chromium binary + chromedriver on PATH.
    """
    if has_chrome():
        bundled = bundled_chromedriver()
        if bundled:
            return ("chrome", bundled)
        downloaded = chromedriver_via_manager()
        if downloaded:
            return ("chrome", downloaded)
    if has_edge():
        edge_drv = edgedriver_via_manager()
        if edge_drv:
            return ("edge", edge_drv)
    # Linux fallback (Ubuntu/Debian server use case).
    chrome_path = _linux_chrome_binary()
    driver_path = _linux_chromedriver_binary()
    if chrome_path and driver_path:
        return ("chrome", driver_path)
    raise RuntimeError(
        "No supported browser found. Install Google Chrome, Microsoft Edge, "
        "or chromium + chromium-driver."
    )
