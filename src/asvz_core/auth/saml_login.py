# ============================================================
# File:        src/asvz_core/auth/saml_login.py
# Version:     0.6.0
# Description: Headless Selenium SAML login; returns AuthSession.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
import re
import time
from datetime import datetime

from asvz_core.auth.driver_locator import edge_browser_path, resolve_driver
from asvz_core.auth.idp_resolver import IdP, IdPConfig, resolve_idp
from asvz_core.auth.token_store import AuthSession

log = logging.getLogger(__name__)

_ASVZ_LOGIN = "https://schalter.asvz.ch/tn/my-lessons"
_SWITCH_AAI_BUTTON = 'button[name="provider"][value="SwitchAai"]'
_WAYF_SELECT = "userIdPSelection"
_BEARER_PATTERN = re.compile(r"(ey[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+)")
_PAGE_TIMEOUT = 30
_STAGE_TIMEOUT = 20


class SamlLoginError(RuntimeError):
    """Raised when the SAML flow could not be completed."""


def _selenium():
    """Lazy import so non-login code paths don't require selenium."""
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options as ChromeOptions
    from selenium.webdriver.chrome.service import Service as ChromeService
    from selenium.webdriver.common.by import By
    from selenium.webdriver.edge.options import Options as EdgeOptions
    from selenium.webdriver.edge.service import Service as EdgeService
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.support.ui import WebDriverWait
    return (webdriver, ChromeOptions, ChromeService,
            EdgeOptions, EdgeService, By, EC, WebDriverWait)


def _make_driver():
    """Build a headless Chrome or Edge driver, preferring bundled chromedriver."""
    webdriver, ChromeOptions, ChromeService, EdgeOptions, EdgeService, *_ = _selenium()
    browser, driver_path = resolve_driver()
    log.info("starting headless %s via %s", browser, driver_path)
    if browser == "chrome":
        opts = ChromeOptions()
        opts.add_argument("--headless=new")
        opts.add_argument("--disable-gpu")
        opts.add_argument("--window-size=1280,900")
        opts.add_argument("--no-sandbox")
        opts.add_argument("--disable-dev-shm-usage")
        return webdriver.Chrome(service=ChromeService(driver_path), options=opts)
    if browser == "edge":
        opts = EdgeOptions()
        opts.add_argument("--headless=new")
        opts.add_argument("--disable-gpu")
        opts.add_argument("--window-size=1280,900")
        opts.add_argument("--no-sandbox")
        opts.add_argument("--disable-dev-shm-usage")
        edge_path = edge_browser_path()
        if edge_path:
            opts.binary_location = edge_path
        return webdriver.Edge(service=EdgeService(driver_path), options=opts)
    raise SamlLoginError(f"unknown browser kind: {browser}")


def _enter_switch_aai(driver) -> None:
    """Click the 'Login SwitchAai' button on the ASVZ login page."""
    _, _, _, _, _, By, EC, WebDriverWait = _selenium()
    wait = WebDriverWait(driver, _PAGE_TIMEOUT)
    btn = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, _SWITCH_AAI_BUTTON)))
    btn.click()


def _select_idp_on_wayf(driver, entity_id: str) -> None:
    """On the SWITCH WAYF, set the hidden select to entity_id and submit."""
    _, _, _, _, _, By, EC, WebDriverWait = _selenium()
    wait = WebDriverWait(driver, _STAGE_TIMEOUT)
    wait.until(EC.presence_of_element_located((By.ID, _WAYF_SELECT)))
    script = (
        "const s=document.getElementById(arguments[0]);"
        "s.value=arguments[1];"
        "s.dispatchEvent(new Event('change',{bubbles:true}));"
        "(s.closest('form')||document.querySelector('form')).submit();"
    )
    driver.execute_script(script, _WAYF_SELECT, entity_id)


def _fill_field(driver, name: str, value: str) -> None:
    _, _, _, _, _, By, EC, WebDriverWait = _selenium()
    wait = WebDriverWait(driver, _STAGE_TIMEOUT)
    el = wait.until(EC.presence_of_element_located((By.NAME, name)))
    el.clear()
    el.send_keys(value)


def _click(driver, selector: str) -> None:
    _, _, _, _, _, By, EC, WebDriverWait = _selenium()
    wait = WebDriverWait(driver, _STAGE_TIMEOUT)
    el = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, selector)))
    el.click()


def _wait_for_password_field(driver, name: str) -> None:
    _, _, _, _, _, By, EC, WebDriverWait = _selenium()
    WebDriverWait(driver, _STAGE_TIMEOUT).until(
        EC.presence_of_element_located((By.NAME, name))
    )


def _submit_credentials(driver, cfg: IdPConfig, username: str, password: str) -> None:
    """Fill the IdP form (one or two stages) and submit."""
    _fill_field(driver, cfg.user_field, username)
    if cfg.submit_user_selector:
        _click(driver, cfg.submit_user_selector)
        _wait_for_password_field(driver, cfg.password_field)
    _fill_field(driver, cfg.password_field, password)
    _click(driver, cfg.submit_password_selector)


def _extract_bearer(driver) -> str | None:
    """Find the OIDC bearer token left by ASVZ after a successful login."""
    js_attempts = [
        "return window.localStorage && window.localStorage.getItem('access_token');",
        "return window.localStorage && window.localStorage.getItem('id_token');",
        "return window.sessionStorage && window.sessionStorage.getItem('access_token');",
    ]
    for js in js_attempts:
        try:
            v = driver.execute_script(js)
        except Exception:
            v = None
        if v and isinstance(v, str) and v.startswith("ey"):
            return v
    try:
        body = driver.page_source or ""
    except Exception:
        body = ""
    m = _BEARER_PATTERN.search(body)
    return m.group(1) if m else None


def perform_login(idp: IdP, username: str, password: str) -> AuthSession:
    """Run the SAML flow with a headless browser. Returns AuthSession."""
    cfg = resolve_idp(idp)
    log.info("starting SAML login via %s", cfg.name)
    _, _, _, _, _, _, _, WebDriverWait = _selenium()
    driver = _make_driver()
    try:
        driver.get(_ASVZ_LOGIN)
        if not cfg.direct:
            _enter_switch_aai(driver)
            if cfg.entity_id is None:
                raise SamlLoginError(f"IdP {idp} is non-direct but has no entity_id")
            _select_idp_on_wayf(driver, cfg.entity_id)
        _submit_credentials(driver, cfg, username, password)
        WebDriverWait(driver, _PAGE_TIMEOUT).until(
            lambda d: "schalter.asvz.ch" in d.current_url
        )
        time.sleep(0.5)
        bearer = _extract_bearer(driver)
        if not bearer:
            raise SamlLoginError("could not extract Bearer token after login")
        cookies = {c["name"]: c["value"] for c in driver.get_cookies()}
        return AuthSession(
            bearer=bearer,
            cookies=cookies,
            captured_at=datetime.utcnow().isoformat(),
        )
    finally:
        try:
            driver.quit()
        except Exception:
            pass
