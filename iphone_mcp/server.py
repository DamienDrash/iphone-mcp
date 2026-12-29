# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""MCP server: control a real iPhone over USB or Wi-Fi through WebDriverAgent."""

from __future__ import annotations

import asyncio
import contextvars
import functools
import io
import json
import logging
import os
import signal
import sys
import unicodedata
from pathlib import Path
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from PIL import Image as PILImage
from pydantic import BaseModel, Field

from . import autounlock, mirror_state, paths, skills
from . import policy as _policy
from .connection import Connection, coredevice_devices, usbmux_devices_all
from .wda import WDAClient, WDAConnectionError, WDAError

for _name in ("pymobiledevice3", "httpx", "httpcore", "asyncio"):
    logging.getLogger(_name).setLevel(logging.CRITICAL)

PAUSED_NOTE = (
    "The person at the iPhone mirror has paused you: until they press Resume there, you can neither see nor "
    "control the iPhone. Do not retry; tell the user and wait for them."
)


class PausableServer(MCPServer):
    """MCP server that obeys the pause button of `iphone-mcp mirror`. Every tool call passes through call_tool,
    including each step of iphone_batch."""

    async def call_tool(self, name: str, arguments: dict[str, Any], context: Any = None) -> Any:
        if mirror_state.paused(conn.udid):
            raise ToolError(PAUSED_NOTE)
        mirror_state.record(conn.udid, tool=name)
        result = await super().call_tool(name, arguments, context)
        if mirror_state.paused(conn.udid):  # paused meanwhile: what the tool saw may already be private
            raise ToolError(f"{PAUSED_NOTE} The step that was running ({name}) may have been carried out.")
        return result


mcp = PausableServer(
    "iphone",
    instructions=(
        "Controls a real, physical iPhone. Coordinates are iOS points, not pixels: iphone_screenshot returns an "
        "image scaled to points, so a position in the image can be passed straight to iphone_tap. "
        "Typical loop: look (iphone_ui_tree is cheaper and more precise, iphone_screenshot for visuals) → act "
        "(iphone_tap_text / iphone_tap / iphone_swipe / iphone_type) → iphone_wait_for or look again. "
        "For a sequence you are sure of, iphone_batch runs several steps in one call. "
        "If there is no connection, call iphone_start_agent first. While connected, the screen is kept from "
        "auto-locking (iphone_keep_awake). If the iPhone is locked, call iphone_lock(action='unlock'); if it still needs a "
        "passcode, the user must enter it. Ask the user before anything with real-world effect "
        "(sending messages, purchases, payments, deleting data, changing account or security settings). "
        f"More help, with use cases: read the resource {skills.URI}."
    ),
    extensions=[skills.Skills()],
)
conn = Connection()

KNOWN_APPS = {
    # English and German display names of common Apple apps
    "settings": "com.apple.Preferences",
    "einstellungen": "com.apple.Preferences",
    "safari": "com.apple.mobilesafari",
    "photos": "com.apple.mobileslideshow",
    "fotos": "com.apple.mobileslideshow",
    "camera": "com.apple.camera",
    "kamera": "com.apple.camera",
    "messages": "com.apple.MobileSMS",
    "nachrichten": "com.apple.MobileSMS",
    "mail": "com.apple.mobilemail",
    "maps": "com.apple.Maps",
    "karten": "com.apple.Maps",
    "notes": "com.apple.mobilenotes",
    "notizen": "com.apple.mobilenotes",
    "calendar": "com.apple.mobilecal",
    "kalender": "com.apple.mobilecal",
    "app store": "com.apple.AppStore",
    "music": "com.apple.Music",
    "musik": "com.apple.Music",
    "phone": "com.apple.mobilephone",
    "telefon": "com.apple.mobilephone",
    "clock": "com.apple.mobiletimer",
    "uhr": "com.apple.mobiletimer",
    "weather": "com.apple.weather",
    "wetter": "com.apple.weather",
    "files": "com.apple.DocumentsApp",
    "dateien": "com.apple.DocumentsApp",
    "reminders": "com.apple.reminders",
    "erinnerungen": "com.apple.reminders",
    "contacts": "com.apple.MobileAddressBook",
    "kontakte": "com.apple.MobileAddressBook",
    "health": "com.apple.Health",
    "wallet": "com.apple.Passbook",
    "shortcuts": "com.apple.shortcuts",
    "kurzbefehle": "com.apple.shortcuts",
    "testflight": "com.apple.TestFlight",
    "calculator": "com.apple.calculator",
    "rechner": "com.apple.calculator",
    "books": "com.apple.iBooks",
    "bücher": "com.apple.iBooks",
    "podcasts": "com.apple.podcasts",
    "translate": "com.apple.Translate",
    "übersetzen": "com.apple.Translate",
    "freeform": "com.apple.freeform",
    "freiform": "com.apple.freeform",
    "voice memos": "com.apple.VoiceMemos",
    "sprachmemos": "com.apple.VoiceMemos",
    "facetime": "com.apple.facetime",
    "home": "com.apple.Home",
    "stocks": "com.apple.stocks",
    "aktien": "com.apple.stocks",
    "find my": "com.apple.findmy",
    "wo ist?": "com.apple.findmy",
}
# The same apps in every other language Apple ships; generated by scripts/app_names.py
APPLE_APP_NAMES = Path(__file__).with_name("app_names.json")


def app_key(name: str) -> str:
    """An app name as people type it: no case, invisible characters or special spaces and apostrophes."""
    text = unicodedata.normalize("NFKC", name).replace("’", "'").replace("ʼ", "'").casefold()
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")  # soft hyphens, joiners, direction marks
    return " ".join(text.split())


@functools.cache
def apple_apps() -> dict[str, str]:
    """Name in any language (see app_key) -> bundle ID."""
    try:
        data = json.loads(APPLE_APP_NAMES.read_text("utf-8"))
    except (OSError, ValueError):
        data = {}
    return {name: bid for bid, names in data.items() for name in names}


# Element types shown in the UI tree even without a label
INTERACTIVE = {
    "Button",
    "Link",
    "Cell",
    "TextField",
    "SecureTextField",
    "SearchField",
    "TextView",
    "Switch",
    "Slider",
    "Toggle",
    "Tab",
    "Icon",
    "MenuItem",
    "SegmentedControl",
    "Picker",
    "PickerWheel",
    "Key",
    "Stepper",
}

LOCKED_NOTE = (
    "\nNote: the iPhone is locked (screen off or lock screen). Call iphone_lock(action='unlock'); "
    "if a passcode is required, ask the user to unlock it."
)


async def _wda() -> WDAClient:
    w = await conn.get()

    async def show_touch(points: list[tuple[float, float]]) -> None:
        if mirror_state.mirror_pid(conn.udid):
            width, height = await w.window_size()
            mirror_state.record(conn.udid, touch=[(x / width, y / height) for x, y in points])

    w.on_touch = show_touch
    return w


POLICY: _policy.Policy | None = None  # optional admin policy, set by apply_policy() at startup
REMOTE = False  # True under `iphone-mcp serve --http`


