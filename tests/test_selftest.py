# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""`iphone-mcp selftest` with the iPhone tools replaced by scripted answers."""

import pytest

from iphone_mcp import selftest, server
from iphone_mcp.wda import WDAConnectionError

TOOLS = (
    "iphone_start_agent",
    "iphone_status",
    "iphone_screenshot",
    "iphone_press_button",
    "iphone_ui_tree",
    "iphone_close_app",
    "iphone_launch_app",
    "iphone_wait_for",
    "iphone_scroll",
    "iphone_tap_text",
    "iphone_keep_awake",
    "iphone_list_apps",
    "iphone_tap",
    "iphone_type",
    "iphone_open_url",
)
GOOD = {
    "iphone_start_agent": "WebDriverAgent is running, connected via USB.",
    "iphone_status": "Connected via: USB\nLocked: no",
    "iphone_screenshot": [object(), "430×932 points"],
    "iphone_ui_tree": '[Button] "General" @(1,2) 3×4',
    "iphone_list_apps": "Settings — com.apple.Preferences",
    "iphone_wait_for": "“com.apple.settings.general” is visible at (215, 400).",
}


class FakeClient:
    """The few direct WebDriverAgent calls of the extended run."""

    def __init__(self, fields=((1, 100),)):
        self.fields = fields  # (width, y) of each search field

    async def window_size(self):
        return 430, 932

    async def find_elements(self, using, value):
        assert (using, value) == ("class name", "XCUIElementTypeSearchField")
        return [str(i) for i in range(len(self.fields))]

    async def element_rect(self, eid):
        width, y = self.fields[int(eid)]
        return {"x": 20, "y": y, "width": width, "height": 40}

    async def active_app(self):
        return {"bundleId": "com.example.browser"}


@pytest.fixture
def phone(monkeypatch):
    """Replace every tool the selftest uses; returns (answers, calls, stops)."""
    answers = dict(GOOD)
    calls: list[str] = []
    stops: list[int] = []

    def tool(name):
        async def call(*args, **kwargs):
            calls.append(name)
            answer = answers.get(name, "Done.")
            if isinstance(answer, Exception):
                raise answer
            return answer

        return call

    for name in TOOLS:
        monkeypatch.setattr(server, name, tool(name))

    async def get():
        if not calls:
            raise WDAConnectionError("not running yet")
        return FakeClient()

    async def stop_wda():
        stops.append(1)
        return "stopped"

    monkeypatch.setattr(server.conn, "get", get)
    monkeypatch.setattr(server.conn, "stop_wda", stop_wda)
    monkeypatch.setattr(server.conn, "owner", "server")
    return answers, calls, stops


def test_text_and_ok_helpers():
    assert selftest._text(["a", 1, "b"]) == "a | <int> | b"
    assert selftest._text("plain") == "plain"
    assert selftest._ok("Tapped “General”.")
    assert not selftest._ok("Error: lost")
    assert not selftest._ok("Scrolled down.\nTimeout after 10s")
    assert not selftest._ok(["Only 1 matches"])


def test_all_steps_pass(phone, capsys):
    _, calls, stops = phone
    assert selftest.run() == 0
    out = capsys.readouterr().out
    assert out.count("✓") == 18 and "✗" not in out
    assert "All checks passed." in out
    assert calls[0] == "iphone_start_agent" and calls[-1] == "iphone_list_apps"
    assert stops == [1]  # started by the selftest, so stopped again
    assert server.conn.owner == "cli"


def test_stops_when_agent_is_not_usable(phone, capsys):
    answers, calls, _ = phone
    answers["iphone_status"] = "Connected via: USB\nLocked: yes"
    assert selftest.run() == 1
    out = capsys.readouterr().out
    assert "✗ Status: unlocked" in out and "the agent is not usable yet" in out
    assert calls == ["iphone_start_agent", "iphone_status"]
    assert "1 check(s) failed." in out


def test_stops_when_iphone_locks_itself(phone, capsys):
    answers, calls, _ = phone
    answers["iphone_scroll"] = WDAConnectionError("The iPhone is locked")
    assert selftest.run() == 1
    out = capsys.readouterr().out
    assert "✗ Scroll down" in out and "WDAConnectionError: The iPhone is locked" in out
    assert "the iPhone locked itself" in out
    assert "iphone_list_apps" not in calls


