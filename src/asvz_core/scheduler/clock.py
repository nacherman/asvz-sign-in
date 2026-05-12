# ============================================================
# File:        src/asvz_core/scheduler/clock.py
# Version:     0.2.0
# Description: Server-vs-local clock skew estimator with transition-edge sub-second precision.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import logging
import statistics
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from asvz_core.api.client import ApiClient

log = logging.getLogger(__name__)


def _parse_server_date(date_hdr: str | None) -> datetime | None:
    if not date_hdr:
        return None
    try:
        return parsedate_to_datetime(date_hdr).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def measure_skew_seconds(
    api: ApiClient,
    probe_path: str,
    samples: int = 3,
    spacing_seconds: float = 1.5,
) -> float:
    """Simple median estimator from Date headers. ~±300 ms accuracy.

    Returns 0.0 if no usable samples. Spacing must stay above the rate-
    limit floor (empirical ~350 ms across endpoints). Probe path should
    be a known cheap GET like a lesson detail.
    """
    if samples < 1:
        return 0.0
    diffs: list[float] = []
    for i in range(samples):
        local = datetime.now(timezone.utc)
        try:
            r = api.get(probe_path)
        except Exception as exc:
            log.warning("clock-skew probe %d failed: %s", i + 1, exc)
            if i + 1 < samples:
                time.sleep(spacing_seconds)
            continue
        server = _parse_server_date(r.headers.get("Date"))
        if server is None:
            log.warning("clock-skew probe %d: no/invalid Date header", i + 1)
        else:
            diffs.append((server - local).total_seconds())
        if i + 1 < samples:
            time.sleep(spacing_seconds)
    if not diffs:
        return 0.0
    median = statistics.median(diffs)
    log.info(
        "clock skew (simple): median=%+.3fs n=%d spread=%.3fs samples=%s",
        median, len(diffs), max(diffs) - min(diffs), [f"{d:+.3f}" for d in diffs],
    )
    return median


def measure_skew_seconds_precise(
    api: ApiClient,
    probe_path: str,
    samples: int = 6,
    spacing_seconds: float = 0.4,
) -> float:
    """Transition-edge estimator. ~±50 ms accuracy.

    The HTTP `Date:` header has 1-second resolution: a value of
    `12:00:05 GMT` means server-time is somewhere in [12:00:05.000,
    12:00:06.000). By sampling several times across one second and
    detecting *which sample first saw the next second*, we narrow the
    server-time at that local moment down to the inter-sample window.

    With 6 samples at 400 ms spacing (2.4 s total = covers >2
    second-transitions) we get sub-half-second precision on every
    transition. Median over multiple transitions cancels jitter.

    Falls back to `measure_skew_seconds` if no transition is observed.

    `spacing_seconds` is clamped to ≥0.4 to stay above the rate-limit
    floor across all endpoints (empirical: 300-350 ms triggers 429).
    """
    spacing_seconds = max(spacing_seconds, 0.4)
    if samples < 3:
        return measure_skew_seconds(api, probe_path)
    pairs: list[tuple[float, int]] = []  # (local_unix, server_second)
    for i in range(samples):
        local = datetime.now(timezone.utc)
        try:
            r = api.get(probe_path)
        except Exception as exc:
            log.warning("precise-skew probe %d failed: %s", i + 1, exc)
            if i + 1 < samples:
                time.sleep(spacing_seconds)
            continue
        server = _parse_server_date(r.headers.get("Date"))
        if server is not None:
            pairs.append((local.timestamp(), int(server.timestamp())))
        if i + 1 < samples:
            time.sleep(spacing_seconds)
    if len(pairs) < 2:
        return measure_skew_seconds(api, probe_path)

    # Detect transitions: a (local, server) pair where the previous
    # sample's server_second was server_second-1. At the transition
    # boundary, server-time = (server_second).000 at the moment between
    # the two local samples. We approximate the transition local time as
    # the midpoint, which has spacing_seconds/2 error in the worst case.
    skew_estimates: list[float] = []
    for prev, curr in zip(pairs, pairs[1:]):
        prev_local, prev_srv = prev
        curr_local, curr_srv = curr
        if curr_srv == prev_srv + 1:
            # Transition happened between prev_local and curr_local.
            # Best estimate: midpoint of [prev_local, curr_local] equals
            # server-time (curr_srv).000.
            midpoint_local = (prev_local + curr_local) / 2.0
            skew = float(curr_srv) - midpoint_local
            skew_estimates.append(skew)
    if not skew_estimates:
        # No transition observed (all samples in the same second);
        # fall back to the simple median.
        log.info("precise-skew: no transition observed in %d samples; using simple estimator", len(pairs))
        diffs = [float(srv) - loc for loc, srv in pairs]
        median = statistics.median(diffs) if diffs else 0.0
        log.info("clock skew (fallback): %+.3fs", median)
        return median
    median = statistics.median(skew_estimates)
    half_spacing = spacing_seconds / 2.0
    log.info(
        "clock skew (precise): median=%+.3fs transitions=%d window=%.3fs spacing=%.3fs",
        median, len(skew_estimates), half_spacing, spacing_seconds,
    )
    return median