async def _guard(tool: str, w: WDAClient) -> None:
    """With an app allow-list, act only while an allowed app is in front (raises PolicyDenied)."""
    if POLICY and POLICY.allowed_apps and tool in _policy.IN_APP_TOOLS:
        POLICY.check_foreground(tool, str((await w.active_app()).get("bundleId", "")))


async def _lock_note(w: WDAClient) -> str:
    try:
        return LOCKED_NOTE if await w.is_locked() else ""
    except WDAError:
        return ""


_recovering = contextvars.ContextVar("iphone_mcp_recovering", default=False)


def _err(e: Exception) -> str:
    # Inside a @recovering tool, a lost connection is handed up so the agent can be restarted.
    if _recovering.get() and isinstance(e, WDAConnectionError):
        raise e
    return f"Error: {e}"


def recovering(fn):
    """Retry a device tool once after restarting WebDriverAgent when the connection was lost (crash, unplug)."""
    returns_list = fn.__annotations__.get("return") in ("list", list)

    def shaped(text: str):
        return [text] if returns_list else text

    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        token = _recovering.set(True)
        try:
            return await fn(*args, **kwargs)
        except WDAConnectionError as lost:
            if not conn.auto_recover:
                return shaped(f"Error: {lost}")
            try:
                await conn.recover()
            except WDAError as e:
                return shaped(f"Error: {lost}\nRestarting WebDriverAgent failed: {e}")
        finally:
            _recovering.reset(token)
        result = await fn(*args, **kwargs)  # second and last attempt
        note = "(WebDriverAgent had stopped and was restarted.) "
        if isinstance(result, list):
            return [*result, note.strip()]
        return note + result

    return wrapper


# ---------------------------------------------------------------- shared parameter types
X = Annotated[
    float,
    Field(
        description="Horizontal position in iOS points, from the left edge (0) to the screen width shown by iphone_status / iphone_screenshot.",
        ge=0,
    ),
]
Y = Annotated[
    float,
    Field(
        description="Vertical position in iOS points, from the top edge (0) to the screen height shown by iphone_status / iphone_screenshot.",
        ge=0,
    ),
]
APP = Annotated[
    str,
    Field(
        description="App name as shown on the home screen (e.g. 'Settings', 'Einstellungen', 'Safari') or bundle ID (e.g. 'com.apple.Preferences').",
        min_length=1,
    ),
]


def _ann(title: str, *, read_only: bool, destructive: bool = False, idempotent: bool = False) -> ToolAnnotations:
    # open_world: every tool acts on a real, external device
    return ToolAnnotations(
        title=title,
        read_only_hint=read_only,
        destructive_hint=destructive,
        idempotent_hint=idempotent,
        open_world_hint=True,
    )


# ---------------------------------------------------------------- connection
@mcp.tool(annotations=_ann("iPhone status", read_only=True, idempotent=True))
async def iphone_status() -> str:
    """Report the iPhone connection and state: which iPhone this server controls (name, model, UDID) and its
    iOS version, connection route (USB or Wi-Fi), screen size in points, whether it is locked, whether
    keep-awake is on, and the foreground app.

    Use it first in a session and whenever an action fails, to decide whether to call iphone_start_agent
    (no connection) or ask the user to unlock (locked). With several iPhones there is one server per iPhone;
    the UDID tells which one this is. Reads only; changes nothing on the phone."""
    lines = [
        f"Controls iPhone: {conn.udid} (from {conn.udid_source})"
        if conn.udid
        else "Controls iPhone: the first one found (no UDID set; see IPHONE_MCP_UDID)"
    ]
    info = await conn.coredevice_info()
    if info:
        transport = str(info.get("transportType") or "-")
        via = {"wired": "cable", "localNetwork": "Wi-Fi"}.get(transport, transport)
        lines.append(
            f"Device: {info.get('name')} ({info.get('model')}, iOS {info.get('os')}, UDID {info.get('udid')}), Xcode link: {info.get('tunnelState')} via {via}"
        )
    try:
        w = await _wda()
        size = await w.window_size()
        app = await w.active_app()
        lines += [
            f"Connected via: {conn.transport}",
            f"Screen: {size[0]}×{size[1]} points",
            f"Locked: {'yes' if await w.is_locked() else 'no'}",
            f"Keep-awake: {'on' if conn.keep_awake else 'off'}",
            f"Foreground app: {app.get('name') or app.get('bundleId', '?')} ({app.get('bundleId', '?')})",
        ]
    except WDAError as e:
        lines.append(str(e))
    return "\n".join(lines)


@mcp.tool(annotations=_ann("Start iPhone agent", read_only=False, idempotent=True))
async def iphone_start_agent() -> str:
    """Start WebDriverAgent on the iPhone and connect to it – required before any other iphone_* action.

    Call it when iphone_status or another tool reports no connection. It is safe to call again: if the
    agent already runs it just reports the connection. Starting takes 10–90 s, works over cable or Wi-Fi
    and needs the iPhone unlocked; if it is locked, the result says so and the user must unlock it.
    Returns the connection route on success or a concrete reason on failure."""
    try:
        return await conn.start_wda()
    except WDAError as e:
        return _err(e)


@mcp.tool(annotations=_ann("Stop iPhone agent", read_only=False, idempotent=True))
async def iphone_stop_agent() -> str:
    """Stop WebDriverAgent on the iPhone and close the connection.

    Use it when the session is finished, so the automation port on the phone is no longer open. Afterwards
    every other iphone_* tool fails until iphone_start_agent is called again. Leaves apps and data untouched."""
    return await conn.stop_wda()


@mcp.tool(annotations=_ann("List iPhones", read_only=True, idempotent=True))
async def iphone_list_devices() -> str:
    """List the iPhones this computer can reach: name, model, iOS version, UDID, route (cable / Wi-Fi), whether
    `iphone-mcp setup` was run for it, and which one this server controls right now.

    Use it before iphone_select_device, or when iphone_status shows a different iPhone than expected. Reads
    only; changes nothing."""
    seen: dict[str, str] = {}
    configured = paths.configured_devices()
    for d in await coredevice_devices():
        udid = str(d.get("udid") or "")
        transport = str(d.get("transportType") or "-")
        via = {"wired": "cable", "localNetwork": "Wi-Fi"}.get(transport, transport)
        seen[udid] = f"{d.get('name')} ({d.get('model')}, iOS {d.get('os')}) — UDID {udid}, via {via}"
    for dev in await usbmux_devices_all():
        via = "cable" if dev.connection_type == "USB" else "Wi-Fi sync"
        seen.setdefault(dev.serial, f"UDID {dev.serial}, via {via}")
    for udid, d in configured.items():
        seen.setdefault(udid, f"{d.get('name') or 'iPhone'} — UDID {udid}, not reachable right now")
    if not seen:
        return "No iPhone found. Connect it by cable once, tap 'Trust' and run `iphone-mcp setup`."
    lines = []
    for udid, text in seen.items():
        marks = []
        if udid == conn.udid:
            marks.append("controlled by this server")
        marks.append("set up" if udid in configured else "not set up")
        lines.append(f"{text} [{', '.join(marks)}]")
    return "\n".join(lines)


