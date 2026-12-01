# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Batch, drag, alerts, clipboard and device selection against a simulated WebDriverAgent."""

import base64
import json

import httpx
import pytest

from iphone_mcp import paths, remote, server
from tests.test_tools import SID, FakeWDA, pointer_steps, run

RUNNER = "com.example.wda.xctrunner"


class AlertWDA(FakeWDA):
    def __init__(self) -> None:
        super().__init__()
        self.alert: str | None = None
        self.buttons = ["Don’t Allow", "Allow"]
        self.front = "com.apple.Preferences"
        self.pasteboard = ""

    def handler(self, request: httpx.Request) -> httpx.Response:
        s = f"/session/{SID}"
        if request.url.path == f"{s}/alert/text":
            self.calls.append((request.method, request.url.path, None))
            if self.alert is None:
                return httpx.Response(404, json={"value": {"error": "no such alert", "message": "none"}})
            return self._v(self.alert)
        if request.url.path == f"{s}/wda/alert/buttons":
            return self._v(self.buttons)
        if request.url.path == "/wda/activeAppInfo":
            return self._v({"bundleId": self.front})
        if request.url.path == f"{s}/wda/getPasteboard":
            return self._v(base64.b64encode(self.pasteboard.encode()).decode())
        if request.url.path == f"{s}/wda/setPasteboard":
            if self.front == RUNNER:  # iOS 27: only the app in front can write the clipboard
                self.pasteboard = base64.b64decode(json.loads(request.content)["content"]).decode()
        if request.url.path == f"{s}/wda/apps/launch":
            self.front = json.loads(request.content)["bundleId"]
        if request.url.path == "/wda/homescreen":
            self.front = "com.apple.springboard"
        return super().handler(request)


@pytest.fixture
def awda(monkeypatch):
    fake = AlertWDA()
    client = server.WDAClient("http://wda")
    client._http = httpx.AsyncClient(base_url="http://wda", transport=httpx.MockTransport(fake.handler))

    async def get():
        return client

    monkeypatch.setattr(server.conn, "get", get)
    return fake


def test_tap_text_long_press(awda):
    awda.element_rounds = [["e1"]]
    awda.elements["e1"] = {"x": 10, "y": 100, "width": 100, "height": 40}
    out = run(server.iphone_tap_text("Photo", gesture="long", hold_seconds=2))
    assert out.startswith("Long-pressed (2.0s) “Photo” at (60, 120)")
    steps = pointer_steps(awda.posted("/actions")[-1])
    assert {"type": "pause", "duration": 2000} in steps


def test_drag_holds_before_moving(awda):
    out = run(server.iphone_drag(50, 100, 300, 600, hold_seconds=0.8, duration_ms=1000))
    assert out.startswith("Dragged (50,100) → (300,600)")
    steps = pointer_steps(awda.posted("/actions")[-1])
    kinds = [s["type"] for s in steps]
    assert kinds == ["pointerMove", "pointerDown", "pause", "pointerMove", "pause", "pointerUp"]
    assert steps[2]["duration"] == 800 and steps[3]["duration"] == 1000


def test_alert_read_accept_and_missing(awda):
    assert run(server.iphone_alert("read")).startswith("No alert on screen")
    awda.alert = "“Maps” would like to use your location"
    read = run(server.iphone_alert("read"))
    assert "use your location" in read and "Allow" in read
    assert run(server.iphone_alert("accept", button="Allow")) == "Accepted the alert with “Allow”."
    assert awda.posted("/alert/accept")[-1] == {"name": "Allow"}
    assert run(server.iphone_alert("dismiss")) == "Dismissed the alert."
    assert run(server.iphone_alert("accept", button="Maybe")).startswith("Error: no button")


def test_set_clipboard_brings_the_agent_to_front_and_returns(awda, monkeypatch):
    monkeypatch.setattr(server.paths, "wda_config", lambda udid: {"runner_bundle_id": RUNNER})
    assert run(server.iphone_set_clipboard("héllo\nworld")) == "Clipboard set (11 characters) and checked."
    body = awda.posted("/wda/setPasteboard")[-1]
    assert base64.b64decode(body["content"]).decode() == "héllo\nworld"
    assert [b["bundleId"] for b in awda.posted("/wda/apps/launch")] == [RUNNER, "com.apple.Preferences"]
    assert awda.front == "com.apple.Preferences" and awda.pasteboard == "héllo\nworld"


