# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Launching WebDriverAgent through pymobiledevice3, with the device side simulated."""

import asyncio
from types import SimpleNamespace

import pytest
from pymobiledevice3.exceptions import AlreadyMountedError

from iphone_mcp import xctest_launcher
from iphone_mcp.xctest_launcher import XCTestLauncher

UDID = "00008130-000A0A0A0A0A0A0A"


def usbmux(monkeypatch, *devices, fail=False):
    async def list_devices():
        if fail:
            raise ConnectionRefusedError("no usbmuxd")
        return list(devices)

    monkeypatch.setattr("pymobiledevice3.usbmux.list_devices", list_devices)


def lockdown(monkeypatch, version):
    seen = []

    async def create_using_usbmux(udid):
        seen.append(udid)
        return SimpleNamespace(udid=UDID, product_version=version)

    monkeypatch.setattr("pymobiledevice3.lockdown.create_using_usbmux", create_using_usbmux)
    return seen


class FakeTunnel:
    instances: list = []

    def __init__(self, serial, remotepairing):
        self.serial, self.remotepairing = serial, remotepairing
        self.closed = False
        FakeTunnel.instances.append(self)

    async def aopen(self):
        return SimpleNamespace(udid=UDID, kind="rsd")

    async def aclose(self):
        self.closed = True
        raise RuntimeError("closing twice")  # must be swallowed by stop()


@pytest.fixture
def tunnel(monkeypatch):
    FakeTunnel.instances = []
    monkeypatch.setattr("pymobiledevice3.remote.userspace_tunnel.UserspaceRsdTunnel", FakeTunnel)
    return FakeTunnel


def test_free_port_is_bindable():
    port = xctest_launcher._free_port()
    assert 0 < port < 65536


def test_old_ios_uses_lockdown_over_usb(monkeypatch, tunnel):
    seen = lockdown(monkeypatch, "16.7.2")
    usbmux(monkeypatch, SimpleNamespace(serial=UDID, connection_type="USB"))
    x = XCTestLauncher(udid=None, runner_bundle_id=None)
    provider = asyncio.run(x._open_provider())
    assert provider.product_version == "16.7.2" and seen == [None]
    assert x.udid == UDID and x.transport == "USB (lockdown, no Xcode)"
    assert tunnel.instances == []


def test_old_ios_over_wifi_sync(monkeypatch, tunnel):
    lockdown(monkeypatch, "15.0")
    usbmux(
        monkeypatch,
        SimpleNamespace(serial="other", connection_type="USB"),
        SimpleNamespace(serial=UDID, connection_type="Network"),
    )
    x = XCTestLauncher(udid=UDID, runner_bundle_id=None)
    asyncio.run(x._open_provider())
    assert x.transport == "Wi-Fi (lockdown, no Xcode)"


def test_new_ios_opens_userspace_tunnel(monkeypatch, tunnel):
    lockdown(monkeypatch, "18.2")
    usbmux(monkeypatch, fail=True)  # usbmux trouble only means "not via network"
    x = XCTestLauncher(udid=None, runner_bundle_id=None)
    rsd = asyncio.run(x._open_provider())
    assert rsd.kind == "rsd" and x.transport == "USB (tunnel, no Xcode)"
    (t,) = tunnel.instances
    assert (t.serial, t.remotepairing) == (UDID, False)


def test_wifi_uses_remote_pairing_without_lockdown(monkeypatch, tunnel):
    async def no_lockdown(udid):
        raise AssertionError("Wi-Fi must not use usbmux lockdown")

    monkeypatch.setattr("pymobiledevice3.lockdown.create_using_usbmux", no_lockdown)
    x = XCTestLauncher(udid=None, runner_bundle_id=None, wifi=True)
    asyncio.run(x._open_provider())
    assert x.udid == UDID and x.transport == "Wi-Fi (tunnel, no Xcode)"
    assert tunnel.instances[0].remotepairing is True


def test_via_network_unknown_device_is_false(monkeypatch):
    usbmux(monkeypatch, SimpleNamespace(serial="other", connection_type="Network"))
    assert asyncio.run(XCTestLauncher(UDID, None)._via_network()) is False


