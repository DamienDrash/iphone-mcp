# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""`iphone-mcp mirror`: who gets in, what is passed on, and the pause button that stops the agent."""

import asyncio
import contextlib
import inspect
import json
import os
import re
import sys
from types import SimpleNamespace

import pytest
from pymobiledevice3.exceptions import AlreadyMountedError, CoreDeviceError, NoDeviceConnectedError
from pymobiledevice3.remote import userspace_tunnel
from pymobiledevice3.remote.core_device import screen_stream
from pymobiledevice3.services import mobile_image_mounter

from iphone_mcp import cli, mirror, mirror_frames, mirror_state, mirror_window, paths, server
from iphone_mcp.connection import Connection

from .test_server_tools import wda  # noqa: F401 - fixture

UDID = "00008130-TEST"


@pytest.fixture(autouse=True)
def state(isolated_paths, english, monkeypatch):
    monkeypatch.setattr(server.conn, "udid", UDID)


class Upstream:
    """Stands in for ScreenStreamServer: records requests, answers like it does."""

    def __init__(self) -> None:
        self.seen: list[tuple[str, str, dict, bytes]] = []
        self.connections = 0
        self.drop_next_input = False
        self.still_screen = False
        self.left = asyncio.Event()

    async def __aenter__(self):
        self.server = await asyncio.start_server(self.handle, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *_):
        self.server.close()

    async def handle(self, reader, writer):
        self.connections += 1
        with contextlib.suppress(asyncio.IncompleteReadError, OSError):
            while True:
                request = await mirror.read_request(reader)
                if request is None:
                    break
                body = await reader.readexactly(int(request.headers["content-length"]))
                target = request.path + ("?" + request.query if request.query else "")
                if request.path in ("/touch", "/key", "/button"):
                    if self.drop_next_input:
                        self.drop_next_input = False
                        break
                    self.seen.append((request.method, target, request.headers, body))
                    writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: keep-alive\r\n\r\nok")
                    await writer.drain()
                    continue
                self.seen.append((request.method, target, request.headers, body))
                if self.still_screen:  # a stream that sends nothing until the picture changes
                    writer.write(b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n")
                    await reader.read()
                    self.left.set()
                    break
                text = b"<html><title>pymobiledevice3 screen</title><body>viewer</body></html>"
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nConnection: close\r\n\r\n" + text)
                break
        writer.close()


class Browser:
    def __init__(self, front):
        self.front = front
        self.cookie = ""

    async def send(self, raw: bytes) -> tuple[str, str, bytes]:
        reader, writer = await asyncio.open_connection("127.0.0.1", self.front.port)
        writer.write(raw)
        answer = await asyncio.wait_for(reader.read(), 5)
        writer.close()
        head, _, body = answer.partition(b"\r\n\r\n")
        return head.decode().split(" ")[1], head.decode(), body

    def build(self, method, target, body=b"", **headers) -> bytes:
        own = {"host": f"127.0.0.1:{self.front.port}", "connection": "close", "cookie": self.cookie}
        if method == "POST":
            own |= {"origin": f"http://127.0.0.1:{self.front.port}", "content-length": str(len(body))}
        own |= {k.replace("_", "-"): v for k, v in headers.items()}
        lines = "".join(f"{k}: {v}\r\n" for k, v in own.items() if v is not None)
        return f"{method} {target} HTTP/1.1\r\n{lines}\r\n".encode() + body

    async def request(self, method, target, body=b"", **headers):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.front.port)
        writer.write(self.build(method, target, body, **headers))
        head = (await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)).decode()
        if "Connection: keep-alive" in head:  # such an answer does not end the connection
            rest = await reader.readexactly(int(head.partition("Content-Length: ")[2].split("\r\n")[0]))
        else:
            rest = await asyncio.wait_for(reader.read(), 5)
        writer.close()
        return head.split(" ")[1], head, rest

    async def sign_in(self):
        status, head, body = await self.request("GET", f"/?k={self.front.key}", sec_fetch_site="cross-site")
        assert status == "200" and b'url=/"' in body
        cookie = next(line for line in head.split("\r\n") if line.startswith("Set-Cookie: "))
        assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
        self.cookie = cookie.removeprefix("Set-Cookie: ").split(";")[0]