def test_set_clipboard_from_the_home_screen_goes_back_home(awda, monkeypatch):
    monkeypatch.setattr(server.paths, "wda_config", lambda udid: {"runner_bundle_id": RUNNER})
    awda.front = "com.apple.springboard"
    assert run(server.iphone_set_clipboard("x")).endswith("and checked.")
    assert awda.front == "com.apple.springboard"


def test_set_clipboard_reports_when_ios_refuses(awda, monkeypatch):
    monkeypatch.setattr(server.paths, "wda_config", lambda udid: {"runner_bundle_id": "com.other"})
    assert run(server.iphone_set_clipboard("x")) == "Error: iOS did not accept the new clipboard content."
    assert awda.front == "com.apple.Preferences"
    monkeypatch.setattr(server.paths, "wda_config", lambda udid: {})
    assert "not verified" in run(server.iphone_set_clipboard("x"))


def S(tool, **kw):  # noqa: N802 - short step builder
    return server.Step(tool=tool, **kw)


def test_batch_runs_all_steps_and_finishes_with_screenshot(awda):
    out = run(
        server.iphone_batch(
            [S("iphone_tap", args={"x": 10, "y": 20}), S("iphone_type", args={"text": "hi", "submit": True})],
            finish="screenshot",
        )
    )
    assert "1. ✓ iphone_tap: Tapped at (10, 20)." in out[0]
    assert "2. ✓ iphone_type" in out[0] and out[0].endswith("All 2 steps ran (2 succeeded).")
    assert len(out) == 3 and out[2] == "430×932 points"
    assert awda.posted("/wda/keys")[-1] == {"value": list("hi\n")}


def test_batch_stops_at_failed_step_unless_optional(awda):
    awda.element_rounds = [[]]
    steps = [S("iphone_tap_text", args={"text": "Nope"}), S("iphone_tap", args={"x": 1, "y": 1})]
    out = run(server.iphone_batch(steps))[0]
    assert "1. ✗ iphone_tap_text" in out and "2." not in out and "Stopped after step 1 of 2" in out
    steps[0] = S("iphone_tap_text", args={"text": "Nope"}, optional=True)
    out = run(server.iphone_batch(steps))[0]
    assert "2. ✓ iphone_tap" in out and "All 2 steps ran (1 succeeded)." in out


def test_batch_reports_invalid_arguments(awda):
    out = run(server.iphone_batch([S("iphone_tap", args={"x": -5, "y": 1})]))[0]
    assert "1. ✗ iphone_tap: Error:" in out
    assert not awda.posted("/actions")


def test_batch_cannot_reach_a_tool_the_policy_removed(awda, monkeypatch):
    removed = server.mcp._tool_manager._tools.pop("iphone_type")
    try:
        out = run(server.iphone_batch([S("iphone_type", args={"text": "x"})]))[0]
    finally:
        server.mcp._tool_manager._tools["iphone_type"] = removed
    assert "1. ✗ iphone_type: Error:" in out
    assert not awda.posted("/wda/keys")


def test_batch_stops_when_the_phone_locks(awda):
    awda.locked = True
    out = run(server.iphone_batch([S("iphone_tap", args={"x": 1, "y": 1}), S("iphone_tap", args={"x": 2, "y": 2})]))
    assert "Stopped after step 1: the iPhone is locked." in out[0]
    assert len(awda.posted("/actions")) == 1


def test_batch_rejects_tools_outside_the_list():
    with pytest.raises(ValueError):
        server.Step(tool="iphone_batch")
    with pytest.raises(ValueError):
        server.Step(tool="iphone_select_device")


def test_select_device_rules(monkeypatch):
    conn = server.conn
    monkeypatch.setattr(conn, "udid", "AAAA0000")
    monkeypatch.setattr(paths, "configured_devices", lambda: {"AAAA0000": {}, "BBBB1111": {}})
    monkeypatch.setattr(paths, "register_client", lambda *a: None)
    monkeypatch.setattr(paths, "unregister_client", lambda *a: [])
    monkeypatch.setenv("IPHONE_MCP_UDID", "AAAA0000")
    assert "pinned" in run(server.iphone_select_device("BBBB1111"))
    monkeypatch.delenv("IPHONE_MCP_UDID")
    assert "not set up" in run(server.iphone_select_device("CCCC2222"))
    monkeypatch.setattr(conn, "owns_running_agent", lambda: True)
    assert "iphone_stop_agent" in run(server.iphone_select_device("BBBB1111"))
    monkeypatch.setattr(conn, "owns_running_agent", lambda: False)
    selected = []

    async def select(udid):
        selected.append(udid)

    monkeypatch.setattr(conn, "select", select)
    assert run(server.iphone_select_device("BBBB1111")).startswith("Now controlling BBBB1111")
    assert selected == ["BBBB1111"]
    assert run(server.iphone_select_device("AAAA0000")) == "Already controlling AAAA0000."


