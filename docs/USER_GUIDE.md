# ASVZ_SIGN_IN — User Guide

This guide walks through every screen and every workflow. For known
problems and fixes, see `USER_GUIDE_TROUBLESHOOTING.md`.

Sections: Getting started · Settings · Add lecture · Calendar legend
· Sports types · Lectures · Dashboard · Server mode.

## Getting started

### Download and first run

1. Grab the latest `ASVZ_SIGN_IN` folder. Keep the whole folder
   together — the .exe loads resources from sibling files.
2. Double-click `ASVZ_SIGN_IN.exe`.
3. The first-run **Mode picker** offers three buttons:
   - **All-in-one** — everything runs locally on this machine.
   - **Server** — this machine becomes a headless daemon other
     machines connect to.
   - **Interface** — this machine is a thin client; you configure a
     server URL afterwards.
4. Pick **All-in-one** for the standard desktop experience.
5. The choice is saved to `%APPDATA%\ASVZ_SIGN_IN\config.json`.

### Browser requirement

The headless SAML login uses Selenium against **Google Chrome** or
**Microsoft Edge** (preinstalled on Windows 10+). The .exe ships with
a bundled `chromedriver`, so Chrome works fully offline; Edge is the
automatic fallback.

## Settings tab

Where you wire up the bot. Every field is persisted between runs.

- **Username / Password** — click **Update** next to either. Stored
  in **Windows Credential Manager** under service `asvz_sign_in`,
  keys `switch_username` / `switch_password`. **Forget** removes both.
- **Identity Provider**:
  - **ETH** — for ETH Zürich members.
  - **Switch edu-ID** — for UZH, ZHAW, FHNW, USZ, ETH alumni on
    edu-ID, and anyone else with an edu-ID.
  - **Direct ASVZ** — accounts created directly with ASVZ.
- **Default Timeframe** — pre-fills new subscriptions in **Add
  lecture**. Examples: `4 weeks`, `2 weeks`, `until 30 June`,
  `until 2026-07-01`.
- **Default Filter** — toggle row pre-applied to new subscriptions.
- **Clock Drift** → **Check Clock**. Compares local clock to
  `pool.ntp.org`. Drift > 0.5 s causes near-`T0` misfires; sync the
  system clock if the status reads "drift > 0.5s".
- **Sign in to ASVZ** — captures a fresh bearer. A headless browser
  runs the SAML flow with the credentials above. Status label flips
  through `signing in…` → `dispatched (watch the log tail)` →
  `Sign-in succeeded — bearer cached.` (or `Sign-in failed`). Bearer
  typically lasts 1–8 h.
- **Log Tail** — read-only view of the last 200 lines of `app.log`,
  refreshed every two seconds while the tab is visible.

## Add lecture tab

Where new subscriptions are born.

### Step 1 — Paste a lesson URL

Find a lesson on `https://schalter.asvz.ch`. Copy the URL
(`https://schalter.asvz.ch/tn/lessons/731793`) into the **Lesson URL**
field. Click **Fetch**.

The bot calls the public ASVZ API and shows a preview card: sport
name, weekday, time, location.

### Step 2 — Set the timeframe

Default is whatever you set as **Default Timeframe** in Settings.
Accepted: `N days`, `N weeks`, `N months`, `until YYYY-MM-DD`,
`until 30 June`.

### Step 3 — Calibrate the filter

The **Filter** row has five toggles, pre-filled from the seed lesson:

- **Sport** — match by sport name (Volleyball, Kondi, Badminton…).
- **Weekday** — match by day of week (Mon, Tue…).
- **Start Time** — match by exact start time (e.g. 18:00).
- **Location** — match by facility (Polyterrasse, Hönggerberg…).
- **Title** — match by free-text substring of the lesson title.

Toggle a switch **off** to loosen that field — it becomes "any". For
example: turning **Location** off matches the same Volleyball Mon
18:00 in every facility, not just the seed location. The label on
each switch shows the seed value when on.

### Step 4 — Auto sign-in by default

The big switch under the filter. **On** (green) means every matched
lesson will be auto-signed-in when its registration window opens.
**Off** (grey) means the lessons are tracked but you must hit
**Sign in now** manually for each.

### Step 5 — Add subscription

Click **Add subscription**. The bot:

