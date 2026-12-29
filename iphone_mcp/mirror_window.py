# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The floating iPhone: a window without title bar or background that shows the mirror's page.

It runs as a process of its own, because every windowing system wants the main thread. The link with the key
comes in on stdin (arguments are visible to other programs), followed by commands such as a new size. When the
window closes, the process ends, and with it the mirror; when the mirror ends, stdin ends and the window closes.
The page has no access to this process: what it wants goes through the mirror's web server like everything else.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import threading
from collections.abc import Iterable
from typing import Any

USER_AGENT = "iphone-mcp-window"
SIZE = (430, 860)
SMALLEST = (180, 240)


def available() -> bool:
    if sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return False
    return importlib.util.find_spec("webview") is not None


def drag(window: Any) -> None:
    """Let macOS move the window with the mouse, across screens and with snapping, until the button is released."""
    from AppKit import NSApp, NSEvent
    from PyObjCTools import AppHelper

    def start() -> None:
        native = window.native
        if not NSEvent.pressedMouseButtons() & 1:
            return
        event = NSApp.currentEvent()
        if event is None or event.window() != native or event.type() not in (1, 6):  # button down, dragged
            event = NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
                1, native.mouseLocationOutsideOfEventStream(), 0, 0, native.windowNumber(), None, 0, 1, 1
            )
        native.performWindowDragWithEvent_(event)

    AppHelper.callAfter(start)


def follow(window: Any, lines: Iterable[str]) -> None:
    """Carry out what the mirror sends, one JSON object per line, and close when it is gone."""
    for line in lines:
        command = json.loads(line)
        if "size" in command:
            window.resize(
                *(max(low, min(4000, int(value))) for low, value in zip(SMALLEST, command["size"], strict=True))
            )
        if "on_top" in command:
            window.on_top = bool(command["on_top"])
        if "drag" in command and sys.platform == "darwin":
            drag(window)
        if command.get("close"):
            break
    late = threading.Timer(3, os._exit, (0,))  # destroy() waits for a window that never came up
    late.daemon = True
    late.start()
    window.destroy()


def main() -> int:
    import webview

    url = sys.stdin.readline().strip()
    if not url.startswith("http://127.0.0.1:"):
        return 2
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
    webview.settings["DRAG_REGION_DIRECT_TARGET_ONLY"] = True  # the frame moves the window, the screen does not
    window: Any = webview.create_window(
        "iPhone",
        url,
        width=SIZE[0],
        height=SIZE[1],
        min_size=SMALLEST,
        frameless=True,
        easy_drag=False,
        transparent=True,
        shadow=False,
    )
    # AppKit leaves its event loop only with the next event, which may never come once the window is gone
    window.events.closed += lambda: threading.Timer(1, os._exit, (0,)).start()
    webview.start(follow, (window, sys.stdin), user_agent=USER_AGENT + (" macos" if sys.platform == "darwin" else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