@mcp.tool(annotations=_ann("Select iPhone", read_only=False, idempotent=True))
async def iphone_select_device(
    udid: Annotated[
        str, Field(description="UDID of the iPhone to control, as shown by iphone_list_devices.", min_length=8)
    ],
) -> str:
    """Switch this server to another iPhone; every following iphone_* call acts on that one.

    Use it when several iPhones are connected and the user names another one. The iPhone must have been set
    up with `iphone-mcp setup`. Not allowed when an admin pinned the server to one iPhone (IPHONE_MCP_UDID) or
    while this server still runs WebDriverAgent on the current iPhone – call iphone_stop_agent first. After
    switching, call iphone_start_agent if the new iPhone has no agent running."""
    udid = udid.strip()
    if udid == conn.udid:
        return f"Already controlling {udid}."
    if os.environ.get("IPHONE_MCP_UDID"):
        return "Error: this server is pinned to one iPhone (IPHONE_MCP_UDID); switching is off."
    if udid not in paths.configured_devices():
        return f"Error: {udid} is not set up. Run `iphone-mcp setup` for it first (see iphone_list_devices)."
    if conn.owns_running_agent():
        return "Error: this server still runs WebDriverAgent on the current iPhone – call iphone_stop_agent first."
    paths.unregister_client(os.getpid(), conn.udid)
    await conn.select(udid)
    paths.register_client(os.getpid(), udid)
    return f"Now controlling {udid}. Call iphone_status, or iphone_start_agent if it has no agent running."


@mcp.tool(annotations=_ann("Keep screen awake", read_only=False, idempotent=True))
async def iphone_keep_awake(
    enabled: Annotated[
        bool,
        Field(
            description="true keeps the screen from auto-locking during this session (default); false lets it lock normally."
        ),
    ],
) -> str:
    """Turn the no-auto-lock behaviour on or off for this session. It is on by default.

    While on, an invisible touch just outside the screen is sent every 10 s, which iOS counts as activity;
    no settings are changed and it ends with the session. Turn it off if the user wants the phone to lock.
    It cannot unlock a phone that is already locked – use iphone_lock for that."""
    conn.set_keep_awake(enabled)
    return "Keep-awake is on: the screen will not auto-lock during this session." if enabled else "Keep-awake is off."


# ---------------------------------------------------------------- looking
@mcp.tool(annotations=_ann("Take screenshot", read_only=True, idempotent=True))
@recovering
async def iphone_screenshot(
    quality: Annotated[
        int, Field(description="JPEG quality from 20 to 95; lower is smaller and cheaper.", ge=20, le=95)
    ] = 70,
) -> list:
    """Capture the current iPhone screen as a JPEG image scaled to iOS points, plus its size.

    Because the image is in points, any pixel position in it can be passed unchanged to iphone_tap or
    iphone_swipe. Use it to see visual content (images, colours, layout, games). To find buttons or read
    text, iphone_ui_tree is cheaper and gives exact positions. Reads only; adds a note if the phone is locked."""
    try:
        w = await _wda()
        png = await w.screenshot_png()
        pw, ph = await w.window_size()
    except WDAError as e:
        return [_err(e)]
    img = PILImage.open(io.BytesIO(png)).convert("RGB")
    landscape = img.width > img.height
    target = (max(pw, ph), min(pw, ph)) if landscape else (min(pw, ph), max(pw, ph))
    img = img.resize(target, PILImage.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=max(20, min(quality, 95)))
    return [Image(data=buf.getvalue(), format="jpeg"), f"{img.width}×{img.height} points" + await _lock_note(w)]


def walk_tree(node: dict, out: list[str], screen: tuple[int, int], depth: int = 0) -> None:
    """Flatten WebDriverAgent's JSON source into one line per visible, meaningful element."""
    t = (node.get("type") or "").replace("XCUIElementType", "")
    rect = node.get("rect") or {}
    x, y, w, h = (rect.get(k, 0) or 0 for k in ("x", "y", "width", "height"))
    visible = str(node.get("isVisible", "1")) not in ("0", "false", "False")
    on_screen = w > 0 and h > 0 and x + w > 0 and y + h > 0 and x < screen[0] and y < screen[1]
    text = node.get("label") or node.get("name") or ""
    value = node.get("value")
    if visible and on_screen and (text or value not in (None, "") or t in INTERACTIVE):
        parts = [f"[{t}]"]
        if text:
            parts.append(f'"{text}"')
        if value not in (None, "", text):
            parts.append(f"value={value!r}")
        if str(node.get("isEnabled", "1")) in ("0", "false"):
            parts.append("(disabled)")
        parts.append(f"@({int(x + w / 2)},{int(y + h / 2)}) {int(w)}×{int(h)}")
        out.append("  " * min(depth, 6) + " ".join(parts))
        depth += 1
    for child in node.get("children") or []:
        walk_tree(child, out, screen, depth)


@mcp.tool(annotations=_ann("Read UI tree", read_only=True, idempotent=True))
@recovering
async def iphone_ui_tree(
    max_lines: Annotated[
        int,
        Field(
            description="Maximum number of elements to return (10–1000); the rest is cut off with a count.",
            ge=10,
            le=1000,
        ),
    ] = 250,
) -> str:
    """List the visible UI elements of the current screen as text, one per line:
    [Type] "label" value=… @(center x,center y) width×height, indented by nesting, all in iOS points.

    Prefer this over iphone_screenshot to find buttons, fields and text and to read values: it is cheaper
    and positions are exact. Pass the center point to iphone_tap, or use iphone_tap_text with the label.
    Reads only; adds a note if the phone is locked."""
    try:
        w = await _wda()
        src = await w.source_json()
        screen = await w.window_size()
    except WDAError as e:
        return _err(e)
    out: list[str] = []
    walk_tree(src, out, screen)
    if len(out) > max_lines:
        out = out[:max_lines] + [f"… {len(out) - max_lines} more elements cut off"]
    return ("\n".join(out) or "No visible elements found.") + await _lock_note(w)


def predicate_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("'", "\\'")


async def _visible_matches(w: WDAClient, text: str, exact: bool) -> list[dict]:
    """Rects of on-screen elements whose label, name or value matches `text`, topmost first."""
    q = predicate_escape(text)
    op = "==[c]" if exact else "CONTAINS[c]"
    # The app's own window carries the app name as label – never treat it as a match.
    predicate = f"type != 'XCUIElementTypeApplication' AND (label {op} '{q}' OR name {op} '{q}' OR value {op} '{q}')"
    for attempt in range(3):
        try:
            ids = await w.find_elements("predicate string", predicate)
            break
        except WDAError as e:
            # While the screen changes, WebDriverAgent can report its own cached elements as stale.
            if "stale element" not in str(e).lower() or attempt == 2:
                raise
            await asyncio.sleep(0.3)
    sw, sh = await w.window_size()
    hits = []
    for eid in ids[:40]:
        try:
            r = await w.element_rect(eid)
        except WDAError:
            continue  # element vanished between search and read (screen changed) – skip it
        cx, cy = r["x"] + r["width"] / 2, r["y"] + r["height"] / 2
        if r["width"] > 0 and r["height"] > 0 and 0 <= cx <= sw and 0 <= cy <= sh:
            hits.append(r)
    hits.sort(key=lambda r: (round(r["y"]), r["width"] * r["height"]))
    return hits