1. Resolves matching lessons over the timeframe (the public
   `event_search` endpoint, paged until the end date is reached).
2. Persists the subscription and matched lessons to SQLite.
3. Refreshes the Dashboard, Sports types, and Lectures tabs.

If anything goes wrong, an error message appears in red below the
**Add subscription** button.

## Calendar legend

The Dashboard's month grid shows up to two lesson chips per day. Each
chip's left border colour reflects intent and status:

| Colour | Meaning                                                                  |
|--------|---------------------------------------------------------------------------|
| GREEN  | Will be signed in (auto-signin **on**, or already enrolled successfully)  |
| GREY   | Manual only (auto-signin **off**) **or** the lesson was cancelled         |
| BLUE   | A signup is currently scheduled to fire                                   |
| RED    | Signup attempt failed                                                     |

(Source of truth: `widgets/event_calendar.py::_color_for`.)

If a day has more than two lessons, a **+N more** label appears under
the visible chips; click the day cell to load that day's full list
into the **Today** panel on the right.

## Sports types tab

Per-subscription view. Useful when you want to deselect "actually I'm
out of town that week" for a single instance without dropping the
whole subscription.

- **Top list** — every subscription. Each row reads
  `<sport> <weekday> <time> <location>, until <timeframe_end>`.
- **Bottom list** — every matched lesson for the currently selected
  subscription, rendered as a `LectureCard` (title, time, location,
  status pill).

Click a subscription to load its lessons into the bottom list.

## Lectures tab

The complete picture of every lesson the bot is tracking, grouped by
sport. Columns:

- **Sport** — heading of each group.
- **Time** — weekday + start time (Europe/Zurich).
- **Location** — facility name.
- **Status** — `pending`, `signed_up`, `failed`, `full`,
  `cancelled`, `scheduled`, `skipped`.
- **Auto** — toggle. Flipping it writes back to the database
  immediately.
- **Action** — context-sensitive button (`Sign in now` or
  `Cancel signup`).

Use this tab to fire one-off signups outside the auto schedule, or to
cancel an enrollment you no longer want.

## Dashboard tab

Two columns.

### Left — month calendar

