# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""`iphone-mcp selftest`: exercise the tools on the real iPhone with harmless actions.

It only reads the screen, opens the Settings app, scrolls, opens "General" and goes back. It uses Apple's
locale-independent element identifiers (e.g. ``com.apple.settings.general``), so it works in any language.

``--extended`` also types into the search field of Settings, clears it again, opens example.com and closes the
browser. Nothing is sent, bought, deleted or changed in the settings; the page stays behind as a browser tab.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from typing import Any

from . import server
from .i18n import t

SETTINGS = "com.apple.Preferences"
GENERAL = "com.apple.settings.general"

SAMPLE_TEXT = "iphone-mcp"
URL = "https://example.com"
PAGE_TITLE = "Example Domain"

Step = tuple[str, Callable[[], Awaitable[Any]], Callable[[Any], bool] | None]

FAIL_MARKERS = ("Error:", "Timeout", "No visible element", "Only ", "not found")


def _text(result: Any) -> str:
    if isinstance(result, list):
        return " | ".join(r if isinstance(r, str) else f"<{type(r).__name__}>" for r in result)
    return str(result)


def _ok(result: Any) -> bool:
    text = _text(result)
    return not any(text.startswith(m) or f"\n{m}" in text for m in FAIL_MARKERS)


async def _show_general() -> str:
    """Bring "General" clear of the lower edge: hints from Apple above it can push it off the screen."""
    w = await server.conn.get()
    _, height = await w.window_size()
    result = ""
    for attempt in range(5):
        if attempt:
            await server.iphone_scroll("down", 0.3)
        result = await server.iphone_wait_for(GENERAL, timeout=4 if attempt == 0 else 1, exact=True)
        position = re.search(r"\(-?\d+, (-?\d+)\)", result)
        if position and int(position[1]) < height * 0.8:  # below that, the search bar may cover it
            break
    return result


async def _tap_general() -> str:
    shown = await _show_general()
    return await server.iphone_tap_text(GENERAL, exact=True) if _ok(shown) else shown


async def _focus_search() -> str:
    """Tap the search field, found by its type because its label is translated."""
    w = await server.conn.get()
    for attempt in range(3):
        _, height = await w.window_size()
        for eid in await w.find_elements("class name", "XCUIElementTypeSearchField"):
            r = await w.element_rect(eid)
            x, y = r["x"] + r["width"] / 2, r["y"] + r["height"] / 2
            if r["width"] > 0 and r["height"] > 0 and 0 < y < height:
                result = await server.iphone_tap(x, y)
                await asyncio.sleep(1)  # the keyboard slides in
                return result
        if attempt < 2:
            await server.iphone_scroll("up", 0.3)  # before iOS 26 the field hides above the list
    return "Error: no search field found in Settings."


async def _close_browser() -> str:
    """Close the browser showing the test page (the default browser, not always Safari)."""
    if not _ok(await server.iphone_wait_for(PAGE_TITLE, timeout=1)):
        return "Error: the test page is not on screen, nothing closed."
    app = await (await server.conn.get()).active_app()
    return await server.iphone_close_app(app["bundleId"])


def _typing_steps() -> list[Step]:
    return [
        (t("selftest.step.search_field"), _focus_search, None),
        (t("selftest.step.type"), lambda: server.iphone_type(SAMPLE_TEXT, replace=True), None),
        (t("selftest.step.typed"), lambda: server.iphone_wait_for(SAMPLE_TEXT, timeout=10), None),
        (t("selftest.step.clear"), lambda: server.iphone_type("", replace=True), None),
        (t("selftest.step.cleared"), lambda: server.iphone_wait_for(SAMPLE_TEXT, timeout=10, gone=True), None),
    ]


def _browser_steps() -> list[Step]:
    return [
        (t("selftest.step.open_url"), lambda: server.iphone_open_url(URL), None),
        (t("selftest.step.page"), lambda: server.iphone_wait_for(PAGE_TITLE, timeout=20), None),
        (t("selftest.step.close_browser"), _close_browser, None),
    ]


async def _run(extended: bool = False) -> int:
    steps: list[Step] = [
        (t("selftest.step.start"), server.iphone_start_agent, lambda r: "running" in _text(r)),
        (t("selftest.step.status"), server.iphone_status, lambda r: "Locked: no" in _text(r)),
        (
            t("selftest.step.screenshot"),
            lambda: server.iphone_screenshot(quality=40),
            lambda r: isinstance(r, list) and len(r) >= 2,
        ),
        (t("selftest.step.home"), lambda: server.iphone_press_button("home"), None),
        (t("selftest.step.ui_tree"), server.iphone_ui_tree, lambda r: "[" in _text(r)),
        (t("selftest.step.close_fresh"), lambda: server.iphone_close_app(SETTINGS), None),
        (t("selftest.step.launch"), lambda: server.iphone_launch_app(SETTINGS), None),
        (t("selftest.step.wait_general"), _show_general, None),
        (t("selftest.step.scroll_down"), lambda: server.iphone_scroll("down", 0.3), None),
        (t("selftest.step.scroll_up"), lambda: server.iphone_scroll("up", 0.3), None),
        (t("selftest.step.tap_general"), _tap_general, None),
        (
            t("selftest.step.wait_left"),
            lambda: server.iphone_wait_for(GENERAL, timeout=10, gone=True, exact=True),
            None,
        ),
        (t("selftest.step.back"), lambda: server.iphone_tap_text("BackButton", exact=True), None),
        (t("selftest.step.wait_again"), _show_general, None),
        *(_typing_steps() if extended else []),
        (t("selftest.step.keep_awake"), lambda: server.iphone_keep_awake(True), None),
        (t("selftest.step.close"), lambda: server.iphone_close_app(SETTINGS), None),
        *(_browser_steps() if extended else []),
        (t("selftest.step.home"), lambda: server.iphone_press_button("home"), None),
    ]
    optional = [(t("selftest.step.app_list"), lambda: server.iphone_list_apps(SETTINGS))]

    started_here = False
    try:
        await server.conn.get()
    except Exception:  # noqa: BLE001
        started_here = True
    server.conn.owner = "cli"

    failed = 0
    print(t("selftest.heading"))
    if extended:
        print(t("selftest.extended_note"))
    for name, call, check in steps:
        t0 = time.monotonic()
        try:
            result = await call()
            ok = check(result) if check else _ok(result)
            detail = _text(result).replace("\n", " / ")
        except Exception as e:  # noqa: BLE001
            ok, detail = False, f"{type(e).__name__}: {e}"
        mark = "✓" if ok else "✗"
        print(f"{mark} {name:<34} {time.monotonic() - t0:5.1f}s  {detail[:110]}")
        if "is locked" in detail or "SleepLockScreen" in detail or "could not be, unlocked" in detail:
            failed += 1  # an interrupted run never counts as passed
            print(t("selftest.stopped_locked"))
            break
        if not ok:
            failed += 1
            if name in (t("selftest.step.start"), t("selftest.step.status")):
                print(t("selftest.stopped_agent"))
                break
    else:
        for name, call in optional:
            result = await call()
            mark = "✓" if _ok(result) and "unavailable" not in _text(result) else "•"
            print(f"{mark} {name:<34}         {_text(result).splitlines()[0][:110]}")

    if started_here:
        await server.conn.stop_wda()
    print("\n" + (t("selftest.all_passed") if not failed else t("selftest.failed", count=failed)))
    print(t("selftest.not_exercised_extended") if extended else t("selftest.not_exercised"))
    return 1 if failed else 0


def run(extended: bool = False) -> int:
    return asyncio.run(_run(extended))
