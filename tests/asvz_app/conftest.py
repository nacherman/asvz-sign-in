# ============================================================
# File:        tests/asvz_app/conftest.py
# Version:     0.1.0
# Description: Provide a minimal qapp fixture when pytest-qt is unavailable.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import pytest

try:  # pragma: no cover - import guard
    from PyQt6.QtWidgets import QApplication
except Exception:  # pragma: no cover
    QApplication = None  # type: ignore[assignment]


def _has_pytest_qt() -> bool:
    try:  # pragma: no cover
        import pytestqt  # noqa: F401
        return True
    except Exception:
        return False


if not _has_pytest_qt() and QApplication is not None:

    @pytest.fixture(scope="session")
    def qapp():
        """Lightweight stand-in for the pytest-qt qapp fixture.

        Returns a singleton ``QApplication`` so non-qtbot Qt tests run
        even when ``pytest-qt`` is not installed in the environment.
        """
        app = QApplication.instance() or QApplication([])
        yield app