def with_front(test, **options):
    async def go():
        async with Upstream() as up:
            front = mirror.MirrorFront(UDID, up.port, "secret", **options)
            await front.start(0)
            try:
                await test(front, Browser(front), up)
            finally:
                await front.stop()

    asyncio.run(go())


def test_only_the_link_opens_the_mirror():
    async def check(front, browser, up):
        assert front.url == f"http://127.0.0.1:{front.port}/?k={front.key}"
        for target in ("/", "/?k=", "/?k=wrong", "/?x=1", "/stream.bin", "/agent"):
            status, _, body = await browser.request("GET", target)
            assert status == "401" and b"Open the link" in body
        assert up.seen == []
        await browser.sign_in()
        status, head, body = await browser.request("GET", "/")
        assert status == "200" and b"viewer" in body and b'src="/iphone-mcp.js"' in body
        assert b"iphone-mcp</title>" in body and "frame-ancestors 'none'" in head

    with_front(check)


def test_other_sites_and_hosts_stay_out():
    async def check(front, browser, up):
        await browser.sign_in()
        touch = b'{"type":"tap","x":1,"y":1}'
        assert (await browser.request("GET", "/", host="evil.example:80"))[0] == "421"  # DNS rebinding
        assert (await browser.request("GET", f"/?k={front.key}", host="evil.example"))[0] == "421"
        assert (await browser.request("GET", "/codec", sec_fetch_site="same-site"))[0] == "403"  # other local port
        assert (await browser.request("POST", "/touch", touch, origin="http://evil.example"))[0] == "403"
        assert (await browser.request("POST", "/touch", touch, origin=None))[0] == "403"
        assert (await browser.request("POST", "/agent/resume", origin="http://127.0.0.1:1"))[0] == "403"
        assert up.seen == []
        assert (await browser.request("POST", "/touch", touch))[0] == "200"

    with_front(check)


def test_known_paths_are_passed_on_with_the_password_and_nothing_else():
    async def check(front, browser, up):
        await browser.sign_in()
        status, head, body = await browser.request("GET", "/clipboard/events?since=3")
        assert status == "200" and b"viewer" in body and "nosniff" in head
        method, target, headers, _ = up.seen[-1]
        assert (method, target) == ("GET", "/clipboard/events?since=3")
        assert headers["authorization"].startswith("Basic ") and "cookie" not in headers
        count = len(up.seen)
        for method, target in (("GET", "/debug/stats"), ("POST", "/conditions"), ("GET", "/touch"), ("PUT", "/style")):
            assert (await browser.request(method, target, origin=f"http://127.0.0.1:{front.port}"))[0] == "404"
        assert len(up.seen) == count

    with_front(check)


def test_view_only_refuses_control_but_not_the_pause():
    async def check(front, browser, up):
        await browser.sign_in()
        for method, target in sorted(mirror.CONTROL_ROUTES):
            assert (await browser.request(method, target))[0] == "403"
        assert up.seen == []
        assert b"VIEW_ONLY = true" in (await browser.request("GET", "/iphone-mcp.js"))[2]
        mirror_state.opened(UDID)
        assert (await browser.request("POST", "/agent/pause"))[0] == "200" and mirror_state.paused(UDID)

    with_front(check, view_only=True)


def test_input_keeps_its_order_on_one_connection_and_reconnects_once():
    async def check(front, browser, up):
        await browser.sign_in()
        before = up.connections
        await asyncio.gather(
            *(front._send_input(mirror.Request("POST", "/touch", "", {}, b"%d" % i)) for i in range(20))
        )
        assert [body for *_, body in up.seen] == [b"%d" % i for i in range(20)]
        assert up.connections == before + 1
        up.drop_next_input = True
        assert (await browser.request("POST", "/key", b"again"))[0] == "200"
        assert up.seen[-1][3] == b"again"
        up.server.close()
        front._drop_input()
        assert (await browser.request("POST", "/key", b"gone"))[0] == "502"

    with_front(check)


