# ASVZ_SIGN_IN

Automated enrollment for ASVZ (Akademischer Sportverband Zürich) sport
lessons. A Python desktop client (Windows, PyQt6) optionally talks to a
small self-hosted Linux server that holds your encrypted ASVZ
credentials, runs the SwissAAI / SAML SSO handshake, and fires a single
perfectly-timed enrollment POST at the exact moment registration opens
— even if the laptop is closed.

> **Personal-use tool.** ASVZ's *Fair Play* policy may technically
> prohibit any form of automation. This project exists for booking
> lessons you intend to attend on your own membership. See the
> [Disclaimer](#disclaimer) before using it.

![System overview](docs/diagrams/01_system_overview.png)

---

## Download

A pre-built Windows bundle ships with the repository:

- **[`dist/ASVZ_SIGN_IN.zip`](dist/ASVZ_SIGN_IN.zip)** — 74 MB, single
  self-contained PyInstaller `--onedir` archive. Unzip into
  `C:\Users\<you>\ASVZ_SIGN_IN\`, double-click `ASVZ_SIGN_IN.exe`. No
  Python install required; the matching `chromedriver` is bundled.

To build the binary yourself from the source tree, see
[Build from source](#build-from-source-desktop).

---

## Screenshots

All shots use fictitious "Demo …" lessons — no real signup activity
is shown.

| | |
|---|---|
| ![Dashboard](docs/screenshots/01_dashboard.png) | **Dashboard** — month calendar; green = auto-signin armed, blue = enrolled |
| ![Lectures](docs/screenshots/02_lectures.png) | **Lectures** — every matched lesson, per-row Auto toggle + Sign in now / Cancel |
| ![Sports](docs/screenshots/03_sports.png) | **Sports types** — subscriptions sidebar (right-click to delete) + matched-lesson detail |
| ![Add lecture](docs/screenshots/04_add_lecture.png) | **Add lecture** — paste an ASVZ URL, fetch, calibrate filter, subscribe |
| ![Settings](docs/screenshots/05_settings.png) | **Settings** — both server-mode (join code) and all-in-one (direct SAML) panes |

---

## How it works

The technically interesting part is the "fire-at-T0" enrollment
strategy. ASVZ exposes a JSON API on `schalter.asvz.ch` (ASP.NET /
Kestrel, hosted on the ETH Zürich `appweb26` appserver) with two
properties that constrain everything:

1. The page that displays the "Einschreibung offen" button is a SPA.
   The button transition is computed purely client-side from a
   timestamp called `enrollmentFrom` returned in the lesson JSON. There
   is no server push, no polling endpoint, no SignalR — the SPA just
   sleeps on its local clock.
2. The API rate-limits aggressively per IP: roughly three requests in
   a tight burst trips a 10-second cooldown signalled by HTTP 429.
   Adaptive polling at sub-second cadence will ban the caller within a
   second.

The right strategy is therefore the same one the SPA itself uses:
read `enrollmentFrom` once, sleep until that instant on a
well-disciplined local clock, fire one POST. Empirical measurements
from a Debian host on the SWITCH research network show
T0-to-arrival of roughly 2.5 ms over a warm TLS keep-alive
connection.

![fire-at-T0 timeline](docs/diagrams/02_fire_at_t0.png)

Each HTTP response is classified into one of eleven `EnrollmentStatus`
values: two terminal-success values (`SUCCESS`, `ALREADY_ENROLLED`),
three retry-eligible values (`NOT_YET`, `RATE_LIMITED`,
`RETRYABLE_ERROR`), and the rest terminal failures. The outer
`SignupRunner` collapses the response stream into a `SignupOutcome` —
`SUCCESS | FULL | CLOSED | CANCELLED | NOT_ELIGIBLE | TIMEOUT |
AUTH_FAILED | ERROR`:

![Enrollment attempt state machine](docs/diagrams/04_signup_state_machine.png)

---

## Architecture

Three Python packages under `src/`. `asvz_core` is the engine; it has
zero PyQt6 and zero Flask imports, and is driven equally from the
desktop's `AppController` (all-in-one mode) or from a Flask request
handler (server mode).

![Package structure](docs/diagrams/03_package_structure.png)

A deeper, narrative treatment lives in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## Modes: all-in-one vs interface

| Dimension                  | All-in-one (desktop)                  | Interface + Server                                        |
|----------------------------|---------------------------------------|-----------------------------------------------------------|
| Where SAML runs            | The desktop, on demand                | The server, at `T0 - preheat_lead` (~60 s before T0)      |
| Where the scheduler runs   | In-process, on the laptop             | On the server, in a daemon thread                         |
| Where the DB lives         | `%APPDATA%\ASVZ_SIGN_IN\state.db`     | `/var/lib/asvz_server/state.db` on the server             |
| Fernet key holder          | n/a (no credential encryption needed) | Root on the server, mode 600 (`server.key`)               |
| Behaviour with laptop off  | No fire — nothing happens             | Fire happens anyway; desktop refreshes on next connect    |
| Multi-user                 | Single user (the desktop owner)       | Many users, each with their own bearer token              |
| Public exposure            | None                                  | One HTTPS endpoint (Caddy + Let's Encrypt)                |
| Suitable for               | Quick personal use, no spare hardware | Reliable T0 firing on a 24/7 box (Pi, NAS, home server)   |

The desktop binary supports both modes. The mode picker is shown on
first run and the choice is written to
`%APPDATA%\ASVZ_SIGN_IN\config.json`.

---

## Credentials and data ownership

Where each piece of data lives, what is encrypted at rest, what is
cleartext, and what is digest-only:

![Credentials and data flow](docs/diagrams/05_credentials_data_flow.png)

Highlights:

- The desktop never stores the ASVZ password to disk in plaintext —
  Windows DPAPI (via the `keyring` library) wraps it.
- The server encrypts every user's ASVZ password with a single
  Fernet master key kept in `/var/lib/asvz_server/server.key`
  (mode 600). Loss of `server.key` is unrecoverable; back it up out
  of band before doing anything else.
- Bearer tokens are stored as their SHA-256 digest. The cleartext is
  shown to the client once at `/api/join` time and is not recoverable
  from the database.

---

## Quickstart

### All-in-one (desktop only)

1. Unzip `dist/ASVZ_SIGN_IN.zip` (or run `ASVZ_SIGN_IN.exe` from the
   unzipped folder).
2. On the first-run dialog, pick **All-in-one**.
3. In **Settings**, enter ASVZ username + password, pick the IdP
   (ETH, Switch edu-ID, or direct ASVZ), and click **Sign in to ASVZ**.
4. In **Add lecture**, paste a URL like
   `https://schalter.asvz.ch/tn/lessons/123456`, tune the filter, click
   **Add subscription**.

The match preview shows how many lessons each toggle change keeps in
the set. Lessons appear on the dashboard calendar in blue
("scheduled") and turn green after a successful enrollment.

Google Chrome or Microsoft Edge must be installed on the host. The
matching `chromedriver` is bundled inside the .exe.

### Interface mode against a self-hosted server

1. Deploy the server on a 24/7 Debian or Ubuntu box (see
   [Server deployment](#server-deployment) below). Note the printed
   `admin_password` and `join_code`.
2. On the desktop, run the .exe and pick **Interface**.
3. Point the desktop at your server URL and complete **Join** with
   the join code + your ASVZ username/password — the server validates
   the credentials by performing a one-shot SAML probe before issuing
   a bearer token.
4. Add subscriptions exactly as in all-in-one mode. The server stores
   the encrypted ASVZ password and runs every fire-at-T0 itself.

---

## Build from source (desktop)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest -q

python -m asvz_app.main --selftest
python -m asvz_app.main
```

Build the distributable .exe:

```powershell
pyinstaller build.spec --noconfirm
```

Output: `dist\ASVZ_SIGN_IN\ASVZ_SIGN_IN.exe` (a single `--onedir`
bundle). The same binary serves all three modes; pass
`--mode=all|server|interface` to override the saved choice.

---

## Server deployment

The server is a small Flask app behind Caddy (which terminates TLS
with Let's Encrypt) running under systemd as the unprivileged `asvz`
user. The repository ships an opinionated one-shot installer for
Debian and Ubuntu:

```bash
sudo ./deploy/install.sh             # interactive
sudo ./deploy/install.sh --dry-run   # print actions, don't execute
```

What it does, in order:

- Installs `python3.11+`, `chromium`, `chromium-driver`, `caddy`,
  `ufw`.
- Creates the `asvz` system user with `/var/lib/asvz_server` as its
  data directory.
- Sets up a venv in `/opt/asvz_server/venv` and installs the package.
- Mints the admin password, join code, and Fernet master key.
- Writes `/etc/asvz_server/server.env`, the Caddy site config in
  `/etc/caddy/conf.d/`, the systemd unit, and a fail2ban filter.
- Optionally enables UFW with `allow 443/tcp` and `deny 5180/tcp` so
  the Flask socket is only reachable through Caddy.
- Probes `https://<your-domain>/api/health` to verify the cert was
  issued and the daemon is healthy.

On success the installer prints, once, on stdout:

```
URL            : https://<your-domain>
admin_password : <bcrypt-protected secret, shown only at install time>
join_code      : <shared secret for client registration>
fernet key     : /var/lib/asvz_server/server.key
```

Keep `admin_password` and `join_code` in a password manager.
`server.key` is required to decrypt stored ASVZ passwords — back it up
out of band before anything else.

Rollback is automatic on installer failure (everything created is
removed) and `deploy/uninstall.sh` exists for clean teardown.

---

## Tests

```bash
pytest -q                  # full suite
pytest tests/asvz_core -q  # engine only, fast
pytest tests/asvz_server   # server routes
```

The suite has ~485 passing tests. A small handful of known-failing
tests cover Qt object lifecycle in tray tests and an order-dependent
SQLite-threading flake; none of them affect the fire-at-T0 hot path.

---

## Reliability

What survives a server restart (e.g. systemd reload, kernel upgrade):

- All scheduled lessons. On startup `schedule_pending_lessons` scans
  the `lessons` table for rows with `auto_signin=1`, `is_enrolled=0`,
  `cancelled=0`, `enrollment_until > now`, and pushes each onto the
  scheduler heap.
- Past-T0 lessons whose enrollment window is still open. The
  `SignupRunner` detects a past T0, skips its sleep, and fires
  immediately.
- Admin password, join code, per-user bearer tokens, encrypted ASVZ
  credentials.

What does *not* survive:

- An in-flight `SignupRunner` thread mid-attempt. After restart the
  lesson is re-armed. If the previous attempt already succeeded, the
  re-fire returns `ALREADY_ENROLLED` — which the runner classifies as
  success. Enrollment POSTs are therefore idempotent from the
  client's perspective.
- Any in-memory clock-skew measurements. On a Linux server with
  healthy NTP the runner uses `skew_seconds=0` and trusts local NTP
  discipline (±2 ms vs UTC on a properly synced host).

---

## Security and threat model

What is encrypted:

- **ASVZ passwords** are Fernet-encrypted at rest in the server's
  SQLite database. The symmetric key lives in
  `/var/lib/asvz_server/server.key`, mode 600, owned by `asvz`.
- **Bearer tokens** for clients are issued at registration and stored
  as their SHA-256 digest only. The cleartext token is shown to the
  client once and is not recoverable from the database.
- **Network traffic** between desktop and server is TLS only when
  routed through Caddy (the recommended deployment); the raw Flask
  socket on `127.0.0.1:5180` is plaintext and should not be exposed.

What is not encrypted:

- Lesson metadata, subscription filters, attempt logs (outcome,
  HTTP status, fired-at timestamp).
- The `admin_password` in `state.db` is salted+hashed, but the
  initial cleartext is printed once on installer stdout — handle it
  accordingly.

Who can see what:

- An attacker with **read access to the server DB only** (e.g. a
  stolen backup) sees encrypted ASVZ passwords (useless without
  `server.key`), bearer token hashes (cannot replay without the
  cleartext), and lesson history.
- An attacker with **root on the server** sees everything: they hold
  the Fernet key and can decrypt every user's ASVZ password.
  Treat the server as a single-tenant trust boundary.
- The **`/api/join` flow** verifies the caller's ASVZ credentials via
  a real SAML probe before issuing a bearer, so a leaked join code
  alone does not grant access.
- The Flask app sits behind `ProxyFix` and a rate limiter (default
  20 req/min per identity); abusive clients meet a fail2ban filter
  configured by the installer.

There is no telemetry, no analytics, no third-party SDK. The only
outbound network destinations are the SAML IdP the user chose, ASVZ
infrastructure (`auth.asvz.ch`, `schalter.asvz.ch`, `asvz.ch`), and —
during installation — the Debian and Let's Encrypt repositories.

---

## Project layout

- [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md) — step-by-step user manual
- [`docs/USER_GUIDE_TROUBLESHOOTING.md`](docs/USER_GUIDE_TROUBLESHOOTING.md) — fixes for common problems
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — deep-dive architecture
- [`docs/diagrams/`](docs/diagrams/) — rendered system diagrams + DOT sources
- [`src/asvz_core/`](src/asvz_core/) — pure-Python engine
- [`src/asvz_server/`](src/asvz_server/) — Flask daemon
- [`src/asvz_app/`](src/asvz_app/) — PyQt6 desktop
- [`tests/`](tests/) — pytest suite
- [`build.spec`](build.spec) — PyInstaller configuration
- [`deploy/install.sh`](deploy/install.sh) — Debian/Ubuntu server installer
- [`dist/ASVZ_SIGN_IN.zip`](dist/ASVZ_SIGN_IN.zip) — pre-built Windows bundle

---

## Disclaimer

ASVZ has previously asked authors of similar tools to discontinue
distribution. Its *Fair Play* policy may technically prohibit any
automation. Using this tool to sign yourself into lessons you intend
to attend is fine in spirit; using it to grab spots you will not
attend is not. The user is responsible for ensuring their use
respects ASVZ's rules and other members' fair access.

---

## License

Personal use only. Redistribution, commercial use, or hosting as a
service is not granted.

---

_Fueled by passion and a lot of mate._