@mcp.tool(annotations=_ann("Wait for text", read_only=True, idempotent=True))
@recovering
async def iphone_wait_for(
    text: Annotated[
        str,
        Field(
            description="Text to wait for, matched case-insensitively against element labels, names and values.",
            min_length=1,
        ),
    ],
    timeout: Annotated[float, Field(description="Maximum seconds to wait (1–60).", ge=1, le=60)] = 10,
    gone: Annotated[
        bool,
        Field(
            description="false waits until the text appears; true waits until it disappears (e.g. a spinner or 'Loading')."
        ),
    ] = False,
    exact: Annotated[
        bool, Field(description="true requires the whole label to equal the text instead of containing it.")
    ] = False,
) -> str:
    """Wait until an element with the given text appears on screen (or disappears with gone=true).

    Use it after an action that triggers loading, navigation or an animation, instead of guessing a delay
    or taking repeated screenshots. Polls about twice a second and returns as soon as the condition holds,
    with the element's position, or reports a timeout. Reads only."""
    try:
        w = await _wda()
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            hits = await _visible_matches(w, text, exact)
            if gone and not hits:
                return f"“{text}” is no longer on screen."
            if hits and not gone:
                r = hits[0]
                return f"“{text}” is visible at ({r['x'] + r['width'] / 2:.0f}, {r['y'] + r['height'] / 2:.0f})."
            if loop.time() >= deadline:
                state = "still visible" if gone else "not visible"
                return f"Timeout after {timeout:.0f}s: “{text}” is {state}." + await _lock_note(w)
            await asyncio.sleep(0.5)
    except WDAError as e:
        return _err(e)


# ---------------------------------------------------------------- gestures
@mcp.tool(annotations=_ann("Tap", read_only=False))
@recovering
async def iphone_tap(
    x: X,
    y: Y,
    gesture: Annotated[
        Literal["tap", "double", "long"],
        Field(
            description="'tap' = single tap (buttons, links, fields); 'double' = double tap (zoom, select a word); 'long' = touch and hold (context menus, moving icons)."
        ),
    ] = "tap",
    hold_seconds: Annotated[
        float, Field(description="How long to hold for gesture='long' (0.3–10 s).", ge=0.3, le=10)
    ] = 1.0,
) -> str:
    """Touch the screen at a coordinate: single tap, double tap or long press.

    Use it when you know the position – from iphone_ui_tree (center point) or iphone_screenshot (pixel =
    point). To hit an element by its visible text, iphone_tap_text is more robust. The touch acts on
    whatever is at that point, like a finger would; it does not wait for the app to finish reacting, so
    look again (or call iphone_wait_for) before the next step."""
    try:
        w = await _wda()
        await _guard("iphone_tap", w)
        if gesture == "double":
            await w.double_tap(x, y)
            done = "Double-tapped"
        elif gesture == "long":
            await w.tap(x, y, hold_ms=int(hold_seconds * 1000))
            done = f"Long-pressed ({hold_seconds:.1f}s)"
        else:
            await w.tap(x, y)
            done = "Tapped"
        return f"{done} at ({x:.0f}, {y:.0f})." + await _lock_note(w)
    except WDAError as e:
        return _err(e)


BOTTOM_EDGE = 34  # home indicator: touches there go to iOS, not the app
SCROLL_ABOVE = 0.9  # an element reaching into the bottom 10 % of the screen is scrolled up before tapping


def tap_point(r: dict, size: tuple[int, int]) -> tuple[float, float] | None:
    """Center of the part of an element that is on screen and above the home indicator, or None.

    A list row cut off at the bottom of the screen has its center under the home indicator, where iOS
    swallows the touch (seen on iOS 27 with the Settings list)."""
    top = max(r["y"], 0)
    bottom = min(r["y"] + r["height"], size[1] - BOTTOM_EDGE)
    if bottom - top < 6:
        return None
    return r["x"] + r["width"] / 2, (top + bottom) / 2


@mcp.tool(annotations=_ann("Tap element by text", read_only=False))
@recovering
async def iphone_tap_text(
    text: Annotated[
        str,
        Field(
            description="Visible text of the element to tap, matched case-insensitively against its label, name and value.",
            min_length=1,
        ),
    ],
    index: Annotated[
        int, Field(description="Which match to tap when several elements match, 0 = topmost on screen.", ge=0)
    ] = 0,
    exact: Annotated[
        bool, Field(description="true requires the whole label to equal the text instead of containing it.")
    ] = False,
    gesture: Annotated[
        Literal["tap", "double", "long"],
        Field(
            description="'tap' = single tap; 'double' = double tap; 'long' = touch and hold, e.g. for the context menu of a message, photo, link or app icon."
        ),
    ] = "tap",
    hold_seconds: Annotated[
        float, Field(description="How long to hold for gesture='long' (0.3–10 s).", ge=0.3, le=10)
    ] = 1.0,
) -> str:
    """Find a visible element by its text and tap, double-tap or long-press its center.

    Prefer this over iphone_tap for buttons, cells and links with a label: it does not depend on layout or
    screen size. If nothing matches, it says so and taps nothing; with several matches it reports how many
    there are so you can pick another with `index`. Like a finger tap, the effect depends on the element."""
    try:
        w = await _wda()
        await _guard("iphone_tap_text", w)
        hits = await _visible_matches(w, text, exact)
        if not hits:
            return f"No visible element matching “{text}”; nothing was tapped." + await _lock_note(w)
        if index >= len(hits):
            return f"Only {len(hits)} matches for “{text}”; nothing was tapped."
        r = hits[index]
        size = await w.window_size()
        scrolled = ""
        if r["y"] + r["height"] > size[1] * SCROLL_ABOVE:
            # Cut off at the bottom (iOS 27 puts the home indicator and often a search bar there): scroll up first.
            sw, sh = size
            dy = min(r["y"] + r["height"] / 2 - sh * 0.5, sh * 0.4)
            await w.swipe(sw / 2, sh * 0.6, sw / 2, sh * 0.6 - dy, 400)
            await asyncio.sleep(0.6)
            hits = await _visible_matches(w, text, exact)
            if index >= len(hits):
                return f"“{text}” moved out of view while scrolling it up; nothing was tapped."
            r, scrolled = hits[index], " after scrolling it into view"
        point = tap_point(r, size)
        if point is None:
            return (
                f"“{text}” is off screen or under the home indicator; nothing was tapped. "
                "Scroll it into view with iphone_scroll first."
            )
        cx, cy = point
        if gesture == "double":
            await w.double_tap(cx, cy)
            done = "Double-tapped"
        elif gesture == "long":
            await w.tap(cx, cy, hold_ms=int(hold_seconds * 1000))
            done = f"Long-pressed ({hold_seconds:.1f}s)"
        else:
            await w.tap(cx, cy)
            done = "Tapped"
        return f"{done} “{text}” at ({cx:.0f}, {cy:.0f}){scrolled} — match {index + 1} of {len(hits)}."
    except WDAError as e:
        return _err(e)


