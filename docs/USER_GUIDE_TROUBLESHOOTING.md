# ASVZ_SIGN_IN — Troubleshooting

Common problems and how to fix them. The main user manual is
`USER_GUIDE.md`.

## Sign-in fails

Symptom: the Settings tab status label flips to
`Sign-in failed — see log tail.` after you click **Sign in to ASVZ**.

Check, in order:

1. **Wrong credentials.** Click **Update** next to Username and
   Password and re-enter them. The bot uses exactly what you typed —
   it does not normalise or trim. Try the same credentials in your
   browser at <https://schalter.asvz.ch> first to confirm they work.
2. **Wrong Identity Provider.** ETH members must pick **ETH**;
   everyone else picks **Switch edu-ID** (UZH, ZHAW, FHNW, USZ, ETH
   alumni who have moved to edu-ID). **Direct ASVZ** is only for
   accounts created at ASVZ that do not use SwitchEdu.
3. **No internet.** The bot needs to reach `auth.switch.ch`,
   `aai.ethz.ch` (for ETH), and `auth.asvz.ch`. A captive portal or
   corporate proxy will block the SAML flow.
4. **No browser installed.** Selenium needs Chrome or Edge. Install
   one of them. Edge is preinstalled on Windows 10+ — if it is also
   missing, the log tail will say
   `No supported browser found. Install Google Chrome or
   Microsoft Edge.`
5. **Stale bundled chromedriver.** If your local Chrome auto-updated
   to a major version newer than the one in the bundle, click
   **Sign in to ASVZ** — the bot falls back to `webdriver-manager`
   which downloads a matching driver on demand. Requires internet.

## Calendar is empty

Symptom: the Dashboard month grid renders with no chips. Today and
Tomorrow lists show `(none)`.

Cause: there are no lessons in the local database yet — you have not
added a subscription.

Fix: go to **Add lecture**, paste a lesson URL, click **Fetch**,
adjust the filter, click **Add subscription**. The Dashboard refreshes
automatically.

## Lesson shows the wrong time (e.g. 09:50 instead of 11:50)

Symptom: a lesson card or row shows a time two hours earlier than the
ASVZ website.

Cause: a bug in versions before **2026-05-08** rendered UTC times
instead of CEST. Fixed in `widgets/lecture_card.py` v0.3.0; all UI
times are now converted to **Europe/Zurich** before formatting.

Fix: update to the post-2026-05-08 build. The fix is also in the
.exe rebuilt that day.

## Windows Defender blocks the .exe

Symptom: SmartScreen says "Windows protected your PC" or Defender
quarantines the .exe.

Cause: PyInstaller-packed Windows binaries are a known false-positive
trigger for several AV engines. The build uses `--onedir` (not
`--onefile`) specifically to reduce this. There is no malware in the
binary.

Fix:

- SmartScreen prompt → click **More info** → **Run anyway**.
- Defender quarantine → Windows Security → Protection history → find
  the `ASVZ_SIGN_IN.exe` entry → **Allow**.
- Persistent quarantine → add the `dist\ASVZ_SIGN_IN` folder as an
  exclusion in Windows Security → Virus & threat protection → Manage
  settings → Exclusions.

If you build the .exe yourself with `pyinstaller build.spec
--noconfirm`, code-signing the result with your own certificate
removes the prompt.

## "Add subscription" button does nothing

Symptom: pasting a URL, clicking Fetch, and clicking Add subscription
silently returns. No row appears anywhere.

Cause: a wiring bug in versions before **2026-05-08** — the Fetch
button was not connected to the controller. Fixed in
`tabs/add_lecture_tab.py` v0.3.0 and `app_controller.py` v0.4.0.

Fix: update to the post-2026-05-08 build.

## Subscription matches every Saturday lesson

Symptom: adding a Volleyball Mon 18:00 Polyterrasse subscription
yields ~80+ matched lessons, including unrelated sports.

Cause: a wiring bug in versions before **2026-05-08** — the filter
toggles were ignored and an empty filter (matches everything) was
sent to the subscription service. Fixed in `app_controller.py`
v0.4.0.

Fix: update to the post-2026-05-08 build. After updating, delete the
over-broad subscription and add it again.

## Settings tab keeps saying "dispatched (watch the log tail)"

Symptom: clicking **Sign in to ASVZ** appears to work but the status
label never updates.

Cause: a wiring bug in versions before **2026-05-08** — the controller
emitted `auth_state_changed` but no slot listened. Fixed in
`tabs/settings_tab.py` v0.4.0.

Fix: update to the post-2026-05-08 build.

## High-DPI display: bottom of the window is hidden

Symptom: at 200% display scaling on a tall screen the **Settings**
nav entry sits under the taskbar.

Cause: default geometry `1200x760` logical = `2400x1520` physical at
200% DPI, which exceeds the working area on a 2880x1800 screen.

Fix: drag the title bar and resize the window to a smaller size; the
new size is remembered. A future build will clamp the initial size to
the working area.

## Mode picker reopens after closing with X

Symptom: closing the first-run mode dialog with the title-bar **X**
saves `{"mode": "all"}` and the picker may reappear on the next
launch.

Cause: the dialog defaults to `MODE_ALL` even when no button is
clicked.

Fix: always click **All-in-one**, **Server**, or **Interface**
explicitly on first run rather than closing with X.

## Known issues (not yet fixed)

These were surfaced during the 2026-05-08 verification pass and are
tracked for a future release:

- **Tray "pause auto-signin"** is a log-only stub; the menu item
  appears but is not plumbed to the scheduler.
- **`LoginDialog`** in `windows/login_dialog.py` is dead code; the
  Settings tab uses inline widgets for sign-in instead.
- **Interface client `subscription_added`** always emits `0` because
  the server route returns `{"echo": {...}}` without an `id` field.
  Cosmetic; no exception.
- **Mode picker default behaviour on close-X** (see above).
- **High-DPI window clamping** (see above).
- **`_resolve_mode` ghost** — earliest .exe runs after editing
  `config.json` may still hit the mode picker once before honouring
  the new value.

If you hit something not listed here, check the **Log Tail** under
Settings, then `%APPDATA%\ASVZ_SIGN_IN\logs\app.log` and
`crash.log` for the full traceback.
