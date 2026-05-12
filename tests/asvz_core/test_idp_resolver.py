# ============================================================
# File:        tests/asvz_core/test_idp_resolver.py
# Version:     0.2.1
# Description: Unit tests for IdP resolver and config mappings.
# Author:      Nils Achermann
# ============================================================

from asvz_core.auth.idp_resolver import IdP, resolve_idp


def test_resolve_eth_idp():
    """ETH uses Shibboleth j_username/j_password and the ETHZ entityID."""
    config = resolve_idp(IdP.ETH)
    assert config.name == "ETH Zürich"
    assert config.entity_id == "https://aai-logon.ethz.ch/idp/shibboleth"
    assert config.user_field == "j_username"
    assert config.password_field == "j_password"
    assert config.submit_user_selector is None
    assert config.submit_password_selector == 'button[name="_eventId_proceed"]'
    assert config.direct is False


def test_resolve_edu_id():
    """edu-ID uses a two-step flow with email then password."""
    config = resolve_idp(IdP.EDU_ID)
    assert config.name == "Switch edu-ID"
    assert config.entity_id == "https://eduid.ch/idp/shibboleth"
    assert config.user_field == "j_username"
    assert config.submit_user_selector == 'button[name="_eventId_submit"]'
    assert config.submit_password_selector == 'button[name="_eventId_proceed"]'


def test_edu_id_entity_id_is_eduid_shibboleth():
    """Non-ETH/non-direct users consolidate through Switch edu-ID."""
    assert resolve_idp(IdP.EDU_ID).entity_id == "https://eduid.ch/idp/shibboleth"


def test_resolve_asvz():
    """ASVZ-ID is direct (no WAYF); fields are AsvzId/Password."""
    config = resolve_idp(IdP.ASVZ)
    assert config.name == "ASVZ-ID"
    assert config.entity_id is None
    assert config.user_field == "AsvzId"
    assert config.password_field == "Password"
    assert config.direct is True
