# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""What `iphone-mcp mirror` and the MCP servers for the same iPhone tell each other, through state.json.

The mirror writes that it is open and whether the person has paused the agent. The servers obey the pause and
write which tool is running and where it touches, so the mirror can show it. Text the agent types is never
written. Without an open mirror nothing is recorded, and a pause ends with the mirror process.
"""

from __future__ import annotations

import os
import time

from . import paths

Point = tuple[float, float]  # position as a share of the screen width and height, 0 to 1


def _open_state(udid: str | None) -> dict | None:
    state = paths.device_state(udid)
    pid = state.get("mirror_pid")
    if not isinstance(pid, int) or not paths.pid_alive(pid):
        return None
    if pid != os.getpid():  # after a crash or power cut the number may belong to another program
        name, expected = paths.process_name(pid), state.get("mirror_process")
        if name and expected and name != expected:
            return None
    return state


def mirror_pid(udid: str | None) -> int | None:
    """Process of the mirror that is open for this iPhone, or None."""
    state = _open_state(udid)
    return state["mirror_pid"] if state else None


def opened(udid: str | None) -> None:
    pid = os.getpid()
    paths.update_device_state(
        udid, mirror_pid=pid, mirror_process=paths.process_name(pid), agent_paused=False, agent_activity=None
    )


def closed(udid: str | None) -> None:
    if paths.device_state(udid).get("mirror_pid") == os.getpid():
        paths.update_device_state(udid, mirror_pid=None, mirror_process=None, agent_paused=False, agent_activity=None)


def set_paused(udid: str | None, paused: bool) -> None:
    paths.update_device_state(udid, agent_paused=paused)


def paused(udid: str | None) -> bool:
    state = _open_state(udid)
    return bool(state and state.get("agent_paused"))


def activity(udid: str | None) -> dict | None:
    return paths.device_state(udid).get("agent_activity")


def record(udid: str | None, tool: str | None = None, touch: list[Point] | None = None) -> None:
    """Note the tool that starts now, or where the running tool touches. Does nothing without an open mirror."""
    state = _open_state(udid)
    if state is None:
        return
    last = state.get("agent_activity") or {}
    paths.update_device_state(
        udid,
        agent_activity={
            "n": last.get("n", 0) + 1,
            "time": time.time(),
            "tool": tool or last.get("tool"),
            "touch": [[round(x, 4), round(y, 4)] for x, y in touch] if touch else None,
        },
    )