def test_connection_select_switches_udid(monkeypatch):
    from iphone_mcp.connection import Connection

    monkeypatch.delenv("IPHONE_MCP_UDID", raising=False)
    c = Connection()
    run(c.select("BBBB1111"))
    assert c.udid == "BBBB1111" and c.udid_source == "iphone_select_device" and c.client is None
    assert not c.owns_running_agent()


def test_list_devices_marks_controlled_and_setup(monkeypatch):
    monkeypatch.setattr(server.conn, "udid", "AAAA0000")

    async def cd():
        return [{"udid": "AAAA0000", "name": "Work", "model": "iPhone 15", "os": "26.1", "transportType": "wired"}]

    class Dev:
        serial, connection_type = "BBBB1111", "Network"

    async def um():
        return [Dev()]

    monkeypatch.setattr(server, "coredevice_devices", cd)
    monkeypatch.setattr(server, "usbmux_devices_all", um)
    monkeypatch.setattr(paths, "configured_devices", lambda: {"AAAA0000": {}, "CCCC2222": {"name": "Old"}})
    out = run(server.iphone_list_devices()).splitlines()
    assert out[0] == "Work (iPhone 15, iOS 26.1) — UDID AAAA0000, via cable [controlled by this server, set up]"
    assert out[1] == "UDID BBBB1111, via Wi-Fi sync [not set up]"
    assert out[2] == "Old — UDID CCCC2222, not reachable right now [set up]"


def test_audit_lists_the_tools_of_a_batch():
    body = json.dumps(
        {
            "method": "tools/call",
            "params": {
                "name": "iphone_batch",
                "arguments": {"steps": [{"tool": "iphone_tap"}, {"tool": "iphone_type"}]},
            },
        }
    ).encode()
    assert remote.call_details(body) == [("iphone_batch", ["iphone_tap", "iphone_type"])]
    big = {"method": "tools/call", "params": {"name": "iphone_batch", "arguments": {"steps": [{}] * 60}}}
    steps = remote.call_details(json.dumps(big).encode())[0][1]
    assert len(steps) == 51 and steps[-1] == "(+10 more)"


def test_tap_point_avoids_the_home_indicator():
    size = (430, 932)
    assert server.tap_point({"x": 0, "y": 100, "width": 400, "height": 40}, size) == (200, 120)
    assert server.tap_point({"x": 20, "y": 888, "width": 390, "height": 53}, size) == (215, 893)
    assert server.tap_point({"x": 20, "y": -30, "width": 390, "height": 60}, size) == (215, 15)
    assert server.tap_point({"x": 20, "y": 900, "width": 390, "height": 53}, size) is None


def test_tap_text_scrolls_an_element_at_the_bottom_into_view(awda):
    awda.element_rounds = [["e1"], ["e2"]]
    awda.elements["e1"] = {"x": 20, "y": 888, "width": 390, "height": 53}
    awda.elements["e2"] = {"x": 20, "y": 600, "width": 390, "height": 53}
    out = run(server.iphone_tap_text("General"))
    assert out == "Tapped “General” at (215, 626) after scrolling it into view — match 1 of 1."
    scroll, tap = (pointer_steps(b) for b in awda.posted("/actions"))
    assert scroll[0]["y"] > scroll[3]["y"]  # finger moved up = content moved up
    assert tap[0]["y"] == 626.5


def test_tap_text_refuses_an_element_still_under_the_home_indicator(awda):
    awda.element_rounds = [["e1"]]
    awda.elements["e1"] = {"x": 20, "y": 905, "width": 390, "height": 53}
    out = run(server.iphone_tap_text("General"))
    assert "under the home indicator" in out
    assert len(awda.posted("/actions")) == 1  # only the scroll, no tap
