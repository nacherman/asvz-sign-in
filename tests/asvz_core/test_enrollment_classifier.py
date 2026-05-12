# ============================================================
# File:        tests/asvz_core/test_enrollment_classifier.py
# Version:     0.2.0
# Description: Unit tests for 422 error status classification.
# Author:      Nils Achermann
# ============================================================

from asvz_core.api.enrollment import EnrollmentStatus, classify_422


def test_classify_422_voll():
    assert classify_422("Die Lektion ist voll.") == EnrollmentStatus.FULL


def test_classify_422_noch_nicht():
    assert classify_422("Anmeldung noch nicht moeglich") == EnrollmentStatus.NOT_YET


def test_classify_422_nicht_mehr():
    assert classify_422("Anmeldung nicht mehr moeglich") == EnrollmentStatus.CLOSED


def test_classify_422_vorbei():
    assert classify_422("Der Anmeldezeitraum ist vorbei") == EnrollmentStatus.CLOSED


def test_classify_422_abgesagt():
    assert classify_422("Die Lektion wurde abgesagt") == EnrollmentStatus.CANCELLED


def test_classify_422_english_closed():
    assert classify_422("enrollment is closed") == EnrollmentStatus.CLOSED


def test_classify_422_unknown_is_terminal_not_eligible():
    """Unknown 422 bodies default to NOT_ELIGIBLE (terminal), not ERROR.

    ASVZ uses 422 + ``errorStatus: ValidationFailure`` for permanent
    permission/role failures (e.g. lesson restricted to Seniorenuni
    members). The previous default of ``ERROR`` was retryable and made
    the runner hammer the API. NOT_ELIGIBLE is terminal so the runner
    fires once and gives up.
    """
    assert classify_422("Unknown error message") == EnrollmentStatus.NOT_ELIGIBLE


def test_classify_422_seniorenuni_exclusive():
    assert classify_422(
        '{"errorStatus":"ValidationFailure","errors":'
        '[{"message":"Dieses Angebot ist exklusiv Teilnehmenden der '
        'Seniorenuniversität UZH vorbehalten."}]}'
    ) == EnrollmentStatus.NOT_ELIGIBLE
