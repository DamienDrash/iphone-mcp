# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import plistlib
import runpy
import zipfile
from types import SimpleNamespace

import pytest

from iphone_mcp import __version__, cli, connection, paths, policy, remote, selftest, server, setup_wda, updates
from iphone_mcp.wda import WDAConnectionError, WDAError


def test_version(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--version"])
    assert __version__ in capsys.readouterr().out


def test_setup_off_macos_uses_prebuilt(monkeypatch, tmp_path):
    fake = tmp_path / "unsigned.ipa"
    calls = []
    monkeypatch.setattr(paths, "IS_MAC", False)
    monkeypatch.setattr(setup_wda, "download_prebuilt", lambda: calls.append(1) or fake)
    assert setup_wda.run() == 0
    assert calls == [1]


def test_ipa_bundle_id(tmp_path):
    ipa = tmp_path / "x.ipa"
    with zipfile.ZipFile(ipa, "w") as z:
        z.writestr("Payload/Runner.app/Info.plist", plistlib.dumps({"CFBundleIdentifier": "com.example.wda.xctrunner"}))
    assert setup_wda.ipa_bundle_id(ipa) == "com.example.wda.xctrunner"


def test_ipa_bundle_id_rejects_non_app(tmp_path):
    bad = tmp_path / "bad.ipa"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("readme.txt", "nope")
    with pytest.raises(setup_wda.SetupError):
        setup_wda.ipa_bundle_id(bad)


# ---------------------------------------------------------------- command dispatch
def test_no_command_serves_stdio(monkeypatch):
    calls = []
    monkeypatch.setattr(server, "serve", lambda: calls.append("serve"))
    assert cli.main([]) == 0
    assert calls == ["serve"]


def test_serve_http_passes_options(monkeypatch):
    seen = {}
    monkeypatch.setattr(remote, "serve_http", lambda **kw: seen.update(kw) or 5)
    assert cli.main(["serve", "--http", "--port", "9000", "--new-token"]) == 5
    assert seen == {"host": "127.0.0.1", "port": 9000, "new_token": True}


def test_http_options_need_http(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["serve", "--port", "9000"])
    assert e.value.code == 2
    assert "--host, --port and --new-token need --http" in capsys.readouterr().err


def test_setup_and_selftest_dispatch(monkeypatch):
    seen = {}
    monkeypatch.setattr(setup_wda, "run", lambda *a, **kw: seen.update(args=a, kw=kw) or 3)
    monkeypatch.setattr(selftest, "run", lambda extended: 5 if extended else 4)
    assert cli.main(["setup", "--udid", "U1", "--team", "T1", "--bundle-id", "com.x", "--ipa", "a.ipa"]) == 3
    assert seen == {"args": ("U1", "T1", "com.x"), "kw": {"prebuilt": False, "ipa": "a.ipa"}}
    assert cli.main(["selftest"]) == 4
    assert cli.main(["selftest", "--extended"]) == 5


class FakeConnection:
    result: str | Exception = "WebDriverAgent is running, connected via USB."
    owners: list = []

    def __init__(self):
        self.owner = "server"

    async def start_wda(self):
        FakeConnection.owners.append(self.owner)
        if isinstance(FakeConnection.result, Exception):
            raise FakeConnection.result
        return FakeConnection.result

    async def stop_wda(self):
        return "WebDriverAgent stopped."


def test_start_and_stop(monkeypatch, capsys):
    FakeConnection.owners = []
    FakeConnection.result = "WebDriverAgent is running, connected via USB."
    monkeypatch.setattr(connection, "Connection", FakeConnection)
    assert cli.main(["start"]) == 0
    assert FakeConnection.owners == ["cli"]  # started by hand: survives MCP servers exiting
    assert "connected via USB" in capsys.readouterr().out
    assert cli.main(["stop"]) == 0
    assert capsys.readouterr().out.strip() == "WebDriverAgent stopped."


def test_start_failure_exits_1(monkeypatch, capsys):
    FakeConnection.result = WDAError("The iPhone is locked")
    monkeypatch.setattr(connection, "Connection", FakeConnection)
    assert cli.main(["start"]) == 1
    assert "✗ The iPhone is locked" in capsys.readouterr().err


def test_module_entry_point(monkeypatch):
    monkeypatch.setattr(cli, "main", lambda: 7)
    with pytest.raises(SystemExit) as e:
        runpy.run_module("iphone_mcp.__main__", run_name="__main__")
    assert e.value.code == 7


# ---------------------------------------------------------------- doctor
UDID = "00008130-000A0A0A0A0A0A0A"


def doctor_env(monkeypatch, *, mac, xcode=True, teams=("ABCDE12345",), devices=(), usbmux=(), reachable=False):
    monkeypatch.setattr(paths, "IS_MAC", mac)
    monkeypatch.setattr(cli.shutil, "which", lambda name: "/usr/bin/xcodebuild" if xcode else None)
    monkeypatch.setattr(
        cli.subprocess,
        "run",
        lambda cmd, **kw: SimpleNamespace(stdout="Xcode 16.2\nBuild version 16C5032a\n"),
    )
    monkeypatch.setattr(setup_wda, "find_teams", lambda: list(teams))

    async def cd():
        return list(devices)

    async def um():
        return [SimpleNamespace(serial=s, connection_type=t) for s, t in usbmux]

    async def get(self):
        if not reachable:
            raise WDAConnectionError("No connection to WebDriverAgent. Call iphone_start_agent")
        self.transport = "USB (usbmux)"
        return object()

    monkeypatch.setattr(updates, "newer_version", lambda: None)  # no request to PyPI in tests
    monkeypatch.setattr(connection, "coredevice_devices", cd)
    monkeypatch.setattr(connection, "usbmux_devices_all", um)
    monkeypatch.setattr(connection.Connection, "get", get)


def test_doctor_mentions_a_newer_version(isolated_paths, monkeypatch, capsys):
    doctor_env(monkeypatch, mac=False)
    assert cli.main(["doctor"]) == 0
    assert "is available" not in capsys.readouterr().out
    monkeypatch.setattr(updates, "newer_version", lambda: "9.9.9")
    assert cli.main(["doctor"]) == 0  # a notice, not a failed check
    assert f"• Version 9.9.9 is available. How to update: {updates.HELP_URL}" in capsys.readouterr().out


def test_doctor_all_good_on_mac(isolated_paths, monkeypatch, capsys):
    derived = paths.WDA_DERIVED / "Build" / "Products"
    derived.mkdir(parents=True)
    (derived / "WDA.xctestrun").write_text("", encoding="utf-8")
    paths.save_device_setup(UDID, name="Test Phone", team="ABCDE12345", launcher="xcodebuild")
    device = {
        "udid": UDID,
        "name": "Test Phone",
        "model": "iPhone 15 Pro",
        "os": "18.2",
        "tunnelState": "connected",
        "transportType": "wired",
        "developerMode": "enabled",
    }
    doctor_env(monkeypatch, mac=True, devices=[device], usbmux=[(UDID, "USB")], reachable=True)
    assert cli.main(["doctor"]) == 0
    out = capsys.readouterr().out
    assert "✗" not in out
    assert "✓ Xcode 16.2" in out and "✓ Signing teams: ABCDE12345" in out
    assert (
        f"✓ Test Phone (iPhone 15 Pro, iOS 18.2), UDID {UDID}: connected via cable, developer mode enabled "
        "[controlled by this config, set up]" in out
    )
    assert f"✓ usbmux sees {UDID} via USB [controlled by this config, set up]" in out
    assert f"✓ This config controls {UDID} (from setup default)" in out
    assert "• No admin policy" in out
    assert f"✓ WebDriverAgent built with Xcode (team ABCDE12345) for: Test Phone ({UDID})" in out
    assert "✓ Keep-awake during sessions: on" in out
    assert "✓ WebDriverAgent reachable via USB (usbmux)" in out


def test_doctor_reports_missing_pieces_on_mac(isolated_paths, monkeypatch, capsys):
    unreachable = {"udid": "X", "name": "Old Phone", "tunnelState": "unavailable", "transportType": "localNetwork"}
    doctor_env(monkeypatch, mac=True, xcode=False, teams=(), devices=[unreachable])
    assert cli.main(["doctor"]) == 1
    out = capsys.readouterr().out
    assert "✗ Xcode not found" in out
    assert "✗ No 'Apple Development' certificate" in out
    assert "✗ Old Phone (None, iOS None), UDID X: unavailable via Wi-Fi" in out
    assert "✗ WebDriverAgent not built yet – run: iphone-mcp setup" in out
    assert "• WebDriverAgent not running (No connection to WebDriverAgent)" in out


def test_doctor_without_any_iphone_on_mac(isolated_paths, monkeypatch, capsys):
    doctor_env(monkeypatch, mac=True)
    assert cli.main(["doctor"]) == 1
    assert "✗ No iPhone known to Xcode" in capsys.readouterr().out


def test_doctor_off_macos(isolated_paths, monkeypatch, capsys):
    paths.save_device_setup("00008130-000B0B0B0B0B0B0B", launcher="pymobiledevice3")
    paths.save_device_setup(UDID, runner_bundle_id="com.x.xctrunner", launcher="pymobiledevice3")
    monkeypatch.setenv("IPHONE_MCP_UDID", UDID)
    monkeypatch.setenv("IPHONE_MCP_KEEP_AWAKE", "0")
    doctor_env(monkeypatch, mac=False)
    assert cli.main(["doctor"]) == 0
    out = capsys.readouterr().out
    assert "Xcode not found" not in out and "Signing teams" not in out  # no Xcode checks off macOS
    assert "• Not macOS: WebDriverAgent is launched without Xcode" in out
    assert f"✓ This config controls {UDID} (from IPHONE_MCP_UDID)" in out
    assert "✓ Launch without Xcode, runner com.x.xctrunner" in out
    assert "✓ Keep-awake during sessions: off" in out
    assert "iPhones set up: give each" not in out
    monkeypatch.delenv("IPHONE_MCP_UDID")
    assert cli.main(["doctor"]) == 0
    assert "• 2 iPhones set up: give each MCP server its own IPHONE_MCP_UDID" in capsys.readouterr().out


def test_doctor_without_runner_and_with_bad_policy(isolated_paths, monkeypatch, capsys):
    bad = isolated_paths / "policy.toml"
    bad.write_text("surprise = 1\n", encoding="utf-8")
    monkeypatch.setenv(policy.POLICY_ENV, str(bad))
    doctor_env(monkeypatch, mac=False)
    assert cli.main(["doctor"]) == 1
    out = capsys.readouterr().out
    assert "✗ Admin policy invalid, the server will not start" in out and "unknown keys" in out
    assert "• Launch without Xcode – install WebDriverAgent first" in out


def test_doctor_shows_active_policy(isolated_paths, monkeypatch, capsys):
    good = isolated_paths / "policy.toml"
    good.write_text("read_only = true\n", encoding="utf-8")
    monkeypatch.setenv(policy.POLICY_ENV, str(good))
    doctor_env(monkeypatch, mac=False)
    cli.main(["doctor"])
    assert f"• Admin policy {good}: read-only" in capsys.readouterr().out
