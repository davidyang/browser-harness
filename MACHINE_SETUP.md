# Local setup: persistent Brave automation instances

This branch keeps Browser Harness core code aligned with upstream `main` and
adds a machine layer for David's Macs:

- persistent, non-default Brave profiles selected by logical instance name;
- command-line remote debugging on loopback, avoiding the permission popup;
- a sentinel tab that keeps the automation window alive;
- one Brave process and one daemon per instance, with each agent an upstream
  `BH_OWNER` on that daemon;
- background launches, so the automation browser does not take focus; and
- a repository-owned `agent-workspace` linked into the machine configuration.

## Difference from upstream main

Upstream owns CDP transport, tab ownership, and daemon recovery. Since the
December 2026 merge, upstream runs one daemon per browser and keeps each
agent's tabs separate by owner (`BH_OWNER`). `release_tabs()` closes only that
owner's unmarked tabs, and the daemon refuses to act on another owner's tab.
That replaced this branch's per-agent daemons, `owned-targets.json`
bookkeeping, `close_extra_tabs()` guard, and instance-labelled title marker.

One core patch remains, in `src/browser_harness/daemon.py`: `DEFAULT_DOMAINS`
does not enable Runtime (see "Bot checks and Cloudflare challenges"). It is a
candidate for upstream.

This branch also adds:

| File | Responsibility |
|---|---|
| `agent-workspace/bin/launch-brave` | Idempotently launch the dedicated Brave profile in the background on a dynamic loopback port |
| `agent-workspace/bin/bh-agent` | Select an instance, set its daemon and the agent's owner name, expose `--stop` and scoped restart |
| `agent-workspace/browser_instance.py` | Resolve profiles/endpoints and verify exact process ownership |
| `agent-workspace/sentinel.html` | Keep the automation window anchored |
| `agent-workspace/agent_helpers.py` | Recover the sentinel and foreground Cloudflare challenges |
| `scripts/install-local-brave.sh` | Link the shared workspace and archive obsolete local setup |
| `SKILL.md` | Require agents on David's Macs to use the named wrapper |

## State placement

| State | Location |
|---|---|
| Shared helper source, wrapper, launcher, sentinel | This Git repository |
| Browser Harness workspace entry point | `~/.config/browser-harness/agent-workspace` symlink |
| Default shared profile and login state | `~/Library/Application Support/BraveSoftware/Brave-Browser-Automation` |
| Named instance profiles and login state | `~/Library/Application Support/BraveSoftware/Brave-Browser-Automation-Instances/<instance>` |
| Instance restart and sentinel locks | Beside each profile: `.<profile>.browser-harness.lock`, `.<profile>.sentinel.lock` |
| Daemon sockets, pid files, and logs (`brave-<instance>`) | Upstream defaults: `~/.config/browser-harness/runtime` and `tmp` |
| Migration backups | `~/Library/Application Support/browser-harness/migration-backups` |

Runtime state stays out of `/private/tmp`. macOS deletes files there after
three days without access. Before the December 2026 merge, that removed live
daemons' sockets and pid files, and seven daemons ran orphaned for up to 18 days.

The Brave profile is never placed in Dropbox or Git.

Two running Brave processes never use the same profile directory. A persistent
instance keeps its own authentication through restarts; authenticating a new
instance is a one-time provisioning step unless the site expires the session.

## Install on a Mac

Install the editable package from this checkout, then install the machine layer:

```bash
uv tool install --python 3.12 --force --editable ~/dev/browser-harness
~/dev/browser-harness/scripts/install-local-brave.sh --dry-run
~/dev/browser-harness/scripts/install-local-brave.sh
```

The installer preserves replaced configuration in a timestamped local backup.
It does not delete the prior browser profile.

## Agent use

Give each concurrent task a unique, stable name. The name becomes the
agent's `BH_OWNER` on the instance daemon (`brave-shared` by default):

```bash
bh-agent research-a <<'PY'
new_tab("https://example.com")
wait_for_load()
print(page_info())
PY
```

Reuse that name for later calls in the same task. When the task is complete:

```bash
bh-agent research-a --stop
```

`--stop` calls upstream `release_tabs()` as that owner. It closes the unmarked
tabs the agent opened and gives back tabs it took. It does not close Brave,
the sentinel, the daemon, another agent's tab, or a tab marked with
`mark_tab()`. Upstream also releases an owner that stays idle for 30 minutes,
leaving its tabs open, so an agent that forgets `--stop` still leaves tabs
behind.

For an automation, add a stable instance name distinct from the agent name:

```bash
bh-agent amazon-returns --instance amazon-personal <<'PY'
print(page_info())
PY
```

Restart plans are read-only:

```bash
bh-agent recovery --instance amazon-personal --restart-instance --dry-run
```

A real restart stops the instance daemon first, because it serves every agent
on that Brave.

`bh-agent` sets `BH_TELEMETRY=0` unless the caller already set `BH_TELEMETRY`.
Upstream telemetry, run reports, and feedback are opt-out and otherwise send
usage events to Browser Use's PostHog.

