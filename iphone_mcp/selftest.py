# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""`iphone-mcp selftest`: exercise the tools on the real iPhone with harmless actions.

It only reads the screen, opens the Settings app, scrolls, opens "General" and goes back. It uses Apple's
locale-independent element identifiers (e.g. ``com.apple.settings.general``), so it works in any language.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

from . import server
from .i18n import t

SETTINGS = "com.apple.Preferences"
GENERAL = "com.apple.settings.general"

FAIL_MARKERS = ("Error:", "Timeout", "No visible element", "Only ", "not found")


def _text(result: Any) -> str:
    if isinstance(result, list):
        return " | ".join(r if isinstance(r, str) else f"<{type(r).__name__}>" for r in result)
    return str(result)


def _ok(result: Any) -> bool:
    text = _text(result)
    return not any(text.startswith(m) or f"\n{m}" in text for m in FAIL_MARKERS)


async def _run() -> int:
    steps: list[tuple[str, Callable[[], Awaitable[Any]], Callable[[Any], bool] | None]] = [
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
        (t("selftest.step.wait_general"), lambda: server.iphone_wait_for(GENERAL, timeout=10, exact=True), None),
        (t("selftest.step.scroll_down"), lambda: server.iphone_scroll("down", 0.3), None),
        (t("selftest.step.scroll_up"), lambda: server.iphone_scroll("up", 0.3), None),
        (t("selftest.step.tap_general"), lambda: server.iphone_tap_text(GENERAL, exact=True), None),
        (
            t("selftest.step.wait_left"),
            lambda: server.iphone_wait_for(GENERAL, timeout=10, gone=True, exact=True),
            None,
        ),
        (t("selftest.step.back"), lambda: server.iphone_tap_text("BackButton", exact=True), None),
        (t("selftest.step.wait_again"), lambda: server.iphone_wait_for(GENERAL, timeout=10, exact=True), None),
        (t("selftest.step.keep_awake"), lambda: server.iphone_keep_awake(True), None),
        (t("selftest.step.close"), lambda: server.iphone_close_app(SETTINGS), None),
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
    print(t("selftest.not_exercised"))
    return 1 if failed else 0


def run() -> int:
    return asyncio.run(_run())