CONTROL_CENTER_ID = "cc-root-folder-view"


def system_swipe(panel: str, size: tuple[int, int]) -> tuple[float, float, float, float, int, int]:
    """Start, end, duration and end hold of the edge swipe that opens an iOS system panel (Face ID iPhones)."""
    sw, sh = size
    return {
        "notification_center": (sw * 0.3, 2, sw * 0.3, sh * 0.6, 400, 0),
        # A longer drag pages on to the next Control Center page (tested on iOS 26).
        "control_center": (sw - 24, 2, sw - 24, sh * 0.35, 400, 0),
    }[panel]


@mcp.tool(annotations=_ann("Swipe", read_only=False))
@recovering
async def iphone_swipe(
    x1: Annotated[float | None, Field(description="Start x in iOS points (not needed with system).", ge=0)] = None,
    y1: Annotated[float | None, Field(description="Start y in iOS points (not needed with system).", ge=0)] = None,
    x2: Annotated[float | None, Field(description="End x in iOS points (not needed with system).", ge=0)] = None,
    y2: Annotated[float | None, Field(description="End y in iOS points (not needed with system).", ge=0)] = None,
    duration_ms: Annotated[
        int,
        Field(
            description="Duration of the movement in milliseconds (50–5000); short is a flick, long is a drag.",
            ge=50,
            le=5000,
        ),
    ] = 300,
    system: Annotated[
        Literal["notification_center", "control_center"] | None,
        Field(
            description="Instead of coordinates, do the edge swipe that opens an iOS panel: 'notification_center' (notifications, from the top left) or 'control_center' (toggles, from the top right). Close a panel with iphone_press_button('home')."
        ),
    ] = None,
) -> str:
    """Drag one finger from a start point to an end point, or open an iOS system panel.

    Use coordinates for precise drags: sliders, reordering, swiping a cell to reveal actions, a sheet. Use
    `system` to read or act on notifications or toggles in Control Center. To switch apps use
    iphone_launch_app (iOS ignores synthesized swipes from the bottom edge, so there is no app switcher). For plain
    scrolling of a list or page, iphone_scroll is simpler. Coordinate swipes starting at the very bottom or
    top edge trigger iOS system gestures too."""
    try:
        w = await _wda()
        await _guard("iphone_swipe", w)
        if system:
            if POLICY is not None:
                POLICY.check_system_panel()
            sx1, sy1, sx2, sy2, ms, hold = system_swipe(system, await w.window_size())
            # iOS sometimes ignores the edge swipe (often right after a panel was closed), so Control
            # Center, which has a language-independent identifier, is checked and the swipe repeated.
            for attempt in range(3):
                await w.swipe(sx1, sy1, sx2, sy2, ms, hold)
                if system != "control_center":
                    break
                await asyncio.sleep(0.8)
                if await w.find_elements("accessibility id", CONTROL_CENTER_ID):
                    break
                if attempt == 2:
                    return "Error: Control Center did not open after 3 swipes – check with iphone_screenshot."
            # iOS reports the notification center as locked (it is the lock screen's cover sheet).
            note = "" if system == "notification_center" else await _lock_note(w)
            return f"Opened {system.replace('_', ' ')} – check it with iphone_ui_tree." + note
        if x1 is None or y1 is None or x2 is None or y2 is None:
            return "Error: give x1, y1, x2 and y2, or system."
        await w.swipe(x1, y1, x2, y2, duration_ms)
        return f"Swiped ({x1:.0f},{y1:.0f}) → ({x2:.0f},{y2:.0f}) in {duration_ms} ms."
    except WDAError as e:
        return _err(e)


def scroll_vector(direction: str, amount: float, size: tuple[int, int]) -> tuple[float, float, float, float]:
    """Start and end point of a swipe that scrolls content in `direction` ('down' = reveal content below)."""
    sw, sh = size
    a = max(0.1, min(amount, 0.9))
    dx, dy = {"down": (0, -1), "up": (0, 1), "left": (1, 0), "right": (-1, 0)}[direction]
    cx, cy = sw / 2, sh / 2
    return cx - dx * sw * a / 2, cy - dy * sh * a / 2, cx + dx * sw * a / 2, cy + dy * sh * a / 2


@mcp.tool(annotations=_ann("Scroll", read_only=False))
@recovering
async def iphone_scroll(
    direction: Annotated[
        Literal["up", "down", "left", "right"],
        Field(
            description="Where to move the view: 'down' reveals content further down (finger moves up), 'right' reveals content to the right."
        ),
    ],
    amount: Annotated[
        float, Field(description="Distance as a share of the screen size, 0.1–0.9.", ge=0.1, le=0.9)
    ] = 0.5,
) -> str:
    """Scroll the content in the middle of the screen in a direction.

    Use it to reach items outside the visible area of lists, pages and carousels, then call iphone_ui_tree
    again. It starts in the screen center, so it never triggers system edge gestures; for exact drags use
    iphone_swipe."""
    try:
        w = await _wda()
        await _guard("iphone_scroll", w)
        await w.swipe(*scroll_vector(direction, amount, await w.window_size()), 400)
        return f"Scrolled {direction}." + await _lock_note(w)
    except WDAError as e:
        return _err(e)


@mcp.tool(annotations=_ann("Pinch or rotate", read_only=False))
@recovering
async def iphone_pinch(
    scale: Annotated[
        float,
        Field(
            description="Zoom factor: above 1 zooms in (fingers apart, e.g. 2.0), below 1 zooms out (fingers together, e.g. 0.5), 1 keeps the distance (rotate only). Range 0.2–5.",
            ge=0.2,
            le=5,
        ),
    ] = 1.0,
    x: Annotated[float | None, Field(description="Center x in iOS points; default is the screen center.", ge=0)] = None,
    y: Annotated[float | None, Field(description="Center y in iOS points; default is the screen center.", ge=0)] = None,
    rotation: Annotated[
        float,
        Field(
            description="Turn the two fingers by this many degrees during the gesture, positive = clockwise (-180–180), e.g. to rotate a map or photo.",
            ge=-180,
            le=180,
        ),
    ] = 0,
) -> str:
    """Two-finger gesture: pinch to zoom in or out and/or rotate, e.g. in Maps, Photos or a web page.

    Use it only where content is zoomable or rotatable; elsewhere it usually has no effect. Single-finger
    gestures are covered by iphone_tap, iphone_swipe and iphone_scroll."""
    try:
        w = await _wda()
        await _guard("iphone_pinch", w)
        sw, sh = await w.window_size()
        cx, cy = (x if x is not None else sw / 2), (y if y is not None else sh / 2)
        await w.pinch(cx, cy, scale, rotation=rotation)
        turned = f", rotated {rotation:g}°" if rotation else ""
        return f"Pinched ×{scale:g}{turned} around ({cx:.0f}, {cy:.0f})." + await _lock_note(w)
    except WDAError as e:
        return _err(e)


