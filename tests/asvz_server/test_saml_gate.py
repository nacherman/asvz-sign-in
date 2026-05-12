# ============================================================
# File:        tests/asvz_server/test_saml_gate.py
# Version:     0.1.0
# Description: Single-flight SAML gate behaviour + 401/502 split tests.
# Author:      Nils Achermann
# ============================================================

import threading
import time
import sys
from pathlib import Path

# Make tests/fakes importable without a package __init__.py.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from asvz_server.saml_gate import SamlGate, GateOutcome  # noqa: E402
from fakes.fake_saml import FakeSaml  # noqa: E402


def test_gate_returns_ok_on_success():
    fake = FakeSaml(); fake.returns_ok()
    gate = SamlGate(saml_fn=fake)
    r = gate.attempt("ETH", "alice", "pw")
    assert r.outcome is GateOutcome.OK
    assert r.session.bearer == "ey.bear"


def test_gate_returns_credentials_on_samllogin_error():
    fake = FakeSaml(); fake.rejects_credentials()
    gate = SamlGate(saml_fn=fake)
    r = gate.attempt("ETH", "alice", "pw")
    assert r.outcome is GateOutcome.CREDENTIALS_REJECTED


def test_gate_returns_infra_on_other_exception():
    fake = FakeSaml(); fake.infra_failure()
    gate = SamlGate(saml_fn=fake)
    r = gate.attempt("ETH", "alice", "pw")
    assert r.outcome is GateOutcome.INFRA_FAILURE


def test_gate_serializes_concurrent_attempts():
    fake = FakeSaml(); fake.returns_ok()
    gate = SamlGate(saml_fn=fake)

    seen_overlap = []
    in_flight = 0
    lock = threading.Lock()
    original = fake.__call__

    def watcher(*a, **kw):
        nonlocal in_flight
        with lock:
            in_flight += 1
            if in_flight > 1:
                seen_overlap.append(True)
        try:
            time.sleep(0.05)
            return original(*a, **kw)
        finally:
            with lock:
                in_flight -= 1

    fake.__call__ = watcher  # type: ignore[method-assign]

    threads = [threading.Thread(target=lambda: gate.attempt("ETH", "u", "p"))
               for _ in range(5)]
    for t in threads: t.start()
    for t in threads: t.join()
    assert seen_overlap == []  # never two SAMLs at once


def test_gate_releases_lock_after_exception():
    fake = FakeSaml(); fake.infra_failure()
    gate = SamlGate(saml_fn=fake)
    gate.attempt("ETH", "u", "p")  # raises internally, returns INFRA
    fake.returns_ok()
    r = gate.attempt("ETH", "u", "p")  # would deadlock if lock leaked
    assert r.outcome is GateOutcome.OK
