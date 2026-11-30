# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""More tool behaviour against the simulated WebDriverAgent: status, UI tree, apps, policy, errors, startup."""

import asyncio
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from iphone_mcp import paths, server
from iphone_mcp import policy as _policy
from iphone_mcp.wda import WDAClient, WDAConnectionError, WDAError

from .test_tools import SID, FakeWDA


class RicherWDA(FakeWDA):
    """FakeWDA plus the foreground app, the UI source and switchable failures."""

    def __init__(self) -> None:
        super().__init__()
        self.app = {"bundleId": "com.apple.Preferences", "name": "Settings"}
        self.source: dict = {}
        self.fail: dict[str, httpx.Response] = {}  # path suffix -> response

    def handler(self, request: httpx.Request) -> httpx.Response:
        for suffix, response in self.fail.items():
            if request.url.path.endswith(suffix):
                return response
        if request.url.path == "/wda/activeAppInfo":
            return self._v(self.app)
        if request.url.path == "/source":
            return self._v(self.source)
        if request.url.path == f"/session/{SID}/wda/unlock":
            self.locked = self.locked == "stays"
        return super().handler(request)


def error(message: str, status: int = 500) -> httpx.Response:
    return httpx.Response(status, json={"value": {"error": "unknown error", "message": message}})


@pytest.fixture
def wda(monkeypatch):
    fake = RicherWDA()
    client = WDAClient("http://wda")
    client._http = httpx.AsyncClient(base_url="http://wda", transport=httpx.MockTransport(lambda r: fake.handler(r)))

    async def get():
        return client

    monkeypatch.setattr(server.conn, "get", get)
    monkeypatch.setattr(server, "POLICY", None)
    return fake


def run(coro):
    return asyncio.run(coro)


def allow_only(tmp_path: Path, monkeypatch, **rules) -> _policy.Policy:
    p = _policy.parse(rules, tmp_path / "policy.toml")
    monkeypatch.setattr(server, "POLICY", p)
    return p


# ---------------------------------------------------------------- connection tools
def test_status_reports_device_and_screen(wda, monkeypatch):
    async def info():
        return {
            "name": "Test Phone",
            "model": "iPhone 15",
            "os": "18.2",
            "udid": "U1",
            "tunnelState": "connected",
            "transportType": "localNetwork",
        }

    monkeypatch.setattr(server.conn, "coredevice_info", info)
    monkeypatch.setattr(server.conn, "udid", "U1")
    monkeypatch.setattr(server.conn, "udid_source", "IPHONE_MCP_UDID")
    monkeypatch.setattr(server.conn, "transport", "Wi-Fi (Xcode tunnel)")
    monkeypatch.setattr(server.conn, "keep_awake", True)
    assert run(server.iphone_status()).splitlines() == [
        "Controls iPhone: U1 (from IPHONE_MCP_UDID)",
        "Device: Test Phone (iPhone 15, iOS 18.2, UDID U1), Xcode link: connected via Wi-Fi",
        "Connected via: Wi-Fi (Xcode tunnel)",
        "Screen: 430×932 points",
        "Locked: no",
        "Keep-awake: on",
        "Foreground app: Settings (com.apple.Preferences)",
    ]


def test_status_without_connection(monkeypatch):
    async def no_info():
        return None

    async def get():
        raise WDAConnectionError("No connection to WebDriverAgent")

    monkeypatch.setattr(server.conn, "coredevice_info", no_info)
    monkeypatch.setattr(server.conn, "get", get)
    monkeypatch.setattr(server.conn, "udid", None)
    assert run(server.iphone_status()).splitlines() == [
        "Controls iPhone: the first one found (no UDID set; see IPHONE_MCP_UDID)",
        "No connection to WebDriverAgent",
    ]


def test_start_and_stop_agent(monkeypatch):
    async def started():
        return "WebDriverAgent is running."

    async def locked():
        raise WDAError("The iPhone is locked")

    async def stopped():
        return "WebDriverAgent stopped."

    monkeypatch.setattr(server.conn, "start_wda", started)
    assert run(server.iphone_start_agent()) == "WebDriverAgent is running."
    monkeypatch.setattr(server.conn, "start_wda", locked)
    assert run(server.iphone_start_agent()) == "Error: The iPhone is locked"
    monkeypatch.setattr(server.conn, "stop_wda", stopped)
    assert run(server.iphone_stop_agent()) == "WebDriverAgent stopped."


def test_keep_awake_switch(monkeypatch):
    seen = []
    monkeypatch.setattr(server.conn, "set_keep_awake", seen.append)
    assert "will not auto-lock" in run(server.iphone_keep_awake(True))
    assert run(server.iphone_keep_awake(False)) == "Keep-awake is off."
    assert seen == [True, False]