## Verification

```bash
bh-agent verify-a <<'PY'
new_tab("https://example.com")
print(current_tab())
PY

bh-agent verify-b <<'PY'
new_tab("https://example.org")
print([(t["owner"], t["url"]) for t in list_tabs()])
PY

bh-agent verify-a --stop
bh-agent verify-b --stop
```

Expected behavior:

- Brave starts automatically, in the background, without a remote-debugging prompt.
- Exactly one sentinel remains available.
- `verify-b` sees its own tab as `"you"` and `verify-a`'s tab as `"taken"`.
- stopping `verify-a` does not affect `verify-b`.
- stopping both leaves Brave, the sentinel, and the `brave-shared` daemon running.

## Login persistence

Each instance always reopens the same user-data directory. `launch-brave`
deletes only tab-session files, never cookies, local storage, or IndexedDB.
Measured 2026-12-02 on scratch profiles under Brave 158:

| Login state | Survives a Brave relaunch? |
|---|---|
| Persistent cookie (has an expiry; "remember me" logins) | Yes |
| Session-only cookie (no expiry) | No. Only a Brave restart drops it; daily runs against a running Brave keep it. |
| Cookies written by an older Brave major version, on the first launch under a newer one | **No (one-time loss)** |

The last row is the important one. On the laptop (`dy-mb-pro-14`), Brave
updated itself from 155 to 158 on 2026-11-24. The shared profile's first launch
under 158 (2026-12-01 11:18) left none of its earlier cookies.

Cause, measured 2026-12-02 on copies of pre-158 profiles: Brave 158 enables the
Chromium feature `KeychainKeyProviderUserDataDirProtection`. For a custom
`--user-data-dir`, which every automation profile uses, it does not decrypt
cookies stored with the `v10` prefix (the `Brave Safe Storage` Keychain key).
The first cookie read then deletes them silently, with no log line, and new
cookies are written as `v11`.

| Launch of a copied profile with 19 `v10` cookies | Result |
|---|---|
| Brave 158 defaults | 0 cookies left |
| `--disable-features=UseKeychainKeyProvider` (with or without the next flag) | 0 cookies left |
| `--disable-features=KeychainKeyProviderUserDataDirProtection` | `v10` cookies readable; new cookies written as `v10`; they survive relaunches |

`launch-brave` passes `--disable-features=KeychainKeyProviderUserDataDirProtection`.
Older Brave versions ignore the unknown feature name.

The two formats are mutually exclusive. One launch without the flag wipes every
`v10` cookie. Its `v11` cookies are then wiped by the next launch with the flag.
So:

- Launch automation profiles only through `launch-brave` (`bh-agent`). Never
  open one with a plain `open -a` or by double-clicking.
- Deploy this launcher to a machine **before** Brave updates past 157 there,
  and restart each running instance through `bh-agent ... --restart-instance`.
- A Brave update that drops this feature switch would bring the loss back.
  After any Brave update, compare each profile's cookie count before and after
  its first launch (copy `<profile>/Default/Cookies` first; Brave holds it open).
  The fallback is to export cookies over CDP (`Storage.getCookies`) before the
  update and restore them with `Storage.setCookies` after it.

Disabling the feature restores pre-158 behavior. It does not weaken anything
an attacker could not already do: any process that can launch Brave can pass
the same switch.

State on 2026-12-02:

- Laptop: `ebay`, `healthchecks`, `meural-render`, and `sketchfab` still had
  `v10` cookies and keep them under the new launcher. The shared profile had
  only three `v11` `lwl.gg` dev-app cookies, which its next relaunch drops.
- Jarvis (`jarvismac`) ran Brave 153 with every profile on `v10`, and got
  this launcher on 2026-12-02.

Verified on Jarvis, 2026-12-05, after Brave updated from 153 to 158.1.100.62.
Each profile was launched through `bh-agent` and then compared with a backup
taken just before:

| Profile | `v10` cookies on disk before / after | Live over CDP | Unexpired in backup |
|---|---|---|---|
| shared | 176 / 176 | 153 | 153 |
| chase-personal | 76 / 76 | 68 | 68 |
| amazon-laura | 20 / 20 | 17 | 17 |
| x-personal | 16 / 16 | 15 | 15 |
| amazon-personal | 14 / 14 | 12 | 12 |

The live count leaves out expired cookies, so the last two columns must match.
In SQLite, compare `expires_utc` with `cast(strftime('%s','now') as integer)`.
Without the cast, a number compares as smaller than text, and every cookie
looks expired. The backups are in
`~/Library/Application Support/browser-harness/cookie-backups/20261205-pre158`
on Jarvis.

The personal Brave profile in the default folder (`Brave-Browser`) kept its
`v10` cookies under 158 without the flag. The protection applies only to a
custom `--user-data-dir`.

