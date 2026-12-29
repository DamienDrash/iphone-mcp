# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""`iphone-mcp mirror`: the live iPhone screen as a floating iPhone, with control and a pause button.

The picture, sound and input come from pymobiledevice3's ScreenStreamServer, which uses the CoreDevice display
and input services of iOS 27, the ones behind Xcode's Device Hub. Nothing on the Mac or iPhone is patched, and
it works on Linux and Windows too. That server listens on a random local port behind a random password that
never leaves this process. The browser talks to MirrorFront instead, which

- listens on 127.0.0.1 only and answers only requests addressed to itself (against DNS rebinding),
- lets in only a browser that opened the link with the key, which then holds a SameSite=Strict cookie,
- refuses requests that another web page started,
- passes on a fixed list of paths (fewer with --view-only) and adds the bar that shows the agent.

Cookies do not distinguish ports: another web server on this computer that the same browser visits as
127.0.0.1 receives the cookie as well.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hmac
import json
import re
import secrets
import signal
import socket
import sys
import time
import urllib.parse
import webbrowser
from collections.abc import AsyncIterator
from importlib import resources
from pathlib import Path
from typing import Any, NamedTuple

from pymobiledevice3.services.power_assertion import PowerAssertionService

from . import mirror_state, mirror_window
from .i18n import t
from .mirror_frames import frames

DEFAULT_PORT = 8770
MIN_IOS = 27
HEADER_LIMIT = 16 * 1024
INPUT_LIMIT = 64 * 1024
BODY_LIMIT = 32 * 1024 * 1024  # an image for the iPhone's clipboard
SAVE_LIMIT = 900 * 1024 * 1024  # a recording of about ten minutes
IDLE_TIMEOUT = 60
KEEP_AWAKE_INTERVAL = 20  # seconds

# What the mirror needs from ScreenStreamServer. Anything else (/debug, /conditions, new paths) is refused.
VIEW_ROUTES = frozenset(
    {
        ("GET", "/viewer.js"),
        ("GET", "/logo.png"),
        ("GET", "/favicon.ico"),
        ("GET", "/codec"),
        ("GET", "/stream.bin"),
        ("GET", "/audio.bin"),
        ("GET", "/temperature"),
        ("GET", "/style"),
        ("GET", "/accessibility"),
        ("POST", "/restart"),
        ("POST", "/pli"),
    }
)
INPUT_ROUTES = frozenset({("POST", "/touch"), ("POST", "/key"), ("POST", "/button")})
CONTROL_ROUTES = INPUT_ROUTES | {
    ("POST", "/rotate"),
    ("POST", "/style"),
    ("POST", "/accessibility/set"),
    ("POST", "/accessibility/reset"),
    ("GET", "/clipboard"),
    ("GET", "/clipboard/image"),
    ("GET", "/clipboard/events"),
    ("POST", "/clipboard"),
    ("POST", "/clipboard/image"),
}
OWN_FILES = {"/iphone-mcp.css": ("mirror.css", "text/css"), "/iphone-mcp.js": ("mirror.js", "text/javascript")}
PAGE_TEXTS = tuple(
    "agent pause resume paused paused_short idle view_only lost home rotate screenshot record sound clipboard "
    "clipboard_send clipboard_get more size on_top appearance restart close no_codec saved awake".split()
)

SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; script-src 'self' blob:; worker-src 'self' blob:; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; media-src 'self' blob:; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    "Cache-Control": "no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}
_EXTRA = "".join(f"{k}: {v}\r\n" for k, v in SECURITY_HEADERS.items()).encode()


class MirrorError(Exception):
    """The mirror cannot start; the message is for the person at the terminal."""


class BadRequest(Exception):
    def __init__(self, status: str) -> None:
        super().__init__(status)
        self.status = status


class Request(NamedTuple):
    method: str
    path: str
    query: str
    headers: dict[str, str]
    body: bytes