# ---------------------------------------------------------------- looking
def test_ui_tree_lists_elements_and_cuts_off(wda):
    wda.source = {
        "type": "XCUIElementTypeApplication",
        "label": "Settings",
        "rect": {"x": 0, "y": 0, "width": 430, "height": 932},
        "children": [
            {
                "type": "XCUIElementTypeButton",
                "label": f"Row {i}",
                "rect": {"x": 0, "y": 50 * i, "width": 430, "height": 44},
            }
            for i in range(12)
        ],
    }
    lines = run(server.iphone_ui_tree(max_lines=10)).splitlines()
    assert lines[0] == '[Application] "Settings" @(215,466) 430×932'
    assert lines[1] == '  [Button] "Row 0" @(215,22) 430×44'
    assert lines[-1] == "… 3 more elements cut off" and len(lines) == 11


def test_ui_tree_empty_screen_with_lock_note(wda):
    wda.locked = True
    assert run(server.iphone_ui_tree()).startswith("No visible elements found.\nNote: the iPhone is locked")


def test_lock_note_is_skipped_when_lock_state_is_unknown(wda):
    wda.fail["/wda/locked"] = error("not supported")
    assert run(server.iphone_ui_tree()) == "No visible elements found."


def test_wda_errors_become_tool_errors(wda, monkeypatch):
    monkeypatch.setattr(server.conn, "auto_recover", False)
    wda.fail["/source"] = error("source failed")
    assert run(server.iphone_ui_tree()) == "Error: unknown error: source failed"
    wda.fail["/screenshot"] = error("no screenshot")
    assert run(server.iphone_screenshot()) == ["Error: unknown error: no screenshot"]
    wda.fail["/elements"] = error("bad predicate")
    assert run(server.iphone_wait_for("x", timeout=1)) == "Error: unknown error: bad predicate"
    assert run(server.iphone_tap_text("x")) == "Error: unknown error: bad predicate"
    wda.fail["/actions"] = error("touch failed")
    assert run(server.iphone_tap(1, 2)) == "Error: unknown error: touch failed"
    assert run(server.iphone_swipe(1, 2, 3, 4)) == "Error: unknown error: touch failed"
    assert run(server.iphone_scroll("down")) == "Error: unknown error: touch failed"
    assert run(server.iphone_pinch(2.0)) == "Error: unknown error: touch failed"
    wda.fail["/wda/keys"] = error("no keyboard")
    assert run(server.iphone_type("x")) == "Error: unknown error: no keyboard"
    wda.fail["/wda/pressButton"] = error("no button")
    assert run(server.iphone_press_button("volumeUp")) == "Error: unknown error: no button"
    wda.fail["/wda/lock"] = error("cannot lock")
    assert run(server.iphone_lock("lock")) == "Error: unknown error: cannot lock"
    wda.fail["/wda/apps/launch"] = error("cannot launch")
    assert run(server.iphone_launch_app("com.x")) == "Error: unknown error: cannot launch"
    wda.fail["/wda/apps/terminate"] = error("cannot terminate")
    assert run(server.iphone_close_app("com.x")) == "Error: unknown error: cannot terminate"
    wda.fail["/url"] = error("bad url")
    assert run(server.iphone_open_url("https://x")) == "Error: unknown error: bad url"


def test_lost_connection_without_auto_recover(monkeypatch):
    async def lost():
        raise WDAConnectionError("lost")

    monkeypatch.setattr(server.conn, "get", lost)
    monkeypatch.setattr(server.conn, "auto_recover", False)
    assert run(server.iphone_tap(1, 2)) == "Error: lost"
    assert run(server.iphone_screenshot()) == ["Error: lost"]  # list-returning tools stay lists


def test_recovered_screenshot_gets_a_note(wda, monkeypatch):
    real_get = server.conn.get
    calls = []

    async def flaky_get():
        calls.append(1)
        if len(calls) == 1:
            raise WDAConnectionError("lost")
        return await real_get()

    async def recover():
        return "restarted"

    monkeypatch.setattr(server.conn, "get", flaky_get)
    monkeypatch.setattr(server.conn, "recover", recover)
    monkeypatch.setattr(server.conn, "auto_recover", True)
    result = run(server.iphone_screenshot())
    assert result[1].startswith("430×932 points")
    assert result[-1] == "(WebDriverAgent had stopped and was restarted.)"


def test_vanished_elements_are_skipped(wda):
    wda.elements = {"kept": {"x": 0, "y": 0, "width": 40, "height": 40}}
    wda.element_rounds = [["gone", "kept", "offscreen"]]
    wda.elements["offscreen"] = {"x": 0, "y": 5000, "width": 40, "height": 40}
    wda.fail["/element/gone/rect"] = error("stale element reference", 404)
    assert run(server.iphone_tap_text("x", index=1)) == "Only 1 matches for “x”; nothing was tapped."
    assert run(server.iphone_tap_text("x")) == "Tapped “x” at (20, 20) — match 1 of 1."