def test_counts_failed_steps_and_marks_optional_ones(phone, monkeypatch, capsys):
    answers, _, stops = phone
    answers["iphone_wait_for"] = "Timeout after 10s: “General” is not visible."
    answers["iphone_list_apps"] = "App list unavailable (needs the cable or Wi-Fi sync)."

    async def connected():
        return FakeClient()

    monkeypatch.setattr(server.conn, "get", connected)
    assert selftest.run() == 1
    out = capsys.readouterr().out
    assert "4 check(s) failed." in out  # the three waits for 'General' and the tap on it
    assert "• App list" in out
    assert stops == []  # the agent was already running: leave it running


@pytest.fixture
def extended_phone(phone, monkeypatch):
    client = FakeClient()

    async def get():
        return client

    async def no_wait(_):
        return None

    monkeypatch.setattr(server.conn, "get", get)
    monkeypatch.setattr(selftest.asyncio, "sleep", no_wait)
    return *phone, client


def test_default_run_neither_types_nor_opens_urls(phone, capsys):
    _, calls, _ = phone
    assert selftest.run() == 0
    assert not {"iphone_type", "iphone_open_url", "iphone_tap"} & set(calls)
    assert "iphone_type, iphone_open_url" in capsys.readouterr().out


def test_extended_run_types_clears_and_closes_the_browser(extended_phone, monkeypatch, capsys):
    typed, closed = [], []

    async def type_(text, submit=False, replace=False):
        typed.append((text, submit, replace))
        return "Typed."

    async def close(app):
        closed.append(app)
        return "Terminated."

    monkeypatch.setattr(server, "iphone_type", type_)
    monkeypatch.setattr(server, "iphone_close_app", close)
    assert selftest.run(extended=True) == 0
    out = capsys.readouterr().out
    assert out.count("✓") == 26 and "✗" not in out
    assert "Extended:" in out and "iphone_type" not in out
    assert typed == [("iphone-mcp", False, True), ("", False, True)]  # never submitted
    assert closed == [selftest.SETTINGS, selftest.SETTINGS, "com.example.browser"]


def test_extended_run_scrolls_to_a_hidden_search_field(extended_phone, capsys):
    _, calls, _, client = extended_phone
    client.fields = ((300, -60), (0, 100))
    assert selftest.run(extended=True) == 1
    assert "no search field found" in capsys.readouterr().out
    assert calls.count("iphone_scroll") == 4  # two of the default run, two to look for the field


def test_extended_run_closes_nothing_without_the_page(extended_phone, monkeypatch, capsys):
    closed = []

    async def wait_for(text, **kwargs):
        return "Timeout after 1s" if text == selftest.PAGE_TITLE else "visible"

    async def close(app):
        closed.append(app)
        return "Terminated."

    monkeypatch.setattr(server, "iphone_wait_for", wait_for)
    monkeypatch.setattr(server, "iphone_close_app", close)
    assert selftest.run(extended=True) == 1
    assert "nothing closed" in capsys.readouterr().out
    assert closed == [selftest.SETTINGS, selftest.SETTINGS]


def test_general_is_scrolled_into_view(phone, monkeypatch):
    """Off the screen first, then behind the search bar, then free."""
    _, calls, _ = phone
    calls.append("connected")
    answers = iter(["Timeout after 4s", "visible at (215, 900).", "visible at (215, 640)."])

    async def wait_for(text, **kwargs):
        return next(answers)

    monkeypatch.setattr(server, "iphone_wait_for", wait_for)
    assert selftest.asyncio.run(selftest._show_general()) == "visible at (215, 640)."
    assert calls.count("iphone_scroll") == 2


def test_general_is_not_tapped_when_missing(phone):
    answers, calls, _ = phone
    calls.append("connected")
    answers["iphone_wait_for"] = "Timeout after 1s"
    assert selftest.asyncio.run(selftest._tap_general()) == "Timeout after 1s"
    assert "iphone_tap_text" not in calls