async def read_request(reader: asyncio.StreamReader) -> Request | None:
    """The next request on a browser connection, or None when the browser closed it."""
    try:
        head = await reader.readuntil(b"\r\n\r\n")
    except asyncio.IncompleteReadError:
        return None
    except asyncio.LimitOverrunError:
        raise BadRequest("431 Request Header Fields Too Large") from None
    first, *lines = head.decode("latin-1").split("\r\n")
    parts = first.split(" ")
    if len(parts) != 3 or not parts[1].startswith("/") or any(not "!" <= c <= "~" for c in parts[1]):
        raise BadRequest("400 Bad Request")
    headers: dict[str, str] = {}
    for line in filter(None, lines):
        name, sep, value = line.partition(":")
        name = name.lower()
        if not sep or name != name.strip() or name in headers and name in ("host", "content-length", "origin"):
            raise BadRequest("400 Bad Request")
        headers[name] = value.strip()
    path, _, query = parts[1].partition("?")
    length = headers.get("content-length", "0")
    if "transfer-encoding" in headers or not (length.isascii() and length.isdigit() and len(length) < 10):
        raise BadRequest("400 Bad Request")
    limit = {"/clipboard/image": BODY_LIMIT, "/save": SAVE_LIMIT}.get(path, INPUT_LIMIT)
    if int(length) > limit:
        raise BadRequest("413 Content Too Large")
    # The body is read only after the request has been let in, see MirrorFront._serve
    return Request(parts[0], path, query, headers, b"")


async def until_closed(reader: asyncio.StreamReader) -> None:
    with contextlib.suppress(OSError):
        while await reader.read(4096):
            pass


def response(status: str, body: bytes = b"", content_type: str = "text/plain", extra: str = "", keep: bool = False):
    return (
        f"HTTP/1.1 {status}\r\nContent-Type: {content_type}; charset=utf-8\r\nContent-Length: {len(body)}\r\n"
        f"Connection: {'keep-alive' if keep else 'close'}\r\n{extra}"
    ).encode() + (_EXTRA + b"\r\n" + body)


def web_file(name: str) -> bytes:
    return resources.files(__package__).joinpath("mirror_web", name).read_bytes()


def page(viewer: bytes) -> bytes:
    """pymobiledevice3's viewer page with our title, looks and controls."""
    html = viewer.decode("utf-8")
    html = html.replace("<title>pymobiledevice3 screen</title>", "<title>iPhone · iphone-mcp</title>", 1)
    html = html.replace('<link rel="stylesheet" href="/viewer.css">', "", 1)
    ours = '<link rel="stylesheet" href="/iphone-mcp.css"><script src="/iphone-mcp.js"></script>'
    before, end, after = html.rpartition("</body>")
    return (before + ours + end + after if end else html + ours).encode()


