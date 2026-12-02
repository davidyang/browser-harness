import importlib.util
import json
import signal
from pathlib import Path

import pytest

from browser_harness import helpers as core_helpers


ROOT = Path(__file__).resolve().parents[2]


def _load_browser_instance():
    path = ROOT / "agent-workspace" / "browser_instance.py"
    spec = importlib.util.spec_from_file_location("test_browser_instance", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_agent_helpers(monkeypatch, tmp_path, tabs, created):
    monkeypatch.setenv("BH_BRAVE_PROFILE", str(tmp_path / "profiles" / "shared"))
    monkeypatch.setattr(core_helpers, "current_tab", lambda: tabs[0])
    monkeypatch.setattr(core_helpers, "list_tabs", lambda include_chrome=True: list(tabs))

    def fake_cdp(method, **params):
        created.append((method, params))
        return {"targetId": "new-sentinel"}

    monkeypatch.setattr(core_helpers, "cdp", fake_cdp)

    path = ROOT / "agent-workspace" / "agent_helpers.py"
    spec = importlib.util.spec_from_file_location("test_local_agent_helpers", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SENTINEL_URL = (ROOT / "agent-workspace" / "sentinel.html").resolve().as_uri()


def test_ensure_sentinel_reuses_an_existing_sentinel(monkeypatch, tmp_path):
    created = []
    tabs = [{"targetId": "user-tab", "url": "https://example.net"},
            {"targetId": "sentinel", "url": SENTINEL_URL}]
    module = _load_agent_helpers(monkeypatch, tmp_path, tabs, created)

    assert module.ensure_sentinel() == "sentinel"
    assert created == []


def test_ensure_sentinel_recreates_it_unowned_in_the_background(monkeypatch, tmp_path):
    """A raw createTarget is not owned by any agent, so release_tabs() never closes it."""
    created = []
    module = _load_agent_helpers(monkeypatch, tmp_path, [{"targetId": "t", "url": "about:blank"}], created)

    assert module.ensure_sentinel() == "new-sentinel"
    assert created == [("Target.createTarget", {"url": SENTINEL_URL, "background": True})]
    assert (tmp_path / "profiles" / ".shared.sentinel.lock").exists()


def test_local_helpers_do_not_shadow_upstream_tab_ownership(monkeypatch, tmp_path):
    module = _load_agent_helpers(monkeypatch, tmp_path, [{"targetId": "t", "url": "about:blank"}], [])
    for name in ("new_tab", "close_tab", "close_extra_tabs", "cleanup_agent_tabs", "tab"):
        assert not hasattr(module, name), name


@pytest.mark.parametrize("present", [True, False])
def test_cloudflare_challenge_foregrounds_only_when_present(monkeypatch, tmp_path, present):
    tab_info = {"targetId": "agent-tab", "title": "Just a moment...", "url": "https://example.com/"}
    module = _load_agent_helpers(monkeypatch, tmp_path, [tab_info], [])
    activated = []
    monkeypatch.setattr(module, "js", lambda expression: present)
    monkeypatch.setattr(module, "activate_tab", activated.append)
    monkeypatch.setattr(module, "cdp", lambda *a, **k: pytest.fail("must not send input to a challenge"))

    assert module.cloudflare_challenge() is present
    assert activated == ([tab_info] if present else [])


def test_wrapper_delegates_instance_layout_and_endpoint_resolution():
    text = (ROOT / "agent-workspace" / "bin" / "bh-agent").read_text()
    assert "BrowserInstance.create" in text
    assert 'environment["BU_CDP_WS"] = instance.endpoint()' in text
    assert 'WORKSPACE / "bin" / "launch-brave"' in text


def test_named_browser_instance_has_its_own_persistent_profile(tmp_path):
    module = _load_browser_instance()
    instance = module.BrowserInstance.create(
        agent_name="amazon-returns",
        instance_name="amazon-personal",
        home=tmp_path,
    )

    assert instance.profile == tmp_path / "Library/Application Support/BraveSoftware/Brave-Browser-Automation-Instances/amazon-personal"
    environment = instance.environment({})
    assert environment["BU_NAME"] == "brave-amazon-personal"
    assert environment["BH_OWNER"] == "amazon-returns"
    assert environment["BH_BRAVE_PROFILE"] == str(instance.profile)


def test_shared_browser_instance_preserves_existing_paths(tmp_path):
    module = _load_browser_instance()
    instance = module.BrowserInstance.create(agent_name="research-a", instance_name="shared", home=tmp_path)

    assert instance.profile == tmp_path / "Library/Application Support/BraveSoftware/Brave-Browser-Automation"
    environment = instance.environment({})
    assert environment["BU_NAME"] == "brave-shared"
    assert environment["BH_OWNER"] == "research-a"


def test_agents_on_one_instance_share_its_daemon(tmp_path):
    module = _load_browser_instance()
    a = module.BrowserInstance.create(agent_name="research-a", home=tmp_path).environment({})
    b = module.BrowserInstance.create(agent_name="research-b", home=tmp_path).environment({})

    assert a["BU_NAME"] == b["BU_NAME"]
    assert a["BH_OWNER"] != b["BH_OWNER"]


def test_instance_environment_keeps_runtime_state_out_of_tmp(tmp_path):
    """macOS deletes /private/tmp files after 3 days unused, orphaning daemons
    whose socket and pid file vanish. Use upstream's ~/.config runtime dirs."""
    module = _load_browser_instance()
    environment = module.BrowserInstance.create(agent_name="research-a", home=tmp_path).environment({})

    assert "BH_RUNTIME_DIR" not in environment and "BH_TMP_DIR" not in environment


def test_instance_environment_turns_telemetry_off_unless_overridden(tmp_path):
    module = _load_browser_instance()
    instance = module.BrowserInstance.create(agent_name="research-a", home=tmp_path)

    assert instance.environment({})["BH_TELEMETRY"] == "0"
    assert instance.environment({"BH_TELEMETRY": "1"})["BH_TELEMETRY"] == "1"


@pytest.mark.parametrize("name", ["", "has space", "../escape", "a" * 25, "--help", "-x"])
def test_browser_instance_rejects_unsafe_names(tmp_path, name):
    module = _load_browser_instance()
    with pytest.raises(ValueError):
        module.BrowserInstance.create(agent_name="task", instance_name=name, home=tmp_path)


def test_restart_signals_only_the_verified_profile_process(tmp_path):
    module = _load_browser_instance()
    instance = module.BrowserInstance.create(agent_name="amazon-returns", instance_name="amazon-personal", home=tmp_path)
    instance.profile.mkdir(parents=True)
    (instance.profile / "SingletonLock").symlink_to("host.example-6045")
    command = f"{module.DEFAULT_BRAVE_PATH} --remote-debugging-port=0 --user-data-dir={instance.profile}"
    reads = iter([command, command, None])
    signals = []
    launches = []

    result = instance.restart(
        process_reader=lambda _pid: next(reads),
        signal_process=lambda pid, sig: signals.append((pid, sig)),
        launch=lambda: launches.append(True),
        sleep=lambda _seconds: None,
    )

    assert signals == [(6045, signal.SIGTERM)]
    assert launches == [True]
    assert result == {"instance": "amazon-personal", "previous_pid": 6045, "restarted": True}


def test_restart_refuses_an_unverified_process(tmp_path):
    module = _load_browser_instance()
    instance = module.BrowserInstance.create(agent_name="amazon-returns", instance_name="amazon-personal", home=tmp_path)
    instance.profile.mkdir(parents=True)
    (instance.profile / "SingletonLock").symlink_to("host.example-6045")

    with pytest.raises(module.InstanceError, match="does not own browser instance"):
        instance.restart(
            process_reader=lambda _pid: "/usr/bin/python --user-data-dir=/tmp/not-this-profile",
            signal_process=lambda *_args: pytest.fail("must not signal"),
            launch=lambda: pytest.fail("must not launch"),
        )


def test_restart_recovers_a_stale_singleton_pid_without_signaling(tmp_path):
    module = _load_browser_instance()
    instance = module.BrowserInstance.create(agent_name="amazon-returns", instance_name="amazon-personal", home=tmp_path)
    instance.profile.mkdir(parents=True)
    (instance.profile / "SingletonLock").symlink_to("host.example-6045")
    launches = []

    result = instance.restart(
        process_reader=lambda _pid: None,
        signal_process=lambda *_args: pytest.fail("must not signal a stale PID"),
        launch=lambda: launches.append(True),
    )

    assert launches == [True]
    assert result == {"instance": "amazon-personal", "previous_pid": 6045, "restarted": True}


def test_restart_dry_run_changes_nothing(tmp_path):
    module = _load_browser_instance()
    instance = module.BrowserInstance.create(agent_name="amazon-returns", instance_name="amazon-personal", home=tmp_path)
    instance.profile.mkdir(parents=True)
    (instance.profile / "SingletonLock").symlink_to("host.example-6045")
    command = f"{module.DEFAULT_BRAVE_PATH} --user-data-dir={instance.profile}"

    result = instance.restart(
        dry_run=True,
        process_reader=lambda _pid: command,
        signal_process=lambda *_args: pytest.fail("must not signal"),
        launch=lambda: pytest.fail("must not launch"),
    )

    assert result == {"instance": "amazon-personal", "previous_pid": 6045, "restarted": False, "would_restart": True}


def test_launcher_starts_brave_in_the_background():
    """A relaunch must not take focus from the person's current app."""
    text = (ROOT / "agent-workspace" / "bin" / "launch-brave").read_text()
    assert 'open -gna "$BRAVE_APP"' in text
    # Deleting the session files makes a normal start show its first window in
    # front; with no startup window, the background sentinel opens it instead.
    assert "--no-startup-window" in text
    assert "sentinel.html" not in text


def test_launcher_hides_automation_controlled_signal():
    """--remote-debugging-port=0 sets navigator.webdriver; challenges loop on it."""
    text = (ROOT / "agent-workspace" / "bin" / "launch-brave").read_text()
    assert "--remote-debugging-port=0" in text
    assert "--disable-blink-features=AutomationControlled" in text
    assert "--enable-automation" not in text


def test_installer_links_repository_workspace():
    text = (ROOT / "scripts" / "install-local-brave.sh").read_text()
    assert 'link_exact "$REPO_ROOT/agent-workspace" "$WORKSPACE_LINK"' in text


def _load_bh_agent():
    from importlib.machinery import SourceFileLoader
    path = ROOT / "agent-workspace" / "bin" / "bh-agent"
    loader = SourceFileLoader("test_bh_agent", str(path))
    spec = importlib.util.spec_from_loader("test_bh_agent", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


@pytest.mark.parametrize("argv", [["-h"], ["--help"]])
def test_bh_agent_help_never_becomes_an_agent(argv, capsys):
    module = _load_bh_agent()
    with pytest.raises(SystemExit) as exited:
        module.parse(list(argv))
    assert exited.value.code == 0
    assert "usage: bh-agent" in capsys.readouterr().out


def test_bh_agent_without_arguments_fails_with_usage():
    module = _load_bh_agent()
    with pytest.raises(SystemExit) as exited:
        module.parse([])
    assert "usage: bh-agent" in str(exited.value.code)


def test_bh_agent_stop_releases_only_this_owner_and_keeps_the_daemon(monkeypatch):
    module = _load_bh_agent()
    calls = []

    class Done:
        returncode = 0

    def fake_run(arguments, environment, **kwargs):
        calls.append((arguments, kwargs.get("input"), environment.get("BH_REQUIRE_EXISTING_DAEMON")))
        return Done()

    monkeypatch.setattr(module, "run_harness", fake_run)
    assert module.stop_agent({"BU_NAME": "brave-shared", "BH_OWNER": "research-a"}) == 0

    assert calls[-1] == ([], "release_tabs()\n", "1")
    assert not any(arguments == ["--reload"] for arguments, _input, _require in calls)


def test_launcher_keeps_v10_cookie_encryption():
    """Brave 158's user-data-dir key protection drops pre-158 (v10) cookies of a
    custom --user-data-dir. Mixing launches with and without it wipes either format."""
    text = (ROOT / "agent-workspace" / "bin" / "launch-brave").read_text()
    assert "--disable-features=KeychainKeyProviderUserDataDirProtection" in text
