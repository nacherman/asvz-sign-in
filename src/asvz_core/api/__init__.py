# ============================================================
# File:        src/asvz_core/api/__init__.py
# Version:     0.1.0
# Description: HTTP client subsystem for the ASVZ JSON API.
# Author:      Nils Achermann
# ============================================================

from asvz_core.api.client import ApiClient, ApiError
from asvz_core.api.enrollment import EnrollmentResult, EnrollmentStatus
from asvz_core.api.lessons import LessonsClient

__all__ = [
    "ApiClient",
    "ApiError",
    "EnrollmentResult",
    "EnrollmentStatus",
    "LessonsClient",
]