@mcp.tool(annotations=_ann("Drag and drop", read_only=False))
@recovering
async def iphone_drag(
    x1: Annotated[float, Field(description="Start x in iOS points (where the finger touches and holds).", ge=0)],
    y1: Annotated[float, Field(description="Start y in iOS points.", ge=0)],
    x2: Annotated[float, Field(description="End x in iOS points (where the item is dropped).", ge=0)],
    y2: Annotated[float, Field(description="End y in iOS points.", ge=0)],
    hold_seconds: Annotated[
        float,
        Field(
            description="How long to hold before moving (0.1–5 s); iOS needs about 0.5 s to pick an item up.",
            ge=0.1,
            le=5,
        ),
    ] = 0.6,
    duration_ms: Annotated[
        int, Field(description="Duration of the movement in milliseconds (100–10000).", ge=100, le=10000)
    ] = 800,
) -> str:
    """Touch and hold an item, move it and drop it: rearrange home-screen icons, reorder list rows, drag text,
    files or photos, move a slider precisely.

    Unlike iphone_swipe, the finger first rests on the start point, so iOS picks the item up instead of
    scrolling. Look again afterwards: whether the item moved depends on the app."""
    try:
        w = await _wda()
        await _guard("iphone_drag", w)
        await w.drag(x1, y1, x2, y2, hold_ms=int(hold_seconds * 1000), duration_ms=duration_ms)
        return (
            f"Dragged ({x1:.0f},{y1:.0f}) → ({x2:.0f},{y2:.0f}) after holding {hold_seconds:.1f}s."
            + await _lock_note(w)
        )
    except WDAError as e:
        return _err(e)


# ---------------------------------------------------------------- input & buttons
@mcp.tool(annotations=_ann("Type text", read_only=False))
@recovering
async def iphone_type(
    text: Annotated[str, Field(description="Text to type, exactly as it should appear. Use \\n for a line break.")],
    submit: Annotated[
        bool, Field(description="true presses Return after typing (send a search, confirm a form).")
    ] = False,
    replace: Annotated[
        bool,
        Field(
            description="true clears the focused field first, so the text replaces its content; with text '' it only clears the field."
        ),
    ] = False,
) -> str:
    """Type text into the text field that currently has keyboard focus, or replace or clear its content.

    Tap the field first (iphone_tap_text or iphone_tap) so the keyboard is open; without a focused field
    the call fails. By default text is appended at the cursor; replace=true empties the field first. Never
    use it for passwords or passcodes – ask the user to enter those."""
    try:
        w = await _wda()
        await _guard("iphone_type", w)
        done = []
        if replace:
            eid = await w.active_element()
            if not eid:
                return "Error: no text field has keyboard focus – tap the field first."
            await w.clear(eid)
            done.append("cleared the field")
        if text or submit or not replace:
            await w.type_text(text + ("\n" if submit else ""))
            done.append(f"typed {len(text)} characters")
            if submit:
                done.append("pressed Return")
        msg = " and ".join(done)
        return msg[0].upper() + msg[1:] + "."
    except WDAError as e:
        return _err(e)


@mcp.tool(annotations=_ann("Press hardware button", read_only=False))
@recovering
async def iphone_press_button(
    button: Annotated[
        Literal["home", "volumeUp", "volumeDown"],
        Field(
            description="'home' returns to the home screen (leaves the current app running in the background); 'volumeUp' / 'volumeDown' change the volume by one step."
        ),
    ],
) -> str:
    """Press a hardware button of the iPhone.

    iPhones have no back button: to go back inside an app, tap its back button (often top left, see
    iphone_ui_tree). To leave an app or close an open system panel use 'home'; to quit an app completely use
    iphone_close_app; to lock the screen use iphone_lock. Notifications and Control Center open with
    iphone_swipe(system=…)."""
    try:
        w = await _wda()
        if button == "home":
            await w.home()
        else:
            await w.press_button(button)
        return f"Pressed {button}." + await _lock_note(w)
    except WDAError as e:
        return _err(e)


@mcp.tool(annotations=_ann("Lock or unlock", read_only=False, idempotent=True))
@recovering
async def iphone_lock(
    action: Annotated[
        Literal["lock", "unlock"],
        Field(description="'lock' turns the screen off and locks; 'unlock' wakes the screen and swipes to unlock."),
    ],
) -> str:
    """Lock the iPhone, or wake and unlock it.

    'unlock' completes on phones without a passcode, or when the owner turned on auto-unlock in a terminal
    (then iphone-mcp enters the stored passcode itself, once). Otherwise it wakes the screen and reports that
    the user must unlock – never try to enter a passcode yourself. Use iphone_status to see the current lock
    state and iphone_keep_awake to prevent auto-lock."""
    try:
        w = await _wda()
        if action == "lock":
            await w.lock()
            return "Locked."
        try:
            await w.unlock()
        except WDAError:
            pass  # with a passcode, WebDriverAgent wakes the screen and then times out waiting for the unlock
        if not await w.is_locked():
            return "Unlocked."
        code = _auto_unlock_code()
        if code is None:
            return "Screen is on, but a passcode / Face ID is required — ask the user to unlock the iPhone."
        return await _enter_passcode(w, code)
    except WDAError as e:
        return _err(e)


def _auto_unlock_code() -> str | None:
    """The stored passcode, if the owner turned auto-unlock on and neither the policy nor remote mode forbids it."""
    if POLICY is not None and not POLICY.auto_unlock:
        return None
    if REMOTE and not autounlock.remote_allowed():
        return None
    return autounlock.passcode(conn.udid)


async def _enter_passcode(w: WDAClient, code: str) -> str:
    """Type the passcode on the lock screen, once. Error texts never contain the code."""
    failed = "Auto-unlock could not enter the passcode"
    try:
        await asyncio.sleep(0.8)  # the passcode screen slides in after the unlock swipe
        if code.isdigit():
            for digit in code:
                keys = await w.find_elements("accessibility id", digit)
                if not keys:
                    return f"{failed}: no passcode keypad on screen. Ask the user to unlock the iPhone."
                r = await w.element_rect(keys[0])
                await w.tap(r["x"] + r["width"] / 2, r["y"] + r["height"] / 2)
        else:
            await w.type_text(code + "\n")
        await asyncio.sleep(1.5)
        locked = await w.is_locked()
    except WDAError:
        return f"{failed}. Ask the user to unlock the iPhone."
    if locked:
        autounlock.clear(conn.udid)  # never a second try: iOS may erase the phone after repeated wrong codes
        return (
            "Auto-unlock entered the stored passcode once, but the iPhone is still locked, so auto-unlock was "
            "switched off. Ask the user to unlock it (and to run `iphone-mcp auto-unlock on` again if the code changed)."
        )
    return "Unlocked with the stored passcode (auto-unlock)."