@pytest.mark.parametrize(
    ("raw", "status"),
    [
        (b"nonsense\r\n\r\n", "400"),
        (b"GET http://x/ HTTP/1.1\r\n\r\n", "400"),
        (b"GET / HTTP/1.1\r\nHost: a\r\nHost: b\r\n\r\n", "400"),
        (b"POST /touch HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n", "400"),
        (b"POST /touch HTTP/1.1\r\nContent-Length: -1\r\n\r\n", "400"),
        (b"POST /touch HTTP/1.1\r\nContent-Length: " + b"9" * 5000 + b"\r\n\r\n", "400"),
        (b"GET /codec?a\nX-Injected:1 HTTP/1.1\r\n\r\n", "400"),
        (b"POST /touch HTTP/1.1\r\nContent-Length: 70000\r\n\r\n", "413"),
        (b"GET / HTTP/1.1\r\nX: " + b"a" * 40_000 + b"\r\n\r\n", "431"),
    ],
)
def test_malformed_requests_are_refused(raw, status):
    async def check(front, browser, up):
        assert (await browser.send(raw))[0] == status

    with_front(check)


def test_closing_the_tab_ends_the_stream_even_on_a_still_screen():
    async def check(front, browser, up):
        await browser.sign_in()
        up.still_screen = True
        reader, writer = await asyncio.open_connection("127.0.0.1", front.port)
        writer.write(browser.build("GET", "/stream.bin"))
        await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
        assert not up.left.is_set()
        writer.close()
        await asyncio.wait_for(up.left.wait(), 5)

    with_front(check)


def test_page_without_the_expected_body_still_gets_the_bar():
    assert mirror.page(b"<p>new viewer</p>").endswith(b'<script src="/iphone-mcp.js"></script>')


# ---------------------------------------------------------------- the agent side
def call(name, **arguments):
    """A tool call through a real MCP client session, the way an agent makes it."""
    from mcp import Client

    async def go():
        async with Client(server.mcp) as client:
            result = await client.call_tool(name, arguments)
            return result.is_error, "\n".join(getattr(c, "text", "[image]") for c in result.content)

    return asyncio.run(go())


def test_pause_stops_every_tool_until_resume(wda):  # noqa: F811
    mirror_state.opened(UDID)
    assert call("iphone_tap", x=100, y=200)[0] is False
    mirror_state.set_paused(UDID, True)
    calls = len(wda.calls)
    for name, arguments in (("iphone_tap", {"x": 1, "y": 2}), ("iphone_screenshot", {}), ("iphone_status", {})):
        failed, text = call(name, **arguments)
        assert failed and "paused you" in text
    assert len(wda.calls) == calls  # nothing reached the iPhone
    mirror_state.set_paused(UDID, False)
    assert call("iphone_tap", x=1, y=2)[0] is False


def test_pause_during_a_batch_stops_the_rest_and_hides_what_it_saw(wda, monkeypatch):  # noqa: F811
    mirror_state.opened(UDID)
    taps = []
    original = server.WDAClient.tap

    async def tap(self, x, y, hold_ms=50):
        taps.append((x, y))
        mirror_state.set_paused(UDID, True)
        await original(self, x, y, hold_ms)

    monkeypatch.setattr(server.WDAClient, "tap", tap)
    step = {"tool": "iphone_tap", "args": {"x": 5, "y": 5}, "optional": True}
    failed, text = call("iphone_batch", steps=[step, step], finish="screenshot")
    assert failed and "may have been carried out" in text and "[image]" not in text
    assert taps == [(5, 5)]


def test_the_mirror_shows_the_tool_and_where_it_touches_but_never_text(wda):  # noqa: F811
    call("iphone_tap", x=10, y=10)
    assert mirror_state.activity(UDID) is None  # no mirror open: nothing is recorded
    mirror_state.opened(UDID)
    call("iphone_tap", x=100, y=200)
    seen = mirror_state.activity(UDID)
    assert seen["tool"] == "iphone_tap" and len(seen["touch"]) == 1
    assert all(0 < v < 1 for v in seen["touch"][0])
    call("iphone_type", text="my secret")
    assert mirror_state.activity(UDID)["tool"] == "iphone_type"
    assert "secret" not in paths.STATE_FILE.read_text()


def test_a_pause_ends_with_the_mirror(monkeypatch):
    mirror_state.opened(UDID)
    mirror_state.set_paused(UDID, True)
    assert mirror_state.paused(UDID) and mirror_state.mirror_pid(UDID) == os.getpid()
    assert not mirror_state.paused("OTHER-IPHONE")
    monkeypatch.setattr(paths, "pid_alive", lambda pid: False)  # the mirror crashed
    assert not mirror_state.paused(UDID)
    monkeypatch.undo()