@pytest.mark.parametrize("already", [False, True])
def test_mount_ddi_tolerates_mounted_image(monkeypatch, already):
    mounted = []

    async def auto_mount(provider):
        mounted.append(provider)
        if already:
            raise AlreadyMountedError()

    monkeypatch.setattr("pymobiledevice3.services.mobile_image_mounter.auto_mount", auto_mount)
    x = XCTestLauncher(UDID, None)
    x.provider = "provider"
    asyncio.run(x._mount_ddi())
    assert mounted == ["provider"]


def installed(monkeypatch, apps):
    class Proxy:
        def __init__(self, provider):
            pass

        async def get_apps(self, application_type):
            assert application_type == "User"
            return {bid: {} for bid in apps}

    monkeypatch.setattr("pymobiledevice3.services.installation_proxy.InstallationProxyService", Proxy)


@pytest.mark.parametrize(
    ("apps", "expected"),
    [
        (
            ["com.example.app", "com.other.UITests.xctrunner", "com.me.WebDriverAgentRunner.xctrunner"],
            "com.me.WebDriverAgentRunner.xctrunner",
        ),
        (["com.example.app", "com.other.UITests.xctrunner"], "com.other.UITests.xctrunner"),
    ],
)
def test_find_runner_prefers_webdriveragent(monkeypatch, apps, expected):
    installed(monkeypatch, apps)
    assert asyncio.run(XCTestLauncher(UDID, None).find_runner()) == expected


def test_find_runner_without_runner_explains_setup(monkeypatch):
    installed(monkeypatch, ["com.example.app"])
    with pytest.raises(RuntimeError, match="iphone-mcp setup"):
        asyncio.run(XCTestLauncher(UDID, None).find_runner())


# ---------------------------------------------------------------- local forwarder
class EchoService:
    """Device-side WebDriverAgent port: answers every chunk upper-cased."""

    def __init__(self):
        self.queue: asyncio.Queue = asyncio.Queue()
        self.closed = False

    async def sendall(self, data):
        await self.queue.put(data.upper())

    async def recv_any(self, size):
        return await self.queue.get()

    async def close(self):
        self.closed = True