@mcp.tool(annotations=_ann("Handle alert", read_only=False))
@recovering
async def iphone_alert(
    action: Annotated[
        Literal["read", "accept", "dismiss"],
        Field(
            description="'read' returns the alert's text and buttons without touching it; 'accept' taps the confirming button (e.g. 'Allow', 'OK'); 'dismiss' taps the cancelling one (e.g. 'Don't Allow', 'Cancel')."
        ),
    ] = "read",
    button: Annotated[
        str | None,
        Field(description="Exact label of the button to tap instead of the default one, as listed by action='read'."),
    ] = None,
) -> str:
    """Read or answer the alert or permission dialog on screen (location, notifications, camera, tracking,
    'Open in app?', error messages).

    Read first, then accept or dismiss – or tap one named button. Permission dialogs change privacy settings:
    ask the user before allowing access to location, contacts, photos, camera or microphone. If no alert is
    shown it says so and taps nothing."""
    try:
        w = await _wda()
        text = await w.alert_text()
        if text is None:
            return "No alert on screen; nothing was tapped." + await _lock_note(w)
        buttons = await w.alert_buttons()
        if action == "read":
            return f"Alert: {text.strip()}\nButtons: {', '.join(buttons) or '(none reported)'}"
        if button is not None and buttons and button not in buttons:
            return f"Error: no button “{button}” in the alert. Buttons: {', '.join(buttons)}"
        if action == "accept":
            await w.alert_accept(button)
        else:
            await w.alert_dismiss(button)
        return f"{'Accepted' if action == 'accept' else 'Dismissed'} the alert" + (
            f" with “{button}”." if button else "."
        )
    except WDAError as e:
        return _err(e)


@mcp.tool(annotations=_ann("Set clipboard", read_only=False, idempotent=True))
@recovering
async def iphone_set_clipboard(
    text: Annotated[
        str, Field(description="Text to put on the iPhone's clipboard (up to 100,000 characters).", max_length=100_000)
    ],
) -> str:
    """Put text on the iPhone's clipboard, so it can be pasted (long-press a field → Paste).

    Faster than iphone_type for long text and keeps formatting such as line breaks. It replaces what the user
    had copied. iOS only lets the automation agent write the clipboard while it is in front, so the screen
    switches to it for about a second and then back to the app that was open. Reading the clipboard is
    deliberately not offered: it often holds passwords or private text."""
    try:
        w = await _wda()
        runner = paths.wda_config(conn.udid).get("runner_bundle_id")
        if not runner:  # e.g. IPHONE_MCP_WDA_URL without setup: try in the background, unverified
            await w.set_pasteboard(text)
            return f"Clipboard set ({len(text)} characters), not verified: the agent app is unknown."
        previous = str((await w.active_app()).get("bundleId") or "")
        await w.launch_app(runner)
        try:
            await w.set_pasteboard(text)
            stored = await w.get_pasteboard()  # only compared, never returned
        finally:
            if previous and previous not in HOME_APPS:
                await w.launch_app(previous)
            else:
                await w.home()
            for _ in range(10):  # the switch back takes a moment; the next step must not act on the agent app
                if (await w.active_app()).get("bundleId") != runner:
                    break
                await asyncio.sleep(0.2)
        if stored != text:
            return "Error: iOS did not accept the new clipboard content."
        return f"Clipboard set ({len(text)} characters) and checked."
    except WDAError as e:
        return _err(e)


HOME_APPS = {"com.apple.springboard", "com.apple.Spotlight"}  # not launchable: return to the home screen


# ---------------------------------------------------------------- apps
async def installed_apps() -> dict[str, str]:
    """Display name → bundle ID, via usbmux/lockdown (cable or Wi-Fi sync)."""
    from pymobiledevice3.lockdown import create_using_usbmux
    from pymobiledevice3.services.installation_proxy import InstallationProxyService

    devices = await conn.usbmux_devices()
    if not devices:
        return {}
    lockdown = await create_using_usbmux(devices[0].serial, connection_type=devices[0].connection_type)
    apps = await InstallationProxyService(lockdown).get_apps(application_type="Any")
    result = {}
    for bid, info in apps.items():
        name = (info.get("CFBundleDisplayName") or info.get("CFBundleName") or "").strip("‎‏ ")
        if name and "hidden" not in (info.get("SBAppTags") or []) and info.get("ApplicationType") in ("User", "System"):
            result[name] = bid
    return result


@mcp.tool(annotations=_ann("List apps", read_only=True, idempotent=True))
async def iphone_list_apps(
    filter: Annotated[
        str | None, Field(description="Only list apps whose name or bundle ID contains this text (case-insensitive).")
    ] = None,
) -> str:
    """List the apps installed on the iPhone as 'Name — bundle ID' lines, sorted by name.

    Use it to find the exact bundle ID or name for iphone_launch_app / iphone_close_app when a name is
    ambiguous or not found. Needs the cable or Wi-Fi sync; otherwise it lists the built-in Apple apps it
    knows. Reads only."""
    try:
        apps = await installed_apps()
    except Exception as e:  # noqa: BLE001
        return _err(e)
    if not apps:
        return "App list unavailable (needs the cable or Wi-Fi sync). Known Apple apps: " + ", ".join(
            sorted(KNOWN_APPS)
        )
    items = sorted(apps.items(), key=lambda kv: kv[0].lower())
    if filter:
        f = filter.lower()
        items = [kv for kv in items if f in kv[0].lower() or f in kv[1].lower()]
    return "\n".join(f"{n} — {b}" for n, b in items) or "No matching app."


async def resolve_app(app: str) -> str:
    if "." in app and " " not in app:
        return app
    key = app_key(app)
    if key in KNOWN_APPS:
        return KNOWN_APPS[key]
    try:
        apps = await installed_apps()
    except Exception:  # noqa: BLE001
        apps = {}
    for name, bid in apps.items():
        if app_key(name) == key:
            return bid
    # After the installed apps: "Tempo" is Weather in Portuguese, but may also be an app of that name
    if key in apple_apps():
        return apple_apps()[key]
    for name, bid in apps.items():
        if key in app_key(name):
            return bid
    raise WDAError(f"App “{app}” not found. iphone_list_apps shows all bundle IDs.")


@mcp.tool(annotations=_ann("Launch app", read_only=False, idempotent=True))
@recovering
async def iphone_launch_app(app: APP) -> str:
    """Open an app, or bring it to the front if it is already running (its state is kept).

    Faster and more reliable than finding and tapping its icon on the home screen. To start an app fresh,
    call iphone_close_app first. To open a specific page or link inside an app, use iphone_open_url. Device
    settings (Wi-Fi, brightness, appearance, …) are changed in the Settings app ('settings'), or quickly
    via iphone_swipe(system='control_center'); ask the user before changing account or security settings."""
    try:
        bid = await resolve_app(app)
        if POLICY:
            POLICY.check_app(bid)
        w = await _wda()
        await w.launch_app(bid)
        return f"Launched {bid}." + await _lock_note(w)
    except WDAError as e:
        return _err(e)


@mcp.tool(annotations=_ann("Close app", read_only=False, destructive=True, idempotent=True))
@recovering
async def iphone_close_app(app: APP) -> str:
    """Force-quit an app, like swiping it away in the app switcher.

    Use it to reset an app to a fresh start or to stop something running. Unsaved input in that app (for
    example a half-written message) can be lost, so prefer iphone_press_button('home') to just leave it."""
    try:
        bid = await resolve_app(app)
        if POLICY:
            POLICY.check_app(bid)
        await (await _wda()).terminate_app(bid)
        return f"Terminated {bid}."
    except WDAError as e:
        return _err(e)


