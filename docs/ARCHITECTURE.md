# Architecture

This document goes beyond the front-page README. It is the reference
for anyone modifying the engine, the server routing layer, or the
desktop's mode dispatch. Read [`README.md`](../README.md) first for
the elevator pitch and the user-facing flow.

## Table of contents

1. [Package layout and dependencies](#1-package-layout-and-dependencies)
2. [The enrollment lifecycle](#2-the-enrollment-lifecycle)
3. [Interface-mode request flow](#3-interface-mode-request-flow)
4. [Data ownership and flow](#4-data-ownership-and-flow)
5. [Threading and concurrency](#5-threading-and-concurrency)
6. [Configuration surface](#6-configuration-surface)
7. [Extension points](#7-extension-points)

---

## 1. Package layout and dependencies

The codebase is partitioned into three top-level packages with a
strict dependency order: `asvz_core` is pure Python; `asvz_app` and
`asvz_server` both depend on `asvz_core` but never on each other.

![Package structure](diagrams/03_package_structure.png)

Notable invariants:

- `asvz_core/**` contains zero `PyQt6` imports. This is enforced by
  the project conventions and verified by `--selftest`.
- `asvz_server/routes/**` never reaches into `asvz_app`. The desktop
  is one client among many; nothing on the server depends on the Qt
  side.
- All cross-package boundaries are at the level of dataclasses
  (`Lesson`, `Subscription`, `Attempt`, `EnrollmentResult`) and one
  thin HTTP client (`ApiClient`). Replacing the storage backend or
  the UI shell does not require touching the other packages.

---

## 2. The enrollment lifecycle

`SignupOutcome` (in `asvz_core/scheduler/worker.py`) is the *outer*
result of one scheduled fire. It has eight terminal values. Inside
each fire there is a separate, finer-grained classifier called
`EnrollmentStatus` (in `asvz_core/api/enrollment.py`) which describes
a single HTTP response and drives the retry loop.

The honest model is therefore a state machine with a `firing`
super-state that loops on per-attempt `EnrollmentStatus` outcomes
until one of them is terminal:

![Enrollment attempt state machine](diagrams/04_signup_state_machine.png)

The runner implements a time-budget guard: `poll_window_seconds` caps
each fire at five minutes. A lesson stuck in `FULL` for the whole
window terminates as `SignupOutcome.FULL`; any other retryable state
that runs out of time becomes `SignupOutcome.TIMEOUT`. The full
`SignupOutcome` enum is `SUCCESS | FULL | CLOSED | CANCELLED |
NOT_ELIGIBLE | TIMEOUT | AUTH_FAILED | ERROR` and lives in
`asvz_core/scheduler/worker.SignupOutcome`.

Defaults that drive the loop (all in `asvz_core/config.Defaults`):

| Knob                                 | Default | Effect                                              |
|--------------------------------------|---------|-----------------------------------------------------|
| `preheat_lead_seconds`               | 60      | When the scheduler thread wakes a runner            |
| `poll_window_seconds`                | 300     | Hard budget for the fire loop (TIMEOUT after this)  |
| `not_yet_retry_seconds`              | 0.5     | Spacing on `NOT_YET` and `FULL`                     |
| `retryable_error_sleep_seconds`      | 0.5     | Spacing on 5xx within auth streak                   |
| `auth_failure_streak_threshold`      | 5       | After this many consecutive 5xx, refresh the bearer |
| `max_auth_refresh_attempts`          | 1       | Token-refresh budget per fire                       |
| `rate_limit_default_cooldown_seconds`| 11      | 429 fallback when body has no number                |
| `max_concurrent_runners`             | 8       | Cap on simultaneous runner threads                  |

The 0.5 s spacing was chosen empirically as half the per-second rate
allowed by the ASVZ edge before a 429 / 10 s cooldown is triggered.

---

## 3. Interface-mode request flow

In interface mode the desktop is a thin viewer; nothing local touches
SAML or the enrollment POST. Every state-changing action is an HTTPS
call against the server's `/api/me/**` namespace, gated by a bearer
token issued at registration. The server holds the encrypted
credentials and runs the engine on the server thread pool.

The interaction proceeds in four phases:

1. **Join (one-time).** The desktop posts the server URL, join code,
   ASVZ username and ASVZ password to `POST /api/join`. The server
   runs `SamlGate.attempt` — a one-shot SAML probe against the
   chosen IdP — to verify the password is real before storing it.
   On success it Fernet-encrypts the password, mints a bearer token,
   stores `sha256(bearer)` in the `bearers` table, and returns the
   cleartext bearer once.

2. **Add subscription.** The desktop sends the seed lesson URL,
   timeframe, and tuned filter to `POST /api/me/subscriptions`. The
   server fetches the seed detail, searches `GET /Lessons` for
   siblings inside the timeframe, applies the filter, persists the
   subscription row plus every matched lesson row, and calls
   `schedule_lesson()` on each `auto_signin=1` row to push it onto
   the heap. The response contains `(id, matched_lesson_count,
   scheduled_count)`.

3. **T0 fire (autonomous).** At `T0 − preheat_lead` the
   `SignupScheduler` heap wakes. The scheduler spawns a
   `SignupRunner` thread that decrypts the user's ASVZ password,
   performs the SAML login, warms the TLS pool with a `GET
   /Lessons/{id}`, sleeps on the local clock until `enrollmentFrom`,
   fires the POST, and persists an `attempts` row. On `SUCCESS` or
   `NOT_ELIGIBLE` the row in `lessons` is updated.

4. **Desktop refresh.** The desktop polls `GET /api/me/lessons`
   every 30 s via `QTimer`; tabs repaint to reflect the newly
   enrolled rows (green) or terminal failures.

The same `/api/me/lessons/{id}/signup` and `/cancel` endpoints exist
for manual fires (the "Sign in now" / "Cancel signup" buttons in the
Lectures tab); they do a synchronous SAML+POST and stream the outcome
back.

---

## 4. Data ownership and flow

Two SQLite databases exist in different deployments — one on the
desktop in all-in-one mode, one on the server in interface mode. They
share the same `asvz_core` schema for `lessons`, `subscriptions`,
`attempts`; the server adds a `server_users` table and a hashed
bearer-tokens table.

![Lesson data lifecycle](diagrams/06_lesson_data_lifecycle.png)

For where credentials and bearer tokens sit relative to this data
(encrypted vs cleartext vs digest-only), see the
[Credentials and data ownership](../README.md#credentials-and-data-ownership)
section in the README and the rendered
[`docs/diagrams/05_credentials_data_flow.png`](diagrams/05_credentials_data_flow.png).

Columns marked with `*` exist only in the server schema (added by
`asvz_server/storage.ensure_server_schema`). The desktop schema is the
plain `asvz_core` migration. This is what makes the same `LessonsRepo`
work for both deployments: the server schema is a strict superset.

Provenance and ownership rules:

- `subscriptions` rows are written by `SubscriptionService.add_from_seed`.
  In server mode, `stamp_subscription_user` and
  `stamp_lessons_for_subscription` then attach the row to the
  authenticated `user_id`.
- `lessons` rows are written by `LessonsRepo.upsert_many` from the
  filtered search result. A single ASVZ lesson can satisfy multiple
  user subscriptions (server mode); the schema stores one row per
  `(lesson_id, user_id)` so per-user state (`auto_signin`,
  `is_enrolled`) stays independent.
- `attempts` rows are immutable history. The desktop reads them for
  the Dashboard's "Recent attempts" panel; in interface mode they are
  served through `GET /api/me/attempts` joined on `lessons.user_id`.

---

## 5. Threading and concurrency

The desktop runs three loops:

- The Qt main loop on thread 0 (qasync-attached).
- A `QThreadPool` for short-lived `QRunnable` jobs — every blocking
  HTTP call (SAML login, public lesson fetch in interface mode) is
  posted here.
- A `PeriodicSync` background thread that re-syncs lesson metadata
  every `sync_interval_seconds` (default 1800 s) in all-in-one mode.

The server runs:

- The Flask request loop (default Werkzeug threaded server in
  development; gunicorn or another WSGI host in production).
- One `SignupScheduler` daemon thread that watches the heap and
  spawns runner threads.
- Up to `max_concurrent_runners` (default 8) `SignupRunner` threads,
  each handling exactly one lesson from `T0 - preheat_lead` until a
  terminal `SignupOutcome`.

The scheduler's interlock is a `threading.Lock` plus a
`threading.Event` (`_wake`). `add(...)` calls push onto the heap and
set the event; the scheduler thread sleeps on the event with a
deadline derived from the head item's `start_at`. New additions
either wake the thread early (event set before timeout) or are picked
up on the next 5 s tick.

A `SignupRunner` never holds the scheduler lock — it spawns its own
thread and the scheduler returns immediately. The runner's only
shared state is the `ApiClient` request session, and a fresh one is
constructed per fire from a fresh SAML session, so two concurrent
fires for different users never share cookies.

---

## 6. Configuration surface

| Source                          | Lives in                              | Notes                                          |
|---------------------------------|---------------------------------------|------------------------------------------------|
| `asvz_core.config.Defaults`     | dataclass, all knobs default in code  | Single source of truth for timing constants    |
| `%APPDATA%\ASVZ_SIGN_IN\config.json` | desktop only                     | Mode (`all`/`server`/`interface`), server URL  |
| Windows Credential Manager      | desktop, all-in-one                   | ASVZ credentials via `keyring`                 |
| `/etc/asvz_server/server.env`   | server                                | Bind/port, data dir, domain, rate limit knobs  |
| `/var/lib/asvz_server/server.key` | server                              | Fernet master key (mode 600, owner `asvz`)     |
| `state.db` on each host         | desktop or server                     | Schema-versioned via `migrations.py`           |

Environment variables read by the server:

- `ASVZ_SERVER_BIND` (default `127.0.0.1`)
- `ASVZ_SERVER_PORT` (default `5180`)
- `ASVZ_SERVER_DATA_DIR`, `ASVZ_SERVER_LOG_DIR`
- `ASVZ_SERVER_KEY_PATH`, `ASVZ_SERVER_DB_PATH`
- `ASVZ_SERVER_DOMAIN`, `ASVZ_SERVER_LE_EMAIL` (for Caddy)
- `ASVZ_SERVER_RATE_LIMIT_PER_MIN` (default 20)
- `ASVZ_SERVER_MAX_BEARERS_PER_USER` (default 5)
- `ASVZ_SERVER_TRUSTED_PROXY_HOPS` (default 1; matches Caddy in front)

---

## 7. Extension points

A few seams designed for swapping or extending:

- **Custom IdP.** `asvz_core/auth/idp_resolver.py` enumerates ETH,
  Switch edu-ID, and direct ASVZ. Adding another SwitchAAI member is
  a matter of writing the form-fill recipe in `saml_login.py` and
  registering an `IdP` enum value.
- **Custom enrollment policy.** `EnrollmentClient.enroll` is the only
  caller of the ASVZ POST endpoint; subclassing it (or injecting a
  fake) replaces the entire wire format without touching the scheduler.
  The `RunnerDeps` dataclass exists for exactly this.
- **Alternate scheduler backend.** `SignupScheduler` is a plain
  in-memory heap. A persistent or distributed backend would implement
  the same `add(lesson_id, t0)` / callable-factory contract.
- **Alternate transport.** The desktop's `AppController` and
  `RemoteController` share the same signal surface (`lessons_changed`,
  `signup_finished`, `auth_state_changed`, etc.), so a third
  controller — say one talking to a gRPC server, or a local IPC — can
  be slotted in without changes to the tabs.

For the empirical reasoning behind the fire-at-T0 strategy and the
two-orders-of-magnitude difference between NTP-truth and the
HTTP-`Date` estimator on a disciplined Linux host, see
[`src/asvz_app/service_graph.py`](../src/asvz_app/service_graph.py)
where the skew-provider hierarchy is implemented and documented.