def test_forwarder_pipes_both_directions():
    async def go():
        service = EchoService()

        async def connect(port):
            assert port == xctest_launcher.WDA_PORT
            return service

        x = XCTestLauncher(UDID, None)
        x.provider = SimpleNamespace(create_service_connection=connect)
        server = await asyncio.start_server(x._handle, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(f"get /status HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\nbody".encode())
        await writer.drain()
        answer = b""
        while not answer.endswith(b"BODY"):  # header block first, then the rest is piped
            answer += await asyncio.wait_for(reader.read(100), 5)
        writer.close()
        for _ in range(100):  # the handler notices the closed connection and closes the device side
            if service.closed:
                break
            await asyncio.sleep(0.01)
        server.close()
        await server.wait_closed()
        return answer, service.closed

    answer, closed = asyncio.run(go())
    assert answer.startswith(b"GET /STATUS HTTP/1.1\r\nHOST: 127.0.0.1:") and answer.endswith(b"BODY")
    assert closed


def test_forwarder_closes_client_when_device_port_is_unreachable():
    async def go():
        async def connect(port):
            raise ConnectionRefusedError("WDA not up")

        x = XCTestLauncher(UDID, None)
        x.provider = SimpleNamespace(create_service_connection=connect)
        server = await asyncio.start_server(x._handle, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(f"GET /status HTTP/1.1\r\nHost: localhost:{port}\r\n\r\n".encode())
        data = await asyncio.wait_for(reader.read(100), 5)
        writer.close()
        server.close()
        await server.wait_closed()
        return data

    assert asyncio.run(go()) == b""


@pytest.mark.parametrize(
    "request_head",
    [
        b"GET /status HTTP/1.1\r\nHost: attacker.example:{port}\r\n\r\n",  # DNS rebinding
        b"GET /status HTTP/1.1\r\nHost: 127.0.0.1:1\r\n\r\n",  # another port
        b"GET /status HTTP/1.1\r\n\r\n",  # no Host at all
        b"GET /status HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nHost: evil\r\n\r\n",  # two Hosts
    ],
)
def test_forwarder_refuses_requests_not_addressed_to_itself(request_head):
    async def go():
        reached = []

        async def connect(port):
            reached.append(port)
            return EchoService()

        x = XCTestLauncher(UDID, None)
        x.provider = SimpleNamespace(create_service_connection=connect)
        server = await asyncio.start_server(x._handle, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(request_head.replace(b"{port}", str(port).encode()))
        await writer.drain()
        data = await asyncio.wait_for(reader.read(200), 5)
        writer.close()
        server.close()
        await server.wait_closed()
        return data, reached

    data, reached = asyncio.run(go())
    assert data.startswith(b"HTTP/1.1 421") and reached == []


# ---------------------------------------------------------------- start / stop
@pytest.fixture
def device(monkeypatch, tunnel):
    """iOS 18 device with a WebDriverAgent runner; the XCUITest run lasts until `finish` is set."""
    lockdown(monkeypatch, "18.2")
    usbmux(monkeypatch, SimpleNamespace(serial=UDID, connection_type="USB"))
    installed(monkeypatch, ["com.me.WebDriverAgentRunner.xctrunner"])

    async def auto_mount(provider):
        pass

    monkeypatch.setattr("pymobiledevice3.services.mobile_image_mounter.auto_mount", auto_mount)
    state = SimpleNamespace(configs=[], outcome=None)

    class TestConfig:
        @staticmethod
        async def create_for(provider, runner_bundle_id):
            state.configs.append(runner_bundle_id)
            return {"runner": runner_bundle_id}

    class XCUITestService:
        def __init__(self, provider):
            pass

        async def run(self, cfg):
            while state.outcome is None:
                await asyncio.sleep(0.005)
            if isinstance(state.outcome, BaseException):
                raise state.outcome

    monkeypatch.setattr("pymobiledevice3.services.dvt.testmanaged.xcuitest.TestConfig", TestConfig)
    monkeypatch.setattr("pymobiledevice3.services.dvt.testmanaged.xcuitest.XCUITestService", XCUITestService)
    return state


def test_start_runs_runner_and_serves_local_url(device, tunnel):
    async def go():
        x = XCTestLauncher(udid=None, runner_bundle_id=None)
        url = await x.start()
        status = (x.running, x.runner_failed)
        await x.stop()
        return x, url, status

    x, url, (running, failed) = asyncio.run(go())
    assert url.startswith("http://127.0.0.1:") and running and failed is None
    assert device.configs == ["com.me.WebDriverAgentRunner.xctrunner"]
    assert x.url is None and not x.running and tunnel.instances[0].closed


@pytest.mark.parametrize(
    ("outcome", "message"),
    [(True, "WebDriverAgent runner exited"), (ValueError("UI automation off"), "UI automation off")],
)
def test_runner_failed_reports_why(device, outcome, message):
    async def go():
        x = XCTestLauncher(udid=UDID, runner_bundle_id="com.given.xctrunner")
        await x.start()
        device.outcome = outcome
        for _ in range(200):
            if not x.running:
                break
            await asyncio.sleep(0.005)
        err = x.runner_failed
        await x.stop()
        return err

    err = asyncio.run(go())
    assert message in str(err)
    assert device.configs == ["com.given.xctrunner"]


def test_runner_failed_after_cancel(device):
    async def go():
        x = XCTestLauncher(udid=UDID, runner_bundle_id="com.given.xctrunner")
        await x.start()
        runner = x._runner
        runner.cancel()
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        err = x.runner_failed
        await x.stop()
        return err

    assert str(asyncio.run(go())) == "runner cancelled"


def test_stop_before_start_is_harmless():
    x = XCTestLauncher(UDID, None)
    asyncio.run(x.stop())
    assert x.url is None and x.runner_failed is None and not x.running