@mcp.tool(annotations=_ann("Open URL or deep link", read_only=False))
@recovering
async def iphone_open_url(
    url: Annotated[
        str,
        Field(
            description="Web URL (https://…) or deep link with an app scheme (e.g. maps://?q=Berlin, mailto:…, or an app's own scheme).",
            min_length=3,
        ),
    ],
) -> str:
    """Open a web page in Safari or a deep link in the app that handles it.

    Use it to jump straight to a page or screen instead of navigating by taps. Links with tel:, sms:,
    mailto: or payment schemes start real actions or drafts on the phone – ask the user first. iOS may show
    a confirmation dialog; check with iphone_ui_tree afterwards."""
    try:
        if POLICY:
            POLICY.check_url(url)
        w = await _wda()
        await w.open_url(url)
        return f"Opened {url}." + await _lock_note(w)
    except WDAError as e:
        return _err(e)


# ---------------------------------------------------------------- several steps in one call
BATCH_TOOLS = (
    "iphone_tap",
    "iphone_tap_text",
    "iphone_swipe",
    "iphone_scroll",
    "iphone_pinch",
    "iphone_drag",
    "iphone_type",
    "iphone_press_button",
    "iphone_launch_app",
    "iphone_close_app",
    "iphone_open_url",
    "iphone_wait_for",
    "iphone_alert",
    "iphone_set_clipboard",
    "iphone_ui_tree",
)
MAX_BATCH_STEPS = 50
BATCH_BUDGET = 300  # seconds for all steps together
FAILED = ("Error", "Timeout after", "No visible element", "Only ", "No alert on screen")


class Step(BaseModel):
    tool: Literal[BATCH_TOOLS] = Field(description="Name of the iphone_* tool to run in this step.")  # type: ignore[valid-type]
    args: dict[str, Any] = Field(
        default_factory=dict, description="Arguments exactly as for that tool, e.g. {'text': 'Wi-Fi'}."
    )
    wait_ms: int = Field(
        default=0, ge=0, le=10_000, description="Pause after this step in milliseconds, e.g. for an animation."
    )
    optional: bool = Field(
        default=False, description="true lets the batch go on if this step fails (e.g. a dialog that may not appear)."
    )


def _text_of(result: Any) -> str:
    return "\n".join(c.text for c in getattr(result, "content", []) if getattr(c, "type", "") == "text").strip()


@mcp.tool(annotations=_ann("Run several steps", read_only=False))
async def iphone_batch(
    steps: Annotated[
        list[Step],
        Field(
            description=f"1–{MAX_BATCH_STEPS} steps run in order, each one tool call.",
            min_length=1,
            max_length=MAX_BATCH_STEPS,
        ),
    ],
    finish: Annotated[
        Literal["none", "ui_tree", "screenshot"],
        Field(description="What to return after the last step: nothing more, the UI tree, or a screenshot."),
    ] = "none",
    stop_on_error: Annotated[
        bool, Field(description="true stops at the first failed step that is not marked optional.")
    ] = True,
) -> list:
    """Run a known sequence of actions in one call, e.g. open an app, tap through a menu, type and submit, then
    look once at the end.

    Each step is a normal iphone_* tool call with the same arguments and the same admin policy checks, so
    nothing is possible here that is not possible step by step. Use iphone_wait_for steps to wait for a screen
    instead of fixed pauses. The batch stops at the first failed step (unless it is optional or stop_on_error
    is false), when the iPhone gets locked, or after 300 s, and reports every step's result. Use it only for
    steps you are sure of; when the next action depends on what appears, look first."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + BATCH_BUDGET
    lines: list[str] = []
    stopped = ""
    for i, step in enumerate(steps, 1):
        if loop.time() > deadline:
            stopped = f"Stopped before step {i}: the batch took longer than {BATCH_BUDGET} s."
            break
        try:
            result = await asyncio.wait_for(mcp.call_tool(step.tool, step.args), max(1.0, deadline - loop.time()))
            text = _text_of(result)
        except TimeoutError:
            text = f"Error: step took longer than the {BATCH_BUDGET} s batch budget."
        except Exception as e:  # noqa: BLE001 - invalid arguments or a tool switched off by the admin policy
            text = f"Error: {e}"
        failed = text.startswith(FAILED)
        mark = "✗" if failed else "✓"
        lines.append(f"{i}. {mark} {step.tool}: {text}")
        if LOCKED_NOTE.strip() in text and i < len(steps):
            stopped = f"Stopped after step {i}: the iPhone is locked."
            break
        if failed and stop_on_error and not step.optional:
            stopped = f"Stopped after step {i} of {len(steps)} because it failed."
            break
        if step.wait_ms:
            await asyncio.sleep(step.wait_ms / 1000)
    done = sum(1 for line in lines if " ✓ " in line)
    summary = stopped or f"All {len(steps)} steps ran ({done} succeeded)."
    out: list = ["\n".join([*lines, summary])]
    try:
        if finish == "ui_tree":
            out.append(_text_of(await mcp.call_tool("iphone_ui_tree", {})))
        elif finish == "screenshot":
            if "iphone_screenshot" not in {t.name for t in await mcp.list_tools()}:
                raise WDAError("iphone_screenshot is switched off by the admin policy")
            if mirror_state.paused(conn.udid):
                raise WDAError(PAUSED_NOTE)
            out.extend(await iphone_screenshot())
    except Exception as e:  # noqa: BLE001 - e.g. the policy removed the tool
        out.append(f"Could not get the {finish.replace('_', ' ')}: {e}")
    return out


def apply_policy() -> str | None:
    """Load the optional admin policy and remove the tools it switches off. Returns a summary, or None
    without a policy. Raises policy.PolicyError for an invalid file: the server must not start then."""
    global POLICY
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    POLICY = _policy.load(known_tools=names)
    if POLICY is None:
        return None
    for name in sorted(POLICY.hidden_tools(names)):
        mcp.remove_tool(name)
    return POLICY.summary()


def _cleanup_on_exit() -> None:
    """Stop WebDriverAgent when the last iphone-mcp server for this iPhone ends, so port 8100 on the iPhone is not left open.

    Not if other agent windows still use it, if it was started by hand (`iphone-mcp start`), or with
    IPHONE_MCP_STOP_ON_EXIT=0. A runner launched without Xcode ends together with this process anyway."""
    others = paths.unregister_client(os.getpid(), conn.udid)
    stop = os.environ.get("IPHONE_MCP_STOP_ON_EXIT", "1").lower() not in ("0", "false", "no", "off")
    state = paths.device_state(conn.udid)
    if stop and not others and state.get("wda_pid") and state.get("wda_owner", "server") == "server":
        try:
            asyncio.run(Connection().stop_wda())
        except Exception:  # noqa: BLE001 - best effort while shutting down
            pass


def serve() -> None:
    try:
        if summary := apply_policy():
            print(summary, file=sys.stderr)
    except _policy.PolicyError as e:
        print(f"iphone-mcp: not starting – {e}", file=sys.stderr)
        sys.exit(2)
    paths.register_client(os.getpid(), conn.udid)
    # Clients usually end a stdio server by closing stdin or with SIGTERM; both must run the cleanup.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        mcp.run()
    finally:
        _cleanup_on_exit()