def test_a_reused_process_number_is_not_a_mirror(monkeypatch):
    paths.update_device_state(UDID, mirror_pid=os.getppid(), mirror_process="python3.12", agent_paused=True)
    monkeypatch.setattr(paths, "process_name", lambda pid: "python3.12")
    assert mirror_state.paused(UDID)
    monkeypatch.setattr(paths, "process_name", lambda pid: None)  # unknown: better obey the pause
    assert mirror_state.paused(UDID)
    monkeypatch.setattr(paths, "process_name", lambda pid: "Safari")
    assert not mirror_state.paused(UDID) and mirror_state.mirror_pid(UDID) is None


def test_a_process_of_another_user_counts_as_running(monkeypatch):
    if sys.platform == "win32":
        pytest.skip("POSIX only")

    def kill(pid, sig):
        raise PermissionError

    monkeypatch.setattr(os, "kill", kill)
    assert paths.pid_alive(1)


def test_closing_does_not_touch_another_mirror():
    paths.update_device_state(UDID, mirror_pid=os.getppid(), agent_paused=True)
    mirror_state.closed(UDID)
    assert mirror_state.paused(UDID)


# ---------------------------------------------------------------- starting
@pytest.fixture
def iphone(monkeypatch):
    """A fake iPhone tunnel and a fake ScreenStreamServer; returns their switches."""
    fake = SimpleNamespace(version="27.3", error=None, opened=[], mounted=0, unplugged=False, closed=0)

    class Tunnel:
        def __init__(self, serial=None, provider_factory=None):
            fake.serial = serial
            self.wifi = provider_factory is not None

        async def aopen(self):
            if fake.unplugged and not self.wifi:
                raise NoDeviceConnectedError()
            fake.wifi = self.wifi
            return SimpleNamespace(product_version=fake.version, product_type="iPhone16,2")

        async def aclose(self):
            fake.closed += 1

    class Stream:
        def __init__(self, rsd, *, http_port, password, audio_default_on):
            self.port = http_port

        async def serve(self):
            if fake.error:
                raise fake.error
            listener = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", self.port)
            for _ in range(100):
                if fake.opened:
                    break
                await asyncio.sleep(0.02)
            listener.close()

    async def auto_mount(rsd):
        fake.mounted += 1
        raise AlreadyMountedError()

    def open_browser(url):
        fake.opened.append(url)
        fake.pid_while_open = mirror_state.mirror_pid(UDID)

    monkeypatch.setattr(userspace_tunnel, "UserspaceRsdTunnel", Tunnel)
    monkeypatch.setattr(screen_stream, "ScreenStreamServer", Stream)
    monkeypatch.setattr(mobile_image_mounter, "auto_mount", auto_mount)
    monkeypatch.setattr(mirror.webbrowser, "open", open_browser)
    monkeypatch.setattr(mirror_window, "available", lambda: False)
    monkeypatch.setattr(Connection, "__init__", lambda self: setattr(self, "udid", UDID))
    return fake


def test_command_opens_the_browser_and_cleans_up(iphone, capsys):
    assert cli.main(["mirror", "--port", str(mirror.free_port())]) == 0
    assert iphone.serial == UDID and iphone.mounted == 1
    assert iphone.opened and iphone.opened[0] in capsys.readouterr().out
    assert iphone.pid_while_open == os.getpid() and mirror_state.mirror_pid(UDID) is None


def test_reasons_why_it_cannot_start(iphone, capsys):
    iphone.version = "26.6.2"
    assert mirror.run() == 1 and "needs iOS 27" in capsys.readouterr().err
    iphone.version = "27.3"

    try:
        try:
            raise CoreDeviceError(
                "Failed to invoke x.startmediastream: A phone call is in progress. (code 9022)", code=9022
            )
        except CoreDeviceError as e:
            raise CoreDeviceError("camera or microphone", code=e.code) from None
    except CoreDeviceError as e:
        iphone.error = e
    assert mirror.run() == 1 and "right now: A phone call is in progress.\n" in capsys.readouterr().err

    iphone.error = RuntimeError("no developer image")
    assert mirror.run() == 1 and "no developer image" in capsys.readouterr().err

    iphone.error = None
    paths.update_device_state(UDID, mirror_pid=os.getpid())
    assert mirror.run() == 1 and "already open" in capsys.readouterr().err


@pytest.mark.skipif(sys.platform == "win32", reason="Windows lets two servers share a port")
def test_port_in_use(iphone, capsys):
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        assert mirror.run(port=s.getsockname()[1]) == 1
    assert "is in use" in capsys.readouterr().err