The update itself appeared to loop ("stuck looping in the update") until
every automation instance had quit. All instances run from the same
`/Applications/Brave Browser.app`, and the 158 framework had been staged since
2026-12-02. That the running instances blocked the install is a likely but
unconfirmed cause. Before updating Brave, stop every instance (no agent
mid-task), update, then relaunch each through `bh-agent`.

Every scheduled automation still needs a logged-out check that reports a
human-needed state. The Amazon automation's `needs_human` outcome and
`login --fill` (credentials from a Chief secrets profile) are the pattern.

## Bot checks and Cloudflare challenges

Symptom (October 2026): Cloudflare "Verify you are human" pages repeated even
after David clicked the checkbox, on several sites, including padlet.com
(which already has Shields down in this profile).

The likely cause is two page-visible automation signals. Both were measured in
scratch Brave 1.96 / Chromium 154 instances against
deviceandbrowserinfo.com/are_you_a_bot, bot.sannysoft.com, and
bot-detector.rebrowser.net, varying one setting at a time. Verified on
2026-10-07: after restarting the shared instance with both fixes,
`navigator.webdriver` was false and David's single click on padlet.com's
challenge passed (before the fixes it looped):

| Signal | Source | Fix |
|---|---|---|
| `navigator.webdriver === true` (also inside iframes such as the Turnstile frame) | `--remote-debugging-port=0`. A fixed port does not set it, but then Brave writes no `DevToolsActivePort`, which the wrapper needs. Google Chrome 154 behaves the same. Port 0 arrived on 2026-08-30 (`04432a0`), which matches "getting worse". | `launch-brave` passes `--disable-blink-features=AutomationControlled` |
| `isAutomatedWithCDP` and `hasInconsistentTimingResolution` | `Runtime.enable`, which the daemon sent on every attached session. Page, DOM, and Network enables were not flagged. | `daemon.DEFAULT_DOMAINS` is Page, DOM, Network. `Runtime.evaluate` (`js()`, `page_info()`) does not need Runtime enabled. |

With both fixes, all three detectors report no automation except rebrowser's
`useragent` row, which only notes that Brave does not advertise a
"Google Chrome" brand. That is normal for Brave. Brave Shields
fingerprinting (default "standard") did not trip any detector. Do not add more
stealth patches without a measured signal that needs one.

Agent rules:

- Do not call `cdp("Runtime.enable")` on a bot-protected site. If a task needs
  `Runtime.*` events, enable Runtime, collect what is needed, then call
  `Runtime.disable`.
- Background tabs are hidden (`visibilityState` "hidden", no focus, and
  `outerWidth`/`outerHeight` of 0). Challenges run slower there, and a person
  cannot click one there.
- After any navigation that can hit Cloudflare, call `cloudflare_challenge()`.
  It returns True for an unsolved Turnstile widget or a "Just a moment" /
  "Security check" interstitial, and brings that tab to the front. Then stop,
  tell David which site and tab, and wait until he has clicked and
  `cloudflare_challenge(activate=False)` returns False. Never click or solve a
  challenge from automation.
- A passed challenge sets a `cf_clearance` cookie for that site in the
  persistent automation profile, so later visits usually skip the challenge
  until the site's clearance lifetime expires. `launch-brave` deletes only
  tab-session files, never cookies.

Fresh profiles still get the interactive checkbox in Turnstile's managed mode
even with both fixes. That is expected; the fixes are meant to let the human
click pass, not to remove every checkbox.

To check a running automation Brave, attach and run
`js("navigator.webdriver")`. `True` means the instance started with the old
flags and must be quit and relaunched through `launch-brave`.

## Focus

The automation Brave should never take focus except when an agent deliberately
calls `activate_tab()` (for example `cloudflare_challenge()`). Measured on
2026-12-02 against a scratch Brave on Chromium 158, with `lsappinfo front`
before and after each action:

| Action | Takes focus? |
|---|---|
| `open -gna "Brave Browser" --args ...` (launch) | No. Without `-g`, `open` activates the app. |
| `Target.createTarget(background=True)` with a window open | No |
| The same with no Brave window, so Brave opens one (sentinel or agent-tab recreation) | No |
| `focus=False`, `newWindow`, or `windowState="minimized"` variants | No (no change from `background=True`) |
| Page `window.open(url, name, "popup,...")` after a click in a background tab | **Yes** |
| Page `window.open(url, "_blank")` (new tab) | No |
| Clicking an `<input type=file>` in a background tab | No |

Before this merge, `launch-brave` used `open -na` without `-g`. Any call that
found the instance not running brought Brave to the front: the first call after
a quit, crash, reboot, new instance, or `--restart-instance`. That is fixed.

Page-initiated popup windows still activate Brave. OAuth sign-in and payment
flows often open one after an agent's click. There is no Chromium switch to
open popups without activation. Rewriting `window.open` in the page would be a
page-visible patch, so this branch does not do it.

## Updating from upstream

Merge current upstream `main`. Only `daemon.py`'s `DEFAULT_DOMAINS` and the
docs in `SKILL.md` normally conflict. Then run the unit suite and repeat the
two-agent verification above.
