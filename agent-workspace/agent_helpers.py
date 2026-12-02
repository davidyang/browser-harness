"""Shared local helpers for the dedicated Brave automation browser.

This file is canonical in the repository. Machine setup links the Browser
Harness agent workspace to this directory so fixes travel through Git.

Tab ownership is upstream's: each agent is a ``BH_OWNER`` on its instance's
daemon, ``release_tabs()`` closes only that owner's tabs, and the daemon refuses
to act on another owner's tab. These helpers add only what the local Brave
layer needs on top: the window-anchoring sentinel and Cloudflare handoff.
"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - macOS/Linux setup; harmless elsewhere
    fcntl = None

from browser_harness.helpers import activate_tab, cdp, current_tab, js, list_tabs


SENTINEL_URL = Path(__file__).resolve().with_name("sentinel.html").as_uri()


def _sentinel_lock_path():
    profile = os.environ.get("BH_BRAVE_PROFILE")
    if profile:
        profile = Path(profile)
        return profile.parent / f".{profile.name}.sentinel.lock"
    return Path.home() / ".config/browser-harness/runtime/sentinel.lock"


@contextlib.contextmanager
def _sentinel_lock():
    """Serialize sentinel recovery across agents sharing one Brave instance."""
    path = _sentinel_lock_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("a+") as handle:
        with contextlib.suppress(OSError):
            os.chmod(path, 0o600)
        if fcntl is not None:
            fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(handle, fcntl.LOCK_UN)


def ensure_sentinel():
    """Return the sentinel target, recreating it in the background if missing.

    A raw ``Target.createTarget`` is not owned by any agent, so no agent's
    ``release_tabs()`` closes it. ``background=True`` does not bring Brave to
    the front, even when Brave has no window and must open one (measured on
    Brave/Chromium 158, 2026-12-02; see MACHINE_SETUP.md, "Focus").
    """
    with _sentinel_lock():
        for target in list_tabs(include_chrome=True):
            if target.get("url") == SENTINEL_URL:
                return target["targetId"]
        return cdp(
            "Target.createTarget",
            url=SENTINEL_URL,
            background=True,
        )["targetId"]


_CHALLENGE_JS = r"""
(() => {
  const widget = [...document.querySelectorAll('input[name="cf-turnstile-response"]')].some(i => !i.value);
  const page = /just a moment|security check|attention required|verify you are human/i.test(document.title)
    && !!document.querySelector('script[src*="/cdn-cgi/challenge-platform/"], #challenge-form, #challenge-stage');
  return widget || page;
})()
"""


def cloudflare_challenge(activate=True):
    """Return True if the current tab shows an unsolved Cloudflare challenge.

    With ``activate`` the tab is brought to the front: challenges run slower or
    stall in a hidden background tab, and the user needs to see it to click.
    Never click the challenge from automation. Tell the user which tab to
    check, wait for them, and continue once this returns False.
    """
    found = bool(js(_CHALLENGE_JS))
    if found and activate:
        activate_tab(current_tab())
    return found