def test_page_script_gets_its_texts():
    async def check(front, browser, up):
        await browser.sign_in()
        body = (await browser.request("GET", "/iphone-mcp.js"))[2].decode()
        values = dict(re.findall(r"^const ([A-Z_]+) = (.*);$", body, re.M))
        assert json.loads(values["TEXT"])["pause"] == "Pause agent" and values["VIEW_ONLY"] == "false"
        assert json.loads(values["FRAMES"])[0]["cutout"] == "island"
        assert (await browser.request("GET", "/iphone-mcp.css"))[0] == "200"
        assert json.loads((await browser.request("GET", "/agent"))[2]) == {
            "paused": False,
            "activity": None,
            "awake": True,
        }

    with_front(check, product="iPhone16,2")


def test_without_the_cable_it_uses_the_local_network(iphone):
    iphone.unplugged = True
    assert mirror.run(show="browser") == 0
    assert iphone.wifi and iphone.closed == 1


def test_no_open_only_prints_the_link(iphone, monkeypatch, capsys):
    monkeypatch.setattr(mirror_window, "available", lambda: pytest.fail("looked for a window"))
    assert cli.main(["mirror", "--no-open", "--port", str(mirror.free_port())]) == 0
    assert not iphone.opened and "http://127.0.0.1:" in capsys.readouterr().out


# ---------------------------------------------------------------- the floating window
def test_closing_the_window_ends_the_mirror(iphone, monkeypatch, tmp_path):
    link = tmp_path / "link"
    window = tmp_path / "window.py"
    window.write_text(f"import sys\nopen({str(link)!r}, 'w').write(sys.stdin.readline())\n")
    started = asyncio.create_subprocess_exec

    async def start(program, *_, **options):
        return await started(program, str(window), **options)

    monkeypatch.setattr(mirror_window, "available", lambda: True)
    monkeypatch.setattr(mirror.asyncio, "create_subprocess_exec", start)
    assert mirror.run() == 0
    assert "/?k=" in link.read_text() and not iphone.opened and mirror_state.mirror_pid(UDID) is None


def test_a_window_that_cannot_open_is_replaced_by_the_browser(iphone, monkeypatch):
    started = asyncio.create_subprocess_exec
    monkeypatch.setattr(mirror_window, "available", lambda: True)
    monkeypatch.setattr(
        mirror.asyncio,
        "create_subprocess_exec",
        lambda program, *_, **o: started(program, "-c", "raise SystemExit(1)", **o),
    )
    assert mirror.run() == 0
    assert len(iphone.opened) == 1


def test_page_controls_its_window_and_nothing_else():
    async def check(front, browser, up):
        await browser.sign_in()
        assert (await browser.request("POST", "/window", b'{"close": true}'))[0] == "404"  # in a browser tab
        sent = []
        front.window = SimpleNamespace(write=sent.append)
        for good in ({"size": [300, 600.5]}, {"on_top": True}, {"drag": True}, {"close": True}):
            assert (await browser.request("POST", "/window", json.dumps(good).encode()))[0] == "200"
            assert json.loads(sent.pop()) == good
        for bad in (b"{", b"[]", b'{"size": ["1", 2]}', b'{"close": true, "x": 1}', b'{"url": "http://a"}'):
            assert (await browser.request("POST", "/window", bad))[0] == "400"
        assert not sent
        assert (await browser.request("POST", "/window", b'{"close": true}', origin="http://evil"))[0] == "403"

    with_front(check)


def test_window_follows_commands_and_closes_with_the_mirror(monkeypatch):
    calls = []
    monkeypatch.setattr(mirror_window.threading, "Timer", lambda *_: SimpleNamespace(start=lambda: None))
    window = SimpleNamespace(
        resize=lambda *size: calls.append(size), destroy=lambda: calls.append("closed"), on_top=False
    )
    mirror_window.follow(window, ['{"size": [1, 99999]}\n', '{"on_top": true}\n'])
    assert calls == [(mirror_window.SMALLEST[0], 4000), "closed"] and window.on_top is True
    calls.clear()
    mirror_window.follow(window, ['{"close": true}\n', '{"size": [500, 500]}\n'])
    assert calls == ["closed"]