Custom 7-column grid for the current month. Cells are click-targets
that load the day's lessons into the **Today** list on the right.
Chip colours follow the [calendar legend](#calendar-legend).

### Right — three rolling lists

- **Today** — every lesson whose start date matches today (CEST).
- **Tomorrow** — every lesson tomorrow.
- **Recent Attempts** — placeholder for the most recent signup
  attempts; populated by future versions of `attempts_repo`.

All times displayed are converted to **Europe/Zurich** even though
the API serves UTC.

## Server mode quick start

You want a Pi (or any always-on machine) to run the signup engine
24/7 while your laptop just shows the UI.

### On the Pi

1. Install Python 3.11+, Chrome or Chromium, and clone the repo.
2. `pip install -e ".[dev]"`.
3. Launch:

   ```bash
   python -m asvz_app.main --mode=server
   ```

4. The first start logs a one-line **bootstrap admin token**:

   ```
   FIRST-RUN ADMIN TOKEN (save this): <hex>
   ```

   Save it; it is not shown again.
5. The Flask daemon binds to `0.0.0.0:5180` by default. Server mode
   is **headless**: no GUI is launched on the host.

### On the laptop

1. Open `%APPDATA%\ASVZ_SIGN_IN\config.json` and add:

   ```json
   {
     "mode": "interface",
     "server_url": "http://pi.local:5180",
     "server_token": "<your bearer token>"
   }
   ```

2. Issue a per-user bearer over HTTP from any client that has the
   admin token (POST `/api/users`, then GET back the token).
3. Launch the .exe. The five-tab UI appears; every action is now an
   HTTP call against the Pi.

For LAN deployments HTTP is fine. Put a TLS-terminating reverse
proxy in front of the daemon if it is reachable over the public
Internet.

## Server mode (slice 2)

### What server mode is

Server mode lets a single always-on Ubuntu or Debian box run the
signup engine 24/7 on behalf of a small group. The box holds the
SAML bearers and the SQLite database; friends connect from the
Windows app in **interface** mode using a shared **join code**, then
authenticate with their personal ASVZ login. One box, many users,
one shared signup queue.

### Prerequisites

- Ubuntu 22.04 LTS or Debian 12 (or a compatible derivative).
- A public DNS name pointing at the box (DuckDNS, Cloudflare, your
  own zone — anything that resolves over the public Internet).
- Port 443 reachable from the Internet. On a home router this means
  forwarding TCP/443 to the box's LAN address.
- Root SSH access to the box (the installer runs as root).

### Install procedure

1. Get the repo onto the server. Easiest is a private clone:

   ```bash
   git clone <private repo url> /tmp/asvz_sign_in
   cd /tmp/asvz_sign_in
   ```

   `scp -r` from a workstation works equally well.

2. Run the installer as root:

   ```bash
   sudo bash deploy/install.sh
   ```

   The installer prompts for two values:

   - **DOMAIN** — the public DNS name for the box, e.g.
     `your-server.example.com`.
   - **EMAIL** — the contact email used for the Let's Encrypt
     certificate request.

   It then provisions a dedicated `asvz` system user, installs the
   server package into `/opt/asvz_server`, generates the Fernet
   master key, fetches a TLS certificate, and starts the
   `asvz-server.service` unit.

3. At the end of a successful install, the script prints three
   things to the terminal:

   - the **admin password** (used by the operator CLI),
   - the **join code** (shared with friends so they can register a
     client),
   - the path to the **Fernet key file** (`server.key`).

   Save the admin password and join code to a password manager
   immediately — they are not shown again. Back up `server.key`
   off-box. **If `server.key` is lost, every stored ASVZ credential
   becomes unrecoverable** and each user has to re-enter their ASVZ
   login.

### Connecting from the Windows app (slice 5a, planned)

The interface-mode UI does not yet expose the **Settings → Server**
pane that pastes a server URL plus join code into the running
client. That work is tracked under slice 5a. For the v0.2 server
release, the interface client is exercised over the wire via `curl`
and the helper script `asvz_app/remote_controller.py`.

Once slice 5a lands, the day-to-day flow becomes: paste the server
URL and join code into Settings → Server, hit **Register**, then
enter the personal ASVZ username and password as usual. From then
on the Windows app is a thin client and the server does the work.

### Day-2 ops

All operator commands run on the server, as the `asvz` user, against
the package's CLI module:

```bash
sudo -u asvz /opt/asvz_server/venv/bin/python -m asvz_server status
sudo -u asvz /opt/asvz_server/venv/bin/python -m asvz_server users list
sudo -u asvz /opt/asvz_server/venv/bin/python -m asvz_server users revoke <name>
sudo -u asvz /opt/asvz_server/venv/bin/python -m asvz_server bearers list <name>
sudo -u asvz /opt/asvz_server/venv/bin/python -m asvz_server set-join-code
sudo -u asvz /opt/asvz_server/venv/bin/python -m asvz_server set-admin-password
sudo -u asvz /opt/asvz_server/venv/bin/python -m asvz_server rotate-key
```

- `status` — daemon health, current bearer count, last signup result.
- `users list` / `users revoke <name>` — show registered clients
  and kick one out (revokes their device token).
- `bearers list <name>` — inspect cached SAML bearers per user.
- `set-join-code` — rotate the shared join code; old code stops
  working immediately, existing clients keep running.
- `set-admin-password` — rotate the admin password; revokes all
  active admin sessions.
- `rotate-key` — generate a new Fernet master key and re-encrypt
  every stored credential atomically. The old key file is renamed
  with a timestamp suffix; keep it until you have confirmed
  everything still works, then delete.

### Trust boundary

The server stores ASVZ passwords encrypted at rest with a Fernet
master key that lives on the same box. A root-level compromise of
the server reads them in plaintext — the encryption protects against
disk theft and offline backups, not against an attacker who has
already taken over the host. Self-host accordingly: keep the box
patched, restrict SSH, and do not invite people you do not trust to
register. The repo is intended for a small group of trusted friends,
not public distribution.

### Uninstall

To remove the server package while keeping data on disk (so a
re-install picks up where this one left off):

```bash
sudo bash deploy/uninstall.sh
```

To wipe everything — service unit, package, database, Fernet key,
TLS certs:

```bash
sudo bash deploy/uninstall.sh --purge
```

Without `--purge`, `/var/lib/asvz_server` (database, `server.key`,
join code, admin password hash) stays on disk. Re-running
`install.sh` afterwards reuses those secrets instead of generating
new ones.
