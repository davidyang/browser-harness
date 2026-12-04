---
name: browser-harness
description: "Control a real browser via CDP: clicking, typing, navigation, logged-in sessions, JS-rendered or bot-protected pages. Not for plain HTTP fetches of public content - use curl for those."
---

# browser-harness

Direct browser control via CDP. For task-specific edits, use `agent-workspace/agent_helpers.py`. For setup, install, or connection problems, read https://github.com/browser-use/browser-harness/blob/main/install.md.

## When Not to Use

A basic fetch of public information needs no browser. If a plain HTTP request can read it — a public page, an API, docs — use `curl` or your fetch tool, and leave the browser alone. Use browser-harness when the task needs interaction (click, type, navigate), the user's logged-in session, JS rendering, or a bot-protected page. If a direct fetch fails or returns a shell page, then escalate to the browser.

Domain skills are off by default. Set `BH_DOMAIN_SKILLS=1` to enable them; see the bottom section.

**If `BH_DOMAIN_SKILLS=1` and the task is site-specific, read every file in the matching `$BH_AGENT_WORKSPACE/domain-skills/<site>/` directory before inventing an approach.**

## Usage

```bash
bh-agent task-a <<'PY'
print(page_info())
PY
```

- On David's Macs, invoke as `bh-agent <short-stable-task-name>`. The name is
  your `BH_OWNER`; reuse it for every call in the same task, and give each
  parallel agent or sub-agent its own name. Use `browser-harness` directly only
  for an explicitly isolated or remote browser. See "Local Brave" below.