def test_window_saves_pictures_and_recordings_in_downloads(monkeypatch, tmp_path):
    (tmp_path / "Downloads").mkdir()
    monkeypatch.setattr(mirror.Path, "home", lambda: tmp_path)

    async def check(front, browser, up):
        await browser.sign_in()
        assert (await browser.request("POST", "/save?png", b"x"))[0] == "404"  # a browser saves files itself
        front.window = SimpleNamespace(write=None)
        assert (await browser.request("POST", "/save?png", b"picture" * 50_000))[0] == "200"
        assert (await browser.request("POST", "/save?../../x.sh", b"x"))[0] == "400"
        (saved,) = (tmp_path / "Downloads").iterdir()
        assert saved.suffix == ".png" and saved.read_bytes() == b"picture" * 50_000

        saved.unlink()  # a transfer that breaks off leaves no half file
        _, writer = await asyncio.open_connection("127.0.0.1", front.port)
        writer.write(browser.build("POST", "/save?mp4", b"half", content_length="1000"))
        await writer.drain()
        writer.close()
        for _ in range(100):
            await asyncio.sleep(0.01)
        assert not list((tmp_path / "Downloads").iterdir())

    with_front(check)


# ---------------------------------------------------------------- keep awake, frames, page
def test_keep_awake_switch_holds_and_releases_the_iphone(monkeypatch):
    monkeypatch.setattr(mirror, "KEEP_AWAKE_INTERVAL", 0.01)
    log = []

    class Assertions:
        def __init__(self, rsd):
            if not log:
                log.append("failed")
                raise OSError("first attempt fails")

        async def __aenter__(self):
            log.append("open")
            return self

        async def __aexit__(self, *_):
            log.append("closed")

        @contextlib.asynccontextmanager
        async def create_power_assertion(self, kind, name, timeout):
            log.append(kind)
            yield

    monkeypatch.setattr(mirror, "PowerAssertionService", Assertions)

    async def until(condition):
        for _ in range(300):
            if condition():
                return
            await asyncio.sleep(0.01)
        pytest.fail(str(log))

    async def check(front, browser, up):
        await browser.sign_in()
        task = asyncio.create_task(front.hold_awake(None))
        await until(lambda: log.count("PreventUserIdleSystemSleep") > 2)  # on from the start, and renewed
        await browser.request("POST", "/awake/off")
        await until(lambda: log[-1] == "closed")
        assert json.loads((await browser.request("GET", "/agent"))[2])["awake"] is False
        count = len(log)
        await asyncio.sleep(0.05)
        assert len(log) == count
        await browser.request("POST", "/awake/on")
        await until(lambda: log.count("open") == 2)
        task.cancel()

    with_front(check, view_only=True)


def test_frames_fit_their_screens():
    for product, screens in mirror_frames.SCREENS.items():
        for frame in mirror_frames.frames(product):
            top, right, bottom, left = frame["border"]
            height = frame["height"] / frame["scale"] + top + bottom
            width = frame["width"] / frame["scale"] + left + right
            for name, edge, start, length in frame["buttons"]:
                assert start + length < (width if edge in ("top", "bottom") else height), (product, name)
        assert len(screens) == (2 if product == "iPhone19,4" else 1)  # the Duo has a screen outside and one inside
    assert mirror_frames.frames("iPhone99,1") == mirror_frames.frames(None) == []


def test_viewer_of_pymobiledevice3_has_what_our_page_builds_on():
    from importlib import resources

    folder = resources.files("pymobiledevice3").joinpath("resources", "serve_web")
    html, script = (folder.joinpath(name).read_text("utf-8") for name in ("viewer.html", "viewer.js"))
    ours = mirror.web_file("mirror.js").decode()
    own = set(re.findall(r"id: '([\w-]+)'", ours))
    for used in set(re.findall(r"(?:\$|press)\('([\w-]+)'\)", ours)) - own:
        assert f'id="{used}"' in html, used
    for name in ("function fitCanvasToViewport", "function downloadBlob", "function setZoom", "function tsStamp"):
        assert name in script
    for name in ("let zoom", "let visualRotation", "let audioActive", "new AudioContext(", "audioCtx.destination"):
        assert name in script
    assert '<link rel="stylesheet" href="/viewer.css">' in html
    assert "create_task(self._keep_awake_loop())" in inspect.getsource(screen_stream.ScreenStreamServer.serve)
    assert "/viewer.css" not in mirror.page(html.encode()).decode()