# ---------------------------------------------------------------- buttons and lock
def test_volume_button(wda):
    assert run(server.iphone_press_button("volumeDown")) == "Pressed volumeDown."
    assert wda.posted("/wda/pressButton") == [{"name": "volumeDown"}]


def test_lock_and_unlock(wda):
    assert run(server.iphone_lock("lock")) == "Locked."
    assert wda.posted("/wda/lock")
    wda.locked = True
    assert run(server.iphone_lock("unlock")) == "Unlocked."
    wda.locked = "stays"  # passcode required
    assert "ask the user to unlock" in run(server.iphone_lock("unlock"))


# ---------------------------------------------------------------- apps
def device_apps(monkeypatch, apps, devices=("U1",)):
    seen = {}

    async def usbmux_devices():
        return [SimpleNamespace(serial=s, connection_type="USB") for s in devices]

    async def create_using_usbmux(serial, connection_type=None):
        seen["lockdown"] = (serial, connection_type)
        return "lockdown"

    class Proxy:
        def __init__(self, lockdown):
            pass

        async def get_apps(self, application_type):
            seen["type"] = application_type
            return apps

    monkeypatch.setattr(server.conn, "usbmux_devices", usbmux_devices)
    monkeypatch.setattr("pymobiledevice3.lockdown.create_using_usbmux", create_using_usbmux)
    monkeypatch.setattr("pymobiledevice3.services.installation_proxy.InstallationProxyService", Proxy)
    return seen


APPS = {
    "com.example.notes": {"CFBundleDisplayName": "‎Pocket Notes", "ApplicationType": "User"},
    "com.apple.Preferences": {"CFBundleName": "Settings", "ApplicationType": "System"},
    "com.apple.hidden": {"CFBundleName": "Hidden", "ApplicationType": "System", "SBAppTags": ["hidden"]},
    "com.apple.internal": {"CFBundleName": "Internal", "ApplicationType": "Internal"},
    "com.example.noname": {"ApplicationType": "User"},
}


def test_installed_apps_filters_hidden_and_internal(monkeypatch):
    seen = device_apps(monkeypatch, APPS)
    assert run(server.installed_apps()) == {"Pocket Notes": "com.example.notes", "Settings": "com.apple.Preferences"}
    assert seen == {"lockdown": ("U1", "USB"), "type": "Any"}


def test_installed_apps_without_device(monkeypatch):
    device_apps(monkeypatch, APPS, devices=())
    assert run(server.installed_apps()) == {}


def test_list_apps_sorted_and_filtered(monkeypatch):
    device_apps(monkeypatch, APPS)
    assert run(server.iphone_list_apps()) == "Pocket Notes — com.example.notes\nSettings — com.apple.Preferences"
    assert run(server.iphone_list_apps("PREFER")) == "Settings — com.apple.Preferences"
    assert run(server.iphone_list_apps("nothing")) == "No matching app."


def test_list_apps_without_device_or_on_error(monkeypatch):
    device_apps(monkeypatch, APPS, devices=())
    assert run(server.iphone_list_apps()).startswith(
        "App list unavailable (needs the cable or Wi-Fi sync). Known Apple apps: "
    )

    async def broken():
        raise ConnectionError("usbmuxd gone")

    monkeypatch.setattr(server, "installed_apps", broken)
    assert run(server.iphone_list_apps()) == "Error: usbmuxd gone"


def test_resolve_app_by_installed_name(monkeypatch):
    async def apps():
        return {"Pocket Notes": "com.example.notes", "Notes Pro": "com.example.pro"}

    monkeypatch.setattr(server, "installed_apps", apps)
    assert run(server.resolve_app("pocket notes")) == "com.example.notes"  # exact name first
    assert run(server.resolve_app("Pro")) == "com.example.pro"  # then part of a name

    async def broken():
        raise ConnectionError("no usbmux")

    monkeypatch.setattr(server, "installed_apps", broken)
    with pytest.raises(WDAError, match="not found"):
        run(server.resolve_app("Pocket Notes"))


def test_close_app(wda):
    assert run(server.iphone_close_app("Safari")) == "Terminated com.apple.mobilesafari."
    assert wda.posted("/wda/apps/terminate") == [{"bundleId": "com.apple.mobilesafari"}]


def test_open_url(wda):
    assert run(server.iphone_open_url("https://example.com")) == "Opened https://example.com."
    assert wda.posted("/url") == [{"url": "https://example.com"}]


