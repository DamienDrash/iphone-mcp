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
)
GOOD = {
    "iphone_start_agent": "WebDriverAgent is running, connected via USB.",
    "iphone_status": "Connected via: USB\nLocked: no",
    "iphone_screenshot": [object(), "430×932 points"],
    "iphone_ui_tree": '[Button] "General" @(1,2) 3×4',
    "iphone_list_apps": "Settings — com.apple.Preferences",
}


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
        raise WDAConnectionError("not running yet")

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
        return object()

    monkeypatch.setattr(server.conn, "get", connected)
    assert selftest.run() == 1
    out = capsys.readouterr().out
    assert "3 check(s) failed." in out  # the three waits for 'General'
    assert "• App list" in out
    assert stops == []  # the agent was already running: leave it running
