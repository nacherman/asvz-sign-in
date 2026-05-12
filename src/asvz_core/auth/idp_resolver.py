# ============================================================
# File:        src/asvz_core/auth/idp_resolver.py
# Version:     0.2.1
# Description: Maps IdP enum to SWITCH WAYF entity IDs and form selectors.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class IdP(str, Enum):
    ETH = "eth"
    EDU_ID = "edu_id"
    ASVZ = "asvz"


@dataclass(frozen=True)
class IdPConfig:
    """Static description of one IdP's login surface.

    direct=True means the credentials live on the ASVZ login page itself
    (ASVZ-ID). Otherwise the flow goes through the SWITCH WAYF using
    entity_id and lands on the IdP's Shibboleth form.
    Two-step IdPs (e.g. Switch edu-ID) split user and password across
    pages; submit_user_selector is then non-None.
    """

    name: str
    entity_id: str | None
    user_field: str
    password_field: str
    submit_user_selector: str | None
    submit_password_selector: str
    direct: bool = False


_CONFIG: dict[IdP, IdPConfig] = {
    IdP.ETH: IdPConfig(
        name="ETH Zürich",
        entity_id="https://aai-logon.ethz.ch/idp/shibboleth",
        user_field="j_username",
        password_field="j_password",
        submit_user_selector=None,
        submit_password_selector='button[name="_eventId_proceed"]',
    ),
    IdP.EDU_ID: IdPConfig(
        name="Switch edu-ID",
        entity_id="https://eduid.ch/idp/shibboleth",
        user_field="j_username",
        password_field="j_password",
        submit_user_selector='button[name="_eventId_submit"]',
        submit_password_selector='button[name="_eventId_proceed"]',
    ),
    IdP.ASVZ: IdPConfig(
        name="ASVZ-ID",
        entity_id=None,
        user_field="AsvzId",
        password_field="Password",
        submit_user_selector=None,
        submit_password_selector='button.btn-primary[type="submit"]',
        direct=True,
    ),
}


def resolve_idp(idp: IdP) -> IdPConfig:
    """Return the static IdP configuration."""
    return _CONFIG[idp]