# ---------------------------------------------------------------- admin policy
def test_policy_blocks_apps_urls_and_foreground(wda, monkeypatch, tmp_path):
    allow_only(tmp_path, monkeypatch, allowed_apps=["com.example.app"], allowed_urls=["https://ok.example/"])
    assert "only allows these apps: com.example.app" in run(server.iphone_launch_app("Settings"))
    assert "only allows these apps" in run(server.iphone_close_app("Settings"))
    assert "only allows URLs starting with" in run(server.iphone_open_url("https://evil.example/"))
    assert run(server.iphone_open_url("https://ok.example/page")) == "Opened https://ok.example/page."
    assert "not an allowed app" in run(server.iphone_tap(1, 2))  # Settings is in front
    assert wda.posted("/actions") == [] and wda.posted("/wda/apps/launch") == []
    wda.app = {"bundleId": "com.example.app"}
    assert run(server.iphone_launch_app("com.example.app")) == "Launched com.example.app."
    assert run(server.iphone_tap(1, 2)) == "Tapped at (1, 2)."


def test_apply_policy_removes_denied_tools(isolated_paths, monkeypatch):
    removed = []
    monkeypatch.setattr(server, "POLICY", None)
    monkeypatch.setattr(server.mcp, "remove_tool", removed.append)
    assert server.apply_policy() is None and removed == []
    f = isolated_paths / "policy.toml"
    f.write_text('deny_tools = ["iphone_type"]\nallowed_apps = ["com.example.app"]\n', encoding="utf-8")
    monkeypatch.setenv(_policy.POLICY_ENV, str(f))
    summary = server.apply_policy()
    assert summary == f"Admin policy {f}: apps: com.example.app; tools off: iphone_type"
    assert removed == ["iphone_open_url", "iphone_type"]
    assert server.POLICY is not None and server.POLICY.allowed_apps == {"com.example.app"}


# ---------------------------------------------------------------- server lifetime
@pytest.fixture
def lifetime(isolated_paths, monkeypatch):
    stops = []

    class Conn:
        async def stop_wda(self):
            stops.append(1)
            return "stopped"

    monkeypatch.setattr(server, "Connection", Conn)
    monkeypatch.setattr(server.conn, "udid", "U1")
    monkeypatch.setattr(paths, "pid_alive", lambda pid: pid == 4242)
    return stops


def test_cleanup_stops_agent_started_by_the_last_server(lifetime):
    paths.update_device_state("U1", wda_pid=99, wda_owner="server", clients=[server.os.getpid()])
    server._cleanup_on_exit()
    assert lifetime == [1]
    assert paths.device_state("U1")["clients"] == []


@pytest.mark.parametrize(
    ("state", "env"),
    [
        ({"wda_pid": 99, "wda_owner": "server", "clients": [4242]}, None),  # another agent window still uses it
        ({"wda_pid": 99, "wda_owner": "cli"}, None),  # started by hand with `iphone-mcp start`
        ({"wda_pid": 99, "wda_owner": "server"}, "0"),  # IPHONE_MCP_STOP_ON_EXIT=0
        ({"wda_owner": "server"}, None),  # nothing running
    ],
)
def test_cleanup_keeps_agent_running(lifetime, monkeypatch, state, env):
    if env is not None:
        monkeypatch.setenv("IPHONE_MCP_STOP_ON_EXIT", env)
    paths.update_device_state("U1", **state)
    server._cleanup_on_exit()
    assert lifetime == []


def test_cleanup_ignores_errors_while_stopping(lifetime, monkeypatch):
    class Broken:
        async def stop_wda(self):
            raise OSError("already gone")

    monkeypatch.setattr(server, "Connection", Broken)
    paths.update_device_state("U1", wda_pid=99, wda_owner="server")
    server._cleanup_on_exit()  # must not raise


def test_serve_registers_runs_and_cleans_up(isolated_paths, monkeypatch, capsys):
    events = []
    monkeypatch.setattr(server.conn, "udid", "U1")
    monkeypatch.setattr(server, "apply_policy", lambda: "Admin policy x: read-only")
    monkeypatch.setattr(server.signal, "signal", lambda sig, handler: events.append(("signal", sig)))
    monkeypatch.setattr(server.mcp, "run", lambda: events.append("run"))
    monkeypatch.setattr(server, "_cleanup_on_exit", lambda: events.append("cleanup"))
    server.serve()
    assert events == [("signal", server.signal.SIGTERM), "run", "cleanup"]
    assert paths.device_state("U1")["clients"] == [server.os.getpid()]
    assert "Admin policy x: read-only" in capsys.readouterr().err


def test_serve_refuses_to_start_with_invalid_policy(isolated_paths, monkeypatch, capsys):
    def invalid():
        raise _policy.PolicyError("policy.toml: unknown keys")

    monkeypatch.setattr(server, "apply_policy", invalid)
    monkeypatch.setattr(server.mcp, "run", lambda: pytest.fail("must not run"))
    with pytest.raises(SystemExit) as e:
        server.serve()
    assert e.value.code == 2
    assert "iphone-mcp: not starting – policy.toml: unknown keys" in capsys.readouterr().err