- Use heredocs for multi-line commands.
- Helpers are pre-imported. `run.py` calls `ensure_daemon()` before `exec`.
- You drive only your own tabs. Your first command opens a background tab for you, never the person's. First navigation is `new_tab(url)`; your current tab persists across calls.
- `list_tabs()` shows each tab's `owner`: `"you"`, `None` (the person's; `switch_tab()` takes it) or `"taken"` (another agent's, off limits). Errors such as `tab-closed` or `tab-taken` say what to do next.
- Parallel agents and sub-agents each use their own `bh-agent` name; the same name means shared tabs.
- `mark_tab(tab, "deliverable")` the tabs the person should keep (`"handoff"`: they should act in it now). When the whole task is finished and no follow-up or approval is pending, run `bh-agent <name> --stop` (it calls `release_tabs()`): it closes the unmarked tabs you opened and gives back the ones you took. Nothing closes by itself.
- Everything runs in the background. Call `activate_tab(tab)` only when the user asks to see a tab: it brings Brave to the front. For a focus-gated page, wrap the step in `cdp("Emulation.setFocusEmulationEnabled", enabled=True)` and disable it in `finally`; if that fails, report it instead of activating.
- One daemon per browser. `bh-agent` sets `BU_NAME=brave-<instance>` and the
  instance's endpoint for you; do not set `BU_NAME`, `BU_CDP_WS`, or
  `BH_NAMED_LOCAL_DAEMON` yourself for local Brave work. `list_browsers()` shows the running ones; `use_browser(name)` switches for the rest of one call only, so use `BU_NAME=<name>` for later calls.
- Titles of your tabs start with 🐴 plus your `name_session("...")` name; `BH_TAB_MARKER=0` leaves titles unchanged.

## Page Workflow

- Prefer to find elements with the accessibility tree, not screenshots: `cdp("Accessibility.getFullAXTree")["nodes"]` has every element's role, name, and `backendDOMNodeId` — filter in Python before printing (it is thousands of nodes). Coordinates: `q = cdp("DOM.getBoxModel", backendNodeId=n)["model"]["content"]; x, y = sum(q[0::2])/4, sum(q[1::2])/4` (viewport px, ready for `click_at_xy`; negative/oversized means scroll first).
- Clicking: AX node -> box center -> `click_at_xy(x, y)` -> verify with a targeted `js(...)`/`page_info()` check.
- Fall back to raw HTML via `js(...)` only when the AX tree lacks the element (canvas, exotic widgets); screenshot when layout or imagery matters.
- After navigation, call `wait_for_load()`.
- Use `js(...)` for DOM inspection or extraction when coordinates are the wrong tool.
- Proof of work: after you change something on a site, or when you ask for approval, save one screenshot with `capture_screenshot(path)` and cite its path in your reply.
- File inputs: `upload_file(selector or backendNodeId, path)`. It also works on cloud browsers, where raw `DOM.setFileInputFiles` rejects paths outside the browser's downloads folder.
- When entering unusually long text, avoid slow per-character typing: find a faster page-appropriate input method, then verify the page kept the exact value.
- Captcha or challenge on screen: cloud browsers solve supported ones automatically. Call `solve_captcha()` and wait;
  do not reload, navigate, or switch tabs meanwhile. `still solving` -> call it again. `solved` -> re-check the page:
  a new challenge (another vendor) can follow, and the result's `url` names the page that was solved. Take over only when the solver
  failed or no solve started. `solver unavailable` means a local browser. Script output ends with
  `[Captcha solver ...]` lines while a solve runs and once when one finishes.
- Cloudflare or "Verify you are human" page in local Brave: call `cloudflare_challenge()`. It brings the
  challenged tab to the front. Then stop and ask David to click it. Never click or solve a challenge yourself,
  and never call `cdp("Runtime.enable")` on a bot-protected site. Details: `MACHINE_SETUP.md`, "Bot checks and
  Cloudflare challenges".
- Login walls: stop and ask. Exception: use available SSO automatically when Brave is already signed in; still stop for passwords, MFA, consent, or ambiguous account choice.
- Raw CDP is available with `cdp("Domain.method", ...)`.
  Pass CDP parameters as keywords: `cdp("Input.insertText", text="hello")`.
  The second positional argument is a session ID, not a parameters dictionary.
  When targeting an explicit session, use `session_id="..."` alongside the keywords.

## Local Brave

On David's Macs the local browser is a dedicated Brave automation profile
launched with remote debugging, so there is no Allow prompt and logins persist.
`bh-agent` starts it in the background if needed and keeps a sentinel tab that
anchors its window; do not close or `switch_tab()` to the sentinel.

```bash
bh-agent research-a <<'PY'
new_tab("https://example.com")
wait_for_load()
print(page_info())
PY
bh-agent research-a --stop
```

- Stop agents promptly after work on a local dev app. Observed 2026-11-11:
  three `app.local.lwl.gg` tabs left behind after their dev servers exited each
  pinned a Brave renderer at ~90% CPU for 3-6 hours and grew to ~10 GB of swap,
  which made the whole Mac beach ball. If the machine is sluggish, check the
  automation Brave's renderers first (`ps -axo pid,%cpu,etime,comm -r`).
- For a long-lived authentication domain, add a stable instance name:
  `bh-agent amazon-returns --instance amazon-personal`. Each instance has its
  own Brave process, profile, endpoint, sentinel, and daemon.
- If a CDP command times out twice and session-scoped commands (`Page.*`,
  `DOM.*`, `Network.*`) keep timing out while `list_tabs()` still answers, the
  instance is wedged: plan and run its scoped restart, then retry the original
  idempotent operation once.

```bash
bh-agent recovery --instance amazon-personal --restart-instance --dry-run
bh-agent recovery --instance amazon-personal --restart-instance
```

- A restart ends every agent's session on that instance. If setup is broken,
  read `MACHINE_SETUP.md` and run
  `~/dev/browser-harness/scripts/install-local-brave.sh --dry-run`.

## Setup and Connection

The browser is usually already connected. Read one of these only when it is not, or when the task asks for it. They sit next to this file in `interaction-skills/` and at https://github.com/browser-use/browser-harness/tree/main/interaction-skills.

- `local-chrome.md`: attaching to the running Chrome, the Allow prompt, `--doctor`, `mac-approve`.
- `remote-browsers.md`: Browser Use cloud browsers: auth, `start_remote_daemon(name)`, parallel or isolated work.
- `recordings.md`: recording a task and making a video of it.

## Interaction Skills

If you get stuck on a browser mechanic, check https://github.com/browser-use/browser-harness/tree/main/interaction-skills.

- `interaction-skills/background-tab.md` (this fork's, not upstream's): a click that doesn't land, focus or type where you meant, a lazy image or slow update, a popover over the page, or `js()` failing on a DOM node, all in your hidden background tab.

- connection.md
- cookies.md
- cross-origin-iframes.md
- dialogs.md
- downloads.md
- drag-and-drop.md
- dropdowns.md
- iframes.md
- make-video.md
- network-requests.md
- print-as-pdf.md
- profile-sync.md
- screenshots.md
- scrolling.md
- shadow-dom.md
- tabs.md
- uploads.md
- viewport.md
- local-chrome.md
- recordings.md
- remote-browsers.md

## Design Constraints

- Coordinate clicks default. CDP mouse events pass through iframes/shadow/cross-origin at the compositor level.
- Keep the connection model simple: use the default daemon, `BU_NAME`, `BU_CDP_URL`, `BU_CDP_WS`, or `start_remote_daemon(...)`.
- `BH_IDLE_TIMEOUT=<seconds>` makes a daemon exit after that long with no request (0 = never). Default: 30 min when spawned with `BH_OWNS_BROWSER=1` for a `BU_CDP_*` browser you launched for it (that browser is closed too), never otherwise. A user's Chrome is never closed, but its next daemon asks for Allow again.
- Trusted orchestrators can set `BH_OPEN_LIVE_URL=0` while provisioning a Cloud
  daemon to keep its interactive live-view URL from being printed or opened.
  The URL is still created and returned by `start_remote_daemon()`; callers must
  avoid logging or serializing that returned field.
- Trusted orchestrators that already provisioned an exact named daemon can set
  `BH_REQUIRE_EXISTING_DAEMON=1`. Each CLI call then health-checks and reuses
  that daemon or fails closed; it never auto-starts or discovers another Chrome.
- Orchestrators that spawn a daemon can pass `BH_OWNER_PID=<pid>` in its env.
  The daemon then exits, and stops its cloud browser, when that process dies.
- Core helpers stay short. Put task-specific helper additions in `$BH_AGENT_WORKSPACE/agent_helpers.py`.

## Feedback

`bh-agent` turns upstream telemetry off (`BH_TELEMETRY=0`), so do not call
`report_issue()`, `report_run()`, or `browser-harness feedback`; they would
only print "Not sent". Record site gotchas in a domain skill instead.

## Gotchas

- If local Brave shows an "Allow remote debugging?" popup, it was not launched
  through `bh-agent`; stop and repair the machine setup instead of approving it.

- `chrome://inspect/#remote-debugging` must be enabled for local Chrome control. When the harness has to relaunch a closed Chrome it ticks that box itself (Local State) and launches in the background, so setup needs no click there.
- Chrome shows one "Allow remote debugging?" dialog per browser-level connection and that dialog brings Chrome to the front by design (Chromium `DevToolsConnectionDialog` calls `Activate()`). The floor is one Allow per Chrome run. Every extra daemon connection (a named local daemon, a daemon restart, `--reload`) is one more dialog and one more focus steal, and a dialog whose connection died stays on screen until dismissed.
- On macOS, if local Chrome shows an "Allow remote debugging?" popup, call `mac-approve` once with the same `BU_NAME` while the original browser command waits. Do not poll or rerun the browser command; remote and cloud browsers do not use this helper.
- Omnibox popups are not real work tabs.
- CDP target order is not Chrome's visible tab-strip order.
- `BU_CDP_URL` is an HTTP DevTools endpoint; the daemon resolves it to WebSocket.
- Navigation and `js()` wait up to 30 s for the browser; other calls 5 s. On a very slow remote browser set `BH_IPC_TIMEOUT=<seconds>` to raise the 30 s.
- Ask before leaving cloud browsers running; stop them with `stop_remote_daemon(name)` or `PATCH /browsers/{id} {"action":"stop"}`.

## Domain Skills

Only applies when `BH_DOMAIN_SKILLS=1`. Otherwise ignore domain skills.

When enabled, search `$BH_AGENT_WORKSPACE/domain-skills/<host>/` before inventing an approach. `goto_url(...)` returns up to 10 skill filenames for the navigated host.