class MirrorFront:
    """The web server the browser sees (see the module docstring)."""

    def __init__(
        self,
        udid: str | None,
        upstream_port: int,
        password: str,
        *,
        view_only: bool = False,
        product: str | None = None,
    ) -> None:
        self.udid = udid
        self.product = product
        self.view_only = view_only
        self.awake = True  # a locked iPhone sends no picture
        self._awake_changed = asyncio.Event()
        self.window: asyncio.StreamWriter | None = None  # takes commands for the floating window
        self.key = secrets.token_urlsafe(32)
        self.port = 0
        self._cookie = secrets.token_urlsafe(32)
        self._upstream_port = upstream_port
        self._auth = "Basic " + base64.b64encode(f"iphone-mcp:{password}".encode()).decode()
        self._routes = VIEW_ROUTES if view_only else VIEW_ROUTES | CONTROL_ROUTES
        self._server: asyncio.Server | None = None
        self._tasks: set[asyncio.Task] = set()
        # Touches and keys share one connection, so they reach the iPhone in the order they were made
        self._input_lock = asyncio.Lock()
        self._input: tuple[asyncio.StreamReader, asyncio.StreamWriter] | None = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/?k={self.key}"

    async def start(self, port: int = DEFAULT_PORT) -> None:
        self._server = await asyncio.start_server(self._client, "127.0.0.1", port, limit=HEADER_LIMIT)
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._drop_input()

    # ---------- browser side ----------
    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        assert task is not None
        self._tasks.add(task)
        try:
            while await self._serve(reader, writer):
                pass
        except (OSError, TimeoutError, asyncio.IncompleteReadError, asyncio.CancelledError):
            pass  # the browser went away, was idle, or the mirror is closing
        finally:
            self._tasks.discard(task)
            writer.close()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> bool:
        """Answer one request; returns whether the connection stays open for another one."""
        try:
            request = await asyncio.wait_for(read_request(reader), IDLE_TIMEOUT)
            if request is None:
                return False
            if (refused := self._refuse(request)) is not None:
                writer.write(refused)
                await writer.drain()
                return False
            length = int(request.headers.get("content-length", "0"))
            if (request.method, request.path) == ("POST", "/save") and self.window is not None:
                saved = await self._save(request.query, length, reader)
                writer.write(response("200 OK" if saved else "400 Bad Request"))
                await writer.drain()
                return False
            body = await asyncio.wait_for(reader.readexactly(length), IDLE_TIMEOUT)
        except BadRequest as e:
            writer.write(response(e.status))
            await writer.drain()
            return False
        request = request._replace(body=body)
        try:
            if (answer := await self._answer(request)) is not None:
                writer.write(answer)
                await writer.drain()
                return b"\r\nConnection: keep-alive\r\n" in answer.partition(b"\r\n\r\n")[0]
            await self._pass_through(request, reader, writer)
        except (ConnectionRefusedError, asyncio.LimitOverrunError):
            writer.write(response("502 Bad Gateway"))
            await writer.drain()
        return False

    def _refuse(self, request: Request) -> bytes | None:
        """The answer for a request that must not get in, or None."""
        headers = request.headers
        host = headers.get("host", "").lower()
        if host not in (f"127.0.0.1:{self.port}", f"localhost:{self.port}"):
            return response("421 Misdirected Request")
        if request.method == "GET" and request.path == "/" and request.query:
            given = urllib.parse.parse_qs(request.query).get("k", [""])[0]
            if hmac.compare_digest(given.encode(), self.key.encode()):
                # Continue from a page of our own: a Strict cookie is not sent on a redirect that another site
                # or app started. This also takes the key out of the address bar.
                cookie = f"Set-Cookie: iphone_mcp_{self.port}={self._cookie}; Path=/; HttpOnly; SameSite=Strict\r\n"
                return response(
                    "200 OK", b'<!doctype html><meta http-equiv="refresh" content="0;url=/">', "text/html", cookie
                )
        if headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
            return response("403 Forbidden")
        if request.method != "GET" and headers.get("origin", "").lower() != f"http://{host}":
            return response("403 Forbidden")
        cookies = dict(c.strip().partition("=")[::2] for c in headers.get("cookie", "").split(";"))
        given = cookies.get(f"iphone_mcp_{self.port}", "")
        if not hmac.compare_digest(given.encode(), self._cookie.encode()):
            return response("401 Unauthorized", t("mirror.open_link").encode())
        return None

    async def _answer(self, request: Request) -> bytes | None:
        """The answer to a request that is not passed through as it is, or None."""
        route = (request.method, request.path)
        if route == ("GET", "/"):
            return response("200 OK", page(await self._fetch("/")), "text/html")
        if request.method == "GET" and request.path in OWN_FILES:
            name, content_type = OWN_FILES[request.path]
            body = web_file(name)
            if name.endswith(".js"):
                texts = {k: t(f"mirror.page.{k}") for k in PAGE_TEXTS}
                values = {"VIEW_ONLY": self.view_only, "TEXT": texts, "FRAMES": frames(self.product)}
                body = "".join(f"const {k} = {json.dumps(v)};\n" for k, v in values.items()).encode() + body
            return response("200 OK", body, content_type, keep=True)
        if route in (("POST", "/awake/on"), ("POST", "/awake/off")):
            self.keep_awake(request.path == "/awake/on")
            return response("200 OK", keep=True)
        if route == ("POST", "/window") and self.window is not None:
            return response("200 OK" if self._window_command(request.body) else "400 Bad Request", keep=True)
        if route in (("POST", "/agent/pause"), ("POST", "/agent/resume")):
            mirror_state.set_paused(self.udid, request.path == "/agent/pause")
        if request.path == "/agent" or route[1].startswith("/agent/") and request.method == "POST":
            state = {"paused": mirror_state.paused(self.udid), "activity": mirror_state.activity(self.udid)}
            state["awake"] = self.awake
            return response("200 OK", json.dumps(state).encode(), "application/json", keep=True)
        if route not in self._routes:
            allowed = VIEW_ROUTES | CONTROL_ROUTES
            return response("403 Forbidden" if route in allowed else "404 Not Found", keep=True)
        if route in INPUT_ROUTES:
            await self._send_input(request)
            return response("200 OK", b"ok", keep=True)
        return None

    async def _save(self, kind: str, length: int, reader: asyncio.StreamReader) -> bool:
        """Put a screenshot or recording from the floating window into Downloads; a browser does that itself.
        The page chooses only what kind of file it is, never its name or place."""
        if kind not in ("png", "mp4", "webm"):
            return False
        folder = Path.home() / "Downloads"
        name = time.strftime(f"iPhone %Y-%m-%d %H.%M.%S.{kind}")
        target = (folder if folder.is_dir() else Path.home()) / name
        file = target.open("xb")
        try:
            with file:
                while length:
                    chunk = await asyncio.wait_for(reader.read(min(length, 1 << 20)), IDLE_TIMEOUT)
                    if not chunk:
                        raise asyncio.IncompleteReadError(b"", length)
                    file.write(chunk)
                    length -= len(chunk)
        except BaseException:
            target.unlink(missing_ok=True)  # Windows deletes only closed files
            raise
        return True

    def keep_awake(self, on: bool) -> None:
        self.awake = on
        self._awake_changed.set()

    async def hold_awake(self, rsd: Any) -> None:
        """Keep the iPhone from locking while the switch is on. iOS ends such an assertion as soon as the
        connection that asked for it closes. Runs in place of ScreenStreamServer's own loop, which has no switch."""
        while True:
            self._awake_changed.clear()
            if not self.awake:
                await self._awake_changed.wait()
                continue
            try:
                async with PowerAssertionService(rsd) as service:
                    while self.awake:
                        async with service.create_power_assertion(
                            "PreventUserIdleSystemSleep", "iphone-mcp.mirror", 3 * KEEP_AWAKE_INTERVAL
                        ):
                            with contextlib.suppress(TimeoutError):
                                await asyncio.wait_for(self._awake_changed.wait(), KEEP_AWAKE_INTERVAL)
                            self._awake_changed.clear()
            except Exception:  # whatever it was: the picture goes on, and the next attempt may work
                await asyncio.sleep(1)

    def _window_command(self, body: bytes) -> bool:
        """Pass on a new size, "keep on top" or "close" from the page to the window, and nothing else."""
        try:
            command = json.loads(body)
        except ValueError:
            return False
        match command:
            case (
                {"size": [int() | float(), int() | float()]} | {"on_top": bool()} | {"close": True} | {"drag": True}
            ) if len(command) == 1:
                assert self.window is not None
                self.window.write(json.dumps(command).encode() + b"\n")
                return True
        return False

    # ---------- ScreenStreamServer side ----------
    def _head(self, method: str, target: str, body: bytes = b"", content_type: str = "", keep: bool = False) -> bytes:
        if not content_type.isascii() or not content_type.isprintable():
            content_type = ""
        return (
            f"{method} {target} HTTP/1.1\r\nHost: 127.0.0.1:{self._upstream_port}\r\nAuthorization: {self._auth}\r\n"
            f"Content-Type: {content_type or 'application/octet-stream'}\r\nContent-Length: {len(body)}\r\n"
            f"Connection: {'keep-alive' if keep else 'close'}\r\n\r\n"
        ).encode()

    async def _connect(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        return await asyncio.open_connection("127.0.0.1", self._upstream_port)

    async def _fetch(self, path: str) -> bytes:
        reader, writer = await self._connect()
        try:
            writer.write(self._head("GET", path))
            answer = await asyncio.wait_for(reader.read(), IDLE_TIMEOUT)
        finally:
            writer.close()
        return answer.partition(b"\r\n\r\n")[2]

    async def _pass_through(self, request: Request, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Forward a request and stream the answer until either side closes. On a still screen nothing arrives to
        be written, so the browser is watched as well: otherwise every closed tab would leave a stream behind."""
        copy = asyncio.create_task(self._copy_answer(request, writer))
        gone = asyncio.create_task(until_closed(reader))
        try:
            await asyncio.wait((copy, gone), return_when=asyncio.FIRST_COMPLETED)
            if copy.done():
                await copy
        finally:
            copy.cancel()
            gone.cancel()
            await asyncio.gather(copy, gone, return_exceptions=True)

    async def _copy_answer(self, request: Request, writer: asyncio.StreamWriter) -> None:
        target = f"{request.path}?{request.query}" if request.query else request.path
        up_reader, up_writer = await self._connect()
        try:
            up_writer.write(
                self._head(request.method, target, request.body, request.headers.get("content-type", "")) + request.body
            )
            await up_writer.drain()
            head = await up_reader.readuntil(b"\r\n\r\n")
            writer.write(head[:-2] + _EXTRA + b"\r\n")
            while chunk := await up_reader.read(65536):
                writer.write(chunk)
                await writer.drain()
        finally:
            up_writer.close()

    async def _send_input(self, request: Request) -> None:
        async with self._input_lock:
            for attempt in range(2):
                fresh = self._input is None
                try:
                    if self._input is None:
                        self._input = await self._connect()
                    reader, writer = self._input
                    writer.write(self._head("POST", request.path, request.body, keep=True) + request.body)
                    await writer.drain()
                    await reader.readuntil(b"\r\n\r\n")
                    await reader.readexactly(2)  # "ok"
                    return
                except (OSError, asyncio.IncompleteReadError):
                    self._drop_input()
                    if fresh or attempt:
                        raise ConnectionRefusedError("the screen stream has ended") from None
                except BaseException:  # cancelled half-way: the next answer would be read for the wrong request
                    self._drop_input()
                    raise

    def _drop_input(self) -> None:
        if self._input is not None:
            self._input[1].close()
            self._input = None


# ---------------------------------------------------------------- running it
def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def wait_until_listening(port: int, task: asyncio.Task) -> None:
    while not task.done():
        with contextlib.suppress(OSError):
            _, writer = await asyncio.open_connection("127.0.0.1", port)
            writer.close()
            return
        await asyncio.sleep(0.1)
    await task  # raises what went wrong


def explain(error: BaseException) -> str:
    """The reason to show. iOS refuses the stream during a call or while an app uses the camera or microphone;
    pymobiledevice3 replaces its reason by a general one and keeps the original as the context."""
    from pymobiledevice3.remote.core_device.display_service import is_media_in_use_error

    if is_media_in_use_error(error):
        original = str(error.__context__ or error)
        reason = original.partition("startmediastream: ")[2] or original
        return t("mirror.busy", reason=re.sub(r"\s*\(code -?\d+\)$", "", reason))
    return t("mirror.failed", error=str(error) or type(error).__name__)


async def wifi_provider(udid: str | None) -> Any:
    """The way to the iPhone over the local network, encrypted with the keys from pairing over the cable."""
    from pymobiledevice3.lockdown import create_using_mobdev2
    from pymobiledevice3.remote.tunnel_service import CoreDeviceTunnelProxy
    from pymobiledevice3.remote.userspace_tunnel import TunnelProvider

    lockdown = await create_using_mobdev2(udid=udid)
    try:
        return TunnelProvider(await CoreDeviceTunnelProxy.create(lockdown), lockdown)
    except BaseException:
        await lockdown.close()
        raise


@contextlib.asynccontextmanager
async def tunnel(udid: str | None) -> AsyncIterator[Any]:
    """The developer tunnel: over the cable or Apple's Wi-Fi sync, else straight over the local network."""
    from pymobiledevice3.exceptions import ConnectionFailedToUsbmuxdError, DeviceNotFoundError, NoDeviceConnectedError
    from pymobiledevice3.remote.userspace_tunnel import UserspaceRsdTunnel

    connection: Any = UserspaceRsdTunnel(serial=udid)
    try:
        rsd = await connection.aopen()
    except (ConnectionFailedToUsbmuxdError, DeviceNotFoundError, NoDeviceConnectedError):
        connection = UserspaceRsdTunnel(serial=udid, provider_factory=lambda: wifi_provider(udid))
        rsd = await connection.aopen()
    try:
        yield rsd
    finally:
        await connection.aclose()


async def open_window(url: str) -> asyncio.subprocess.Process:
    window = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "iphone_mcp.mirror_window", stdin=asyncio.subprocess.PIPE
    )
    assert window.stdin is not None
    window.stdin.write(url.encode() + b"\n")
    return window


async def window_closed(window: asyncio.subprocess.Process, front: MirrorFront, stream: asyncio.Task) -> None:
    """Closing the window ends the mirror. One that could not open, or crashed, is replaced by the browser."""
    failed = await window.wait()
    front.window = None
    if failed and not stream.done():
        webbrowser.open(front.url)
    else:
        stream.cancel()


async def mirror(udid: str | None, port: int, view_only: bool, show: str) -> None:
    from pymobiledevice3.exceptions import AlreadyMountedError
    from pymobiledevice3.remote.core_device.screen_stream import ScreenStreamServer
    from pymobiledevice3.services.mobile_image_mounter import auto_mount

    if pid := mirror_state.mirror_pid(udid):
        raise MirrorError(t("mirror.already_open", pid=pid))
    async with tunnel(udid) as rsd:
        version = str(rsd.product_version)
        if int(version.split(".")[0]) < MIN_IOS:
            raise MirrorError(t("mirror.needs_ios", minimum=MIN_IOS, version=version))
        with contextlib.suppress(AlreadyMountedError):
            await auto_mount(rsd)
        password = secrets.token_urlsafe(32)
        upstream_port = free_port()
        upstream: Any = ScreenStreamServer(rsd, http_port=upstream_port, password=password, audio_default_on=False)
        front = MirrorFront(udid, upstream_port, password, view_only=view_only, product=rsd.product_type)
        upstream._keep_awake_loop = lambda: front.hold_awake(rsd)
        stream = asyncio.create_task(upstream.serve())  # ends on Ctrl+C, SIGTERM or when the iPhone disconnects
        window = closing = None
        try:
            await wait_until_listening(upstream_port, stream)
            try:
                await front.start(port)
            except OSError:
                raise MirrorError(t("mirror.port_in_use", port=port)) from None
            mirror_state.opened(udid)
            hangup = getattr(signal, "SIGHUP", None)
            if hangup and signal.getsignal(hangup) != signal.SIG_IGN:  # not under nohup
                # closing the terminal window must end the pause, too
                asyncio.get_running_loop().add_signal_handler(hangup, stream.cancel)
            print(t("mirror.open", url=front.url), flush=True)
            if show == "window" and mirror_window.available():
                window = await open_window(front.url)
                front.window = window.stdin
                closing = asyncio.create_task(window_closed(window, front, stream))
            elif show != "none":
                webbrowser.open(front.url)
            with contextlib.suppress(asyncio.CancelledError):
                await stream
        finally:
            if window is not None and window.returncode is None:
                assert window.stdin is not None
                window.stdin.close()  # tells it to close
                try:
                    await asyncio.wait_for(window.wait(), 5)
                except TimeoutError:
                    window.kill()
            if closing is not None:
                closing.cancel()
            await front.stop()
            mirror_state.closed(udid)
            if not stream.done():
                stream.cancel()
            await asyncio.gather(stream, return_exceptions=True)


def run(udid: str | None = None, port: int = DEFAULT_PORT, view_only: bool = False, show: str = "window") -> int:
    from .connection import Connection

    print(t("mirror.starting"), flush=True)
    try:
        asyncio.run(mirror(udid or Connection().udid, port, view_only, show))
    except KeyboardInterrupt:
        pass
    except MirrorError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1
    except Exception as e:  # noqa: BLE001 - no connection, no developer image, stream refused
        print(f"✗ {explain(e)}", file=sys.stderr)
        return 1
    print(t("mirror.closed"))
    return 0
