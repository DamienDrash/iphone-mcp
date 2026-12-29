# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Connection discovery, WebDriverAgent start/stop and recovery, without a device or subprocesses."""

import asyncio
import contextlib
import json
import subprocess
from types import SimpleNamespace

import pytest

from iphone_mcp import connection, paths, xctest_launcher
from iphone_mcp.wda import WDAConnectionError, WDAError

UDID = "00008130-000A0A0A0A0A0A0A"
OTHER = "00008130-000B0B0B0B0B0B0B"
_real_sleep = asyncio.sleep


@pytest.fixture
def fast_sleep(monkeypatch):
    """asyncio.sleep without the wait, so retry loops run instantly."""

    async def sleep(_delay, result=None):
        await _real_sleep(0)
        return result

    monkeypatch.setattr(connection.asyncio, "sleep", sleep)


class FakeClient:
    """Stands in for WDAClient: reachable only for URLs in `reachable`."""

    reachable: set[str] = set()
    status_value: dict = {}
    instances: list["FakeClient"] = []

    def __init__(self, url, timeout=30):
        self.url = url
        self.closed = False
        FakeClient.instances.append(self)

    async def status(self):
        if self.url not in FakeClient.reachable:
            raise WDAConnectionError("unreachable")
        return FakeClient.status_value

    async def close(self):
        self.closed = True


@pytest.fixture
def fake_client(monkeypatch):
    FakeClient.reachable = set()
    FakeClient.status_value = {}
    FakeClient.instances = []
    monkeypatch.setattr(connection, "WDAClient", FakeClient)
    return FakeClient


def new_conn(monkeypatch, **env) -> connection.Connection:
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    c = connection.Connection()
    c.keep_awake = False
    return c


def no_coredevice(monkeypatch, devices=None, usbmux=None):
    async def cd():
        return list(devices or [])

    async def um():
        return list(usbmux or [])

    monkeypatch.setattr(connection, "coredevice_devices", cd)
    monkeypatch.setattr(connection, "usbmux_devices_all", um)


# ---------------------------------------------------------------- helpers
def test_coredevice_devices_empty_off_macos(monkeypatch):
    monkeypatch.setattr(paths, "IS_MAC", False)
    assert asyncio.run(connection.coredevice_devices()) == []


def _devicectl(monkeypatch, tmp_path, payload=None, fail=False):
    """Fake `xcrun devicectl list devices --json-output <file>` writing `payload` to a file in tmp_path."""
    out = tmp_path / "devicectl.json"
    seen = []

    @contextlib.contextmanager
    def named_tmp(suffix=""):
        yield SimpleNamespace(name=str(out))

    async def exec_(*cmd, **kw):
        seen.append(cmd)
        if fail:
            raise FileNotFoundError("xcrun")
        out.write_text(json.dumps(payload), encoding="utf-8")

        class Proc:
            async def wait(self):
                return 0

        return Proc()

    monkeypatch.setattr(paths, "IS_MAC", True)
    monkeypatch.setattr(connection.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(connection.tempfile, "NamedTemporaryFile", named_tmp)
    monkeypatch.setattr(connection.asyncio, "create_subprocess_exec", exec_)
    return seen


def test_coredevice_devices_keeps_physical_iphones_only(monkeypatch, tmp_path):
    payload = {
        "result": {
            "devices": [
                {
                    "hardwareProperties": {
                        "platform": "iOS",
                        "reality": "physical",
                        "udid": UDID,
                        "marketingName": "iPhone 15 Pro",
                    },
                    "deviceProperties": {
                        "name": "Test Phone",
                        "osVersionNumber": "18.2",
                        "developerModeStatus": "enabled",
                    },
                    "connectionProperties": {"tunnelState": "connected", "transportType": "wired"},
                },
                {"hardwareProperties": {"platform": "iOS", "reality": "virtual", "udid": "SIM"}},
                {"hardwareProperties": {"platform": "watchOS", "reality": "physical", "udid": "WATCH"}},
            ]
        }
    }
    seen = _devicectl(monkeypatch, tmp_path, payload)
    devices = asyncio.run(connection.coredevice_devices())
    assert devices == [
        {
            "tunnelState": "connected",
            "transportType": "wired",
            "udid": UDID,
            "name": "Test Phone",
            "model": "iPhone 15 Pro",
            "os": "18.2",
            "developerMode": "enabled",
        }
    ]
    assert seen[0][:5] == ("xcrun", "devicectl", "list", "devices", "--json-output")


def test_coredevice_devices_empty_when_devicectl_fails(monkeypatch, tmp_path):
    _devicectl(monkeypatch, tmp_path, fail=True)
    assert asyncio.run(connection.coredevice_devices()) == []


def test_usbmux_devices_all_lists_usb_first(monkeypatch):
    wifi = SimpleNamespace(serial="A", connection_type="Network")
    usb = SimpleNamespace(serial="B", connection_type="USB")

    async def list_devices():
        return [wifi, usb]

    monkeypatch.setattr("pymobiledevice3.usbmux.list_devices", list_devices)
    assert asyncio.run(connection.usbmux_devices_all()) == [usb, wifi]


def test_usbmux_devices_all_empty_without_usbmuxd(monkeypatch):
    async def broken():
        raise ConnectionRefusedError("no usbmuxd")

    monkeypatch.setattr("pymobiledevice3.usbmux.list_devices", broken)
    assert asyncio.run(connection.usbmux_devices_all()) == []


def test_discovery_filters_by_udid(isolated_paths, monkeypatch):
    devs = [{"udid": OTHER, "name": "B"}, {"udid": UDID, "name": "A"}]
    mux = [SimpleNamespace(serial=OTHER, connection_type="USB"), SimpleNamespace(serial=UDID, connection_type="USB")]
    no_coredevice(monkeypatch, devs, mux)
    mine = new_conn(monkeypatch, IPHONE_MCP_UDID=UDID)
    assert asyncio.run(mine.coredevice_info())["name"] == "A"
    assert [d.serial for d in asyncio.run(mine.usbmux_devices())] == [UDID]
    monkeypatch.delenv("IPHONE_MCP_UDID")
    anyone = new_conn(monkeypatch)
    assert asyncio.run(anyone.coredevice_info())["name"] == "B"  # no UDID: the first one
    assert len(asyncio.run(anyone.usbmux_devices())) == 2
    no_coredevice(monkeypatch, [{"udid": OTHER, "name": "B"}])
    assert asyncio.run(mine.coredevice_info()) is None


# ---------------------------------------------------------------- usbmux forwarding
def test_start_forward_connects_through_usbmux_and_stop_cleans_up(isolated_paths, monkeypatch):
    reached = []

    async def fake_connect(serial, connection_type, port):
        reached.append((serial, connection_type, port))
        raise ConnectionRefusedError("WDA not up")

    monkeypatch.setattr(connection, "usbmux_connect", fake_connect)
    c = new_conn(monkeypatch)

    async def go():
        port = await c._start_forward(UDID, "Network")
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(f"GET /status HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
        await writer.drain()
        await asyncio.wait_for(reader.read(100), 5)  # closed: WDA not reachable
        writer.close()
        forwarder = c._forwarder
        await c._stop_forward()
        return port, forwarder

    port, forwarder = asyncio.run(go())
    assert reached == [(UDID, "Network", connection.WDA_PORT)]
    assert forwarder is not None and forwarder._server is None and c._forwarder is None


def test_usbmux_connect_opens_a_service_connection(monkeypatch):
    seen = {}

    class Device:
        async def connect(self, port):
            seen["port"] = port
            return "sock"

    async def select_device(serial, connection_type):
        seen["select"] = (serial, connection_type)
        return Device() if serial == UDID else None

    async def from_socket(sock, mux_device):
        return ("conn", sock)

    monkeypatch.setattr("pymobiledevice3.usbmux.select_device", select_device)
    monkeypatch.setattr("pymobiledevice3.service_connection.ServiceConnection.from_socket", from_socket)
    assert asyncio.run(connection.usbmux_connect(UDID, "USB", 8100)) == ("conn", "sock")
    assert seen == {"select": (UDID, "USB"), "port": 8100}
    with pytest.raises(ConnectionError, match="not connected"):
        asyncio.run(connection.usbmux_connect("other", "USB", 8100))


# ---------------------------------------------------------------- _try / keep-awake
def test_try_remembers_wifi_ip_and_replaces_old_client(isolated_paths, monkeypatch, fake_client):
    c = new_conn(monkeypatch, IPHONE_MCP_UDID=UDID)
    old = FakeClient("http://old")
    c.client = old
    fake_client.reachable = {"http://new"}
    fake_client.status_value = {"ios": {"ip": "192.168.1.7"}}
    client = asyncio.run(c._try("http://new", "USB (test)"))
    assert client is c.client and client.url == "http://new"
    assert c.transport == "USB (test)" and old.closed
    assert paths.device_state(UDID)["last_ip"] == "192.168.1.7"


def test_try_closes_unreachable_client(isolated_paths, monkeypatch, fake_client):
    c = new_conn(monkeypatch)
    assert asyncio.run(c._try("http://down", "x")) is None
    assert fake_client.instances[-1].closed and c.client is None


def test_set_keep_awake_starts_and_cancels_the_loop(isolated_paths, monkeypatch):
    c = new_conn(monkeypatch)

    async def go():
        c.client = SimpleNamespace()
        c.set_keep_awake(True)
        task = c._keep_awake_task
        assert task is not None and not task.done()
        c.set_keep_awake(False)
        await _real_sleep(0)
        return task

    task = asyncio.run(go())
    assert task.cancelled() and c._keep_awake_task is None and c.keep_awake is False


def test_keep_awake_loop_skips_without_client_and_survives_errors(monkeypatch, isolated_paths):
    monkeypatch.setattr(connection, "KEEP_AWAKE_INTERVAL", 0)
    c = new_conn(monkeypatch)
    c.keep_awake = True
    calls = []

    class Broken:
        async def is_locked(self):
            calls.append("locked?")
            c.keep_awake = False  # end the loop after this round
            raise WDAError("hiccup")

    async def go():
        task = asyncio.create_task(c._keep_awake_loop())
        await _real_sleep(0.01)  # a few rounds without a client
        c.client = Broken()
        await asyncio.wait_for(task, 2)

    asyncio.run(go())
    assert calls == ["locked?"]


# ---------------------------------------------------------------- get(): order of attempts
def test_get_reuses_a_healthy_client(isolated_paths, monkeypatch, fake_client):
    c = new_conn(monkeypatch)
    fake_client.reachable = {"http://ok"}
    c.client = FakeClient("http://ok")
    assert asyncio.run(c.get()) is c.client


def test_get_drops_a_dead_client_and_uses_the_fixed_url(isolated_paths, monkeypatch, fake_client):
    c = new_conn(monkeypatch, IPHONE_MCP_WDA_URL="http://fixed:8100")
    dead = FakeClient("http://dead")
    c.client = dead
    fake_client.reachable = {"http://fixed:8100"}
    client = asyncio.run(c.get())
    assert dead.closed and client.url == "http://fixed:8100"
    assert c.transport == "fixed URL (http://fixed:8100)"


def test_get_uses_runner_started_without_xcode(isolated_paths, monkeypatch, fake_client):
    c = new_conn(monkeypatch)
    c._xct = SimpleNamespace(url="http://127.0.0.1:5555", transport="USB (tunnel, no Xcode)")
    fake_client.reachable = {"http://127.0.0.1:5555"}
    assert asyncio.run(c.get()).url == "http://127.0.0.1:5555"
    assert c.transport == "USB (tunnel, no Xcode)"


@pytest.mark.parametrize(
    ("mode", "transport_type", "expected"),
    [("auto", "wired", "USB (Xcode tunnel)"), ("wifi", "localNetwork", "Wi-Fi (Xcode tunnel)")],
)
def test_get_via_xcode_tunnel(isolated_paths, monkeypatch, fake_client, mode, transport_type, expected):
    info = {"udid": UDID, "tunnelState": "connected", "tunnelIPAddress": "fd00::1", "transportType": transport_type}
    no_coredevice(monkeypatch, [info])
    c = new_conn(monkeypatch, IPHONE_MCP_MODE=mode)
    fake_client.reachable = {"http://[fd00::1]:8100"}
    asyncio.run(c.get())
    assert c.transport == expected


def test_get_skips_tunnel_of_the_wrong_kind(isolated_paths, monkeypatch, fake_client):
    info = {"udid": UDID, "tunnelState": "connected", "tunnelIPAddress": "fd00::1", "transportType": "wired"}
    no_coredevice(monkeypatch, [info])
    c = new_conn(monkeypatch, IPHONE_MCP_MODE="wifi")
    fake_client.reachable = {"http://[fd00::1]:8100"}
    with pytest.raises(WDAConnectionError, match="iphone_start_agent"):
        asyncio.run(c.get())


def test_get_via_usbmux_skips_devices_that_cannot_forward(isolated_paths, monkeypatch, fake_client):
    mux = [
        SimpleNamespace(serial="BAD", connection_type="USB"),
        SimpleNamespace(serial=UDID, connection_type="Network"),
    ]
    no_coredevice(monkeypatch, [], mux)
    c = new_conn(monkeypatch, IPHONE_MCP_ALLOW_PLAIN_WIFI="1")
    forwarded, stopped = [], []

    async def start_forward(serial, kind):
        if serial == "BAD":
            raise OSError("cannot forward")
        forwarded.append((serial, kind))
        return 4321

    async def stop_forward():
        stopped.append(1)

    monkeypatch.setattr(c, "_start_forward", start_forward)
    monkeypatch.setattr(c, "_stop_forward", stop_forward)
    fake_client.reachable = {"http://127.0.0.1:4321"}
    asyncio.run(c.get())
    assert forwarded == [(UDID, "Network")] and c.transport == "Wi-Fi (usbmux, unencrypted)"

    fake_client.reachable = set()  # forwarding works, but WebDriverAgent does not answer
    c.client = None
    with pytest.raises(WDAConnectionError):
        asyncio.run(c.get())
    assert stopped  # the useless forwarder is torn down


def test_get_falls_back_to_last_wifi_ip_only_when_allowed(isolated_paths, monkeypatch, fake_client):
    no_coredevice(monkeypatch)
    paths.update_device_state(UDID, last_ip="10.0.0.3")
    c = new_conn(monkeypatch, IPHONE_MCP_UDID=UDID, IPHONE_MCP_MODE="wifi", IPHONE_MCP_ALLOW_PLAIN_WIFI="1")
    fake_client.reachable = {"http://10.0.0.3:8100"}
    asyncio.run(c.get())
    assert c.transport == "Wi-Fi (10.0.0.3, unencrypted)"


def test_plain_wifi_routes_are_off_by_default(isolated_paths, monkeypatch, fake_client):
    # Plain HTTP across the network (last known IP, usbmux Wi-Fi sync) must not be used without opt-in.
    no_coredevice(monkeypatch, [], [SimpleNamespace(serial=UDID, connection_type="Network")])
    paths.update_device_state(UDID, last_ip="10.0.0.3")
    c = new_conn(monkeypatch, IPHONE_MCP_UDID=UDID)
    forwarded = []

    async def start_forward(serial, kind):
        forwarded.append((serial, kind))
        return 4321

    monkeypatch.setattr(c, "_start_forward", start_forward)
    fake_client.reachable = {"http://10.0.0.3:8100", "http://127.0.0.1:4321"}
    with pytest.raises(WDAConnectionError, match="IPHONE_MCP_ALLOW_PLAIN_WIFI=1"):
        asyncio.run(c.get())
    assert forwarded == [] and c.client is None


def test_no_plain_wifi_hint_without_a_plain_route(isolated_paths, monkeypatch, fake_client):
    no_coredevice(monkeypatch)
    c = new_conn(monkeypatch, IPHONE_MCP_UDID=UDID)
    with pytest.raises(WDAConnectionError) as e:
        asyncio.run(c.get())
    assert "ALLOW_PLAIN_WIFI" not in str(e.value)


# ---------------------------------------------------------------- recover
def test_recover_disabled_raises_not_connected(isolated_paths, monkeypatch):
    c = new_conn(monkeypatch, IPHONE_MCP_AUTO_RECOVER="off")
    with pytest.raises(WDAConnectionError) as e:
        asyncio.run(c.recover())
    assert str(e.value) == connection.NOT_CONNECTED


def test_recover_restarts_agent(isolated_paths, monkeypatch):
    c = new_conn(monkeypatch)
    old = FakeClient("http://old")
    c.client = old
    timeouts = []

    async def start_wda(timeout=150):
        timeouts.append(timeout)
        return "restarted"

    monkeypatch.setattr(c, "start_wda", start_wda)
    assert asyncio.run(c.recover()) == "restarted"
    assert old.closed and c.client is None and timeouts == [120]


# ---------------------------------------------------------------- start_wda with xcodebuild
class FakeProc:
    launched: list = []
    exit_code: int | None = None  # None = still running
    log_text = ""

    def __init__(self, cmd, stdout=None, **kw):
        FakeProc.launched.append(cmd)
        self.pid = 1000 + len(FakeProc.launched)
        if FakeProc.log_text:
            stdout.write(FakeProc.log_text)
            stdout.flush()
        stdout.close()

    def poll(self):
        return FakeProc.exit_code

    def wait(self, timeout=None):
        raise subprocess.TimeoutExpired("xcodebuild", timeout)


@pytest.fixture
def xcodebuild(isolated_paths, monkeypatch, fast_sleep):
    """A built WebDriverAgent for UDID and a fake xcodebuild."""
    derived = isolated_paths / "dd"
    (derived / "Build" / "Products").mkdir(parents=True)
    (derived / "Build" / "Products" / "WDA.xctestrun").write_text("", encoding="utf-8")
    paths.save_device_setup(UDID, derived_data=str(derived), launcher="xcodebuild")
    FakeProc.launched, FakeProc.exit_code, FakeProc.log_text = [], None, ""
    monkeypatch.setattr(connection.subprocess, "Popen", FakeProc)
    c = new_conn(monkeypatch, IPHONE_MCP_UDID=UDID)
    c.launcher = "xcodebuild"
    return c


def never_connects(c, monkeypatch):
    async def get():
        raise WDAConnectionError("not yet")

    monkeypatch.setattr(c, "get", get)


def test_start_wda_reports_already_running(isolated_paths, monkeypatch):
    c = new_conn(monkeypatch)
    c.transport = "USB (usbmux)"

    async def get():
        return object()

    monkeypatch.setattr(c, "get", get)
    assert asyncio.run(c.start_wda()) == "WebDriverAgent is already running, connected via USB (usbmux)."


def test_start_wda_needs_a_build(isolated_paths, monkeypatch):
    c = new_conn(monkeypatch, IPHONE_MCP_UDID=UDID)
    c.launcher = "xcodebuild"
    never_connects(c, monkeypatch)
    with pytest.raises(WDAError, match="iphone-mcp setup"):
        asyncio.run(c.start_wda())


def test_start_wda_reports_locked_iphone(xcodebuild, monkeypatch):
    FakeProc.log_text = "Waiting ... because the device is locked\n"
    never_connects(xcodebuild, monkeypatch)
    with pytest.raises(WDAError, match="The iPhone is locked"):
        asyncio.run(xcodebuild.start_wda(timeout=5))
    assert len(FakeProc.launched) == 1
    assert FakeProc.launched[0][:3] == ["xcodebuild", "test-without-building", "-xctestrun"]


def test_start_wda_gives_up_after_four_exits(xcodebuild, monkeypatch):
    FakeProc.exit_code = 65
    FakeProc.log_text = "Testing failed: cable\n"
    never_connects(xcodebuild, monkeypatch)
    with pytest.raises(WDAError, match="xcodebuild exited 4 times") as e:
        asyncio.run(xcodebuild.start_wda(timeout=30))
    assert len(FakeProc.launched) == 4
    assert "Testing failed: cable" in str(e.value)


def test_start_wda_keeps_only_the_latest_test_results(xcodebuild, monkeypatch):
    old = paths.wda_run_dir(UDID) / "Logs" / "Test" / "old.xcresult"
    other = paths.wda_run_dir("OTHER-IPHONE") / "Logs"
    old.mkdir(parents=True)
    other.mkdir(parents=True)
    never_connects(xcodebuild, monkeypatch)
    with pytest.raises(WDAError, match="not ready"):
        asyncio.run(xcodebuild.start_wda(timeout=0.05))
    cmd = FakeProc.launched[0]
    assert cmd[cmd.index("-derivedDataPath") + 1] == str(paths.wda_run_dir(UDID))
    assert not old.exists() and other.exists()


@pytest.mark.parametrize("exits", [True, False])
@pytest.mark.parametrize("own", [True, False], ids=["own", "started-by-another-process"])
def test_stop_wda_clears_the_test_results_once_xcodebuild_is_gone(xcodebuild, monkeypatch, own, exits):
    results = paths.wda_run_dir(UDID)
    results.mkdir(parents=True)
    signalled = []
    monkeypatch.setattr(connection.os, "killpg", lambda pid, sig: signalled.append(pid), raising=False)

    def gone():
        return bool(signalled) and exits

    if own:
        xcodebuild._proc = SimpleNamespace(pid=77, poll=lambda: 0 if gone() else None)
    else:
        paths.update_device_state(UDID, wda_pid=77)
        monkeypatch.setattr(paths, "pid_alive", lambda pid: not gone())
        monkeypatch.setattr(paths, "process_name", lambda pid: "xcodebuild")
    assert asyncio.run(xcodebuild.stop_wda()) == "WebDriverAgent stopped."
    assert signalled == [77]
    assert results.exists() is not exits


def test_wda_run_dir_is_always_one_folder_below_its_parent(isolated_paths):
    for udid in (UDID, "..", "../../x", "/etc"):
        assert paths.wda_run_dir(udid).resolve().parent == paths.WDA_RUNS.resolve()


def test_start_wda_times_out(xcodebuild, monkeypatch):
    never_connects(xcodebuild, monkeypatch)
    with pytest.raises(WDAError, match="not ready after 0s"):
        asyncio.run(xcodebuild.start_wda(timeout=0.05))
    assert paths.device_state(UDID)["wda_owner"] == "server"


def test_start_wda_replaces_a_stale_foreign_xcodebuild(xcodebuild, monkeypatch):
    alive = {111}
    monkeypatch.setattr(paths, "pid_alive", lambda pid: pid in alive)
    monkeypatch.setattr(paths, "process_name", lambda pid: "xcodebuild")  # stands in for xcodebuild
    monkeypatch.setattr(connection, "STALE_AFTER", -1)
    paths.update_device_state(UDID, wda_pid=111)
    paths.LOG_DIR.mkdir(parents=True)  # written by the other server that started xcodebuild 111
    paths.wda_log(UDID).write_text("", encoding="utf-8")
    stopped, calls = [], []

    async def stop_wda():
        stopped.append(1)
        alive.discard(111)
        return "stopped"

    async def get():
        calls.append(1)
        if not FakeProc.launched:
            raise WDAConnectionError("not yet")
        return object()

    monkeypatch.setattr(xcodebuild, "stop_wda", stop_wda)
    monkeypatch.setattr(xcodebuild, "get", get)
    assert asyncio.run(xcodebuild.start_wda(timeout=30)).startswith("WebDriverAgent is running")
    assert stopped == [1] and len(FakeProc.launched) == 1
    assert paths.device_state(UDID)["wda_pid"] == 1001  # the new xcodebuild, owned by this server


def test_wda_running_pid_follows_own_process(isolated_paths, monkeypatch):
    c = new_conn(monkeypatch)
    c._proc = SimpleNamespace(pid=77, poll=lambda: None)
    assert c.wda_running_pid() == 77
    c._proc = SimpleNamespace(pid=77, poll=lambda: 0)
    assert c.wda_running_pid() is None


# ---------------------------------------------------------------- start without Xcode
class FakeLauncher:
    instances: list = []
    fail_start: Exception | None = None
    runner_error: BaseException | None = None

    def __init__(self, udid, runner_bundle_id, wifi=False):
        self.udid, self.runner_bundle_id, self.wifi = udid, runner_bundle_id, wifi
        self.url = "http://127.0.0.1:9999"
        self.transport = "USB (tunnel, no Xcode)"
        self.running = True
        self.stopped = False
        FakeLauncher.instances.append(self)

    async def start(self):
        if FakeLauncher.fail_start:
            raise FakeLauncher.fail_start
        return self.url

    @property
    def runner_failed(self):
        return FakeLauncher.runner_error

    async def stop(self):
        self.stopped = True


@pytest.fixture
def launcher(isolated_paths, monkeypatch, fast_sleep):
    FakeLauncher.instances, FakeLauncher.fail_start, FakeLauncher.runner_error = [], None, None
    monkeypatch.setattr(xctest_launcher, "XCTestLauncher", FakeLauncher)
    paths.save_device_setup(UDID, runner_bundle_id="com.example.wda.xctrunner", launcher="pymobiledevice3")
    c = new_conn(monkeypatch, IPHONE_MCP_MODE="wifi")
    c.launcher = "pymobiledevice3"
    return c


def test_start_without_xcode_connects(launcher, monkeypatch):
    calls = []

    async def get():
        calls.append(1)
        if len(calls) < 3:
            raise WDAConnectionError("not yet")
        launcher.transport = "Wi-Fi (tunnel, no Xcode)"
        return object()

    monkeypatch.setattr(launcher, "get", get)
    msg = asyncio.run(launcher.start_wda(timeout=30))
    assert msg == "WebDriverAgent is running (started without Xcode), connected via Wi-Fi (tunnel, no Xcode)."
    (xct,) = FakeLauncher.instances
    assert (xct.udid, xct.runner_bundle_id, xct.wifi) == (UDID, "com.example.wda.xctrunner", True)


def test_start_without_xcode_replaces_a_dead_runner(launcher, monkeypatch):
    old = FakeLauncher(None, None)
    old.running = False
    launcher._xct = old
    monkeypatch.setenv("IPHONE_MCP_RUNNER_BUNDLE_ID", "com.other.xctrunner")

    attempts = []

    async def get_after_first():  # the first get() in start_wda fails, so the launcher path is taken
        attempts.append(1)
        if len(attempts) == 1:
            raise WDAConnectionError("down")
        return object()

    monkeypatch.setattr(launcher, "get", get_after_first)
    asyncio.run(launcher.start_wda(timeout=30))
    assert old.stopped and launcher._xct is FakeLauncher.instances[-1]
    assert launcher._xct.runner_bundle_id == "com.other.xctrunner"


def test_start_without_xcode_hints_at_locked_iphone(launcher, monkeypatch):
    FakeLauncher.fail_start = RuntimeError("Device is locked")
    never_connects(launcher, monkeypatch)
    with pytest.raises(WDAError, match="Is the iPhone unlocked") as e:
        asyncio.run(launcher.start_wda())
    assert "Could not launch WebDriverAgent via pymobiledevice3" in str(e.value)
    assert FakeLauncher.instances[0].stopped and launcher._xct is None


def test_start_without_xcode_reports_runner_crash(launcher, monkeypatch):
    FakeLauncher.runner_error = RuntimeError("UI automation disabled")
    never_connects(launcher, monkeypatch)
    with pytest.raises(WDAError, match="Enable UI Automation"):
        asyncio.run(launcher.start_wda())
    assert launcher._xct is None


def test_start_without_xcode_times_out(launcher, monkeypatch):
    never_connects(launcher, monkeypatch)
    with pytest.raises(WDAError, match="not ready after 0s"):
        asyncio.run(launcher.start_wda(timeout=0.05))


# ---------------------------------------------------------------- stop_wda
def test_stop_wda_without_anything_running(isolated_paths, monkeypatch):
    c = new_conn(monkeypatch)
    assert asyncio.run(c.stop_wda()) == "WebDriverAgent was not running (not started by iphone-mcp)."


def test_stop_wda_stops_runner_started_without_xcode(isolated_paths, monkeypatch):
    c = new_conn(monkeypatch)
    xct = FakeLauncher(None, None)
    c._xct = xct
    client = FakeClient("http://x")
    c.client = client
    assert asyncio.run(c.stop_wda()) == "WebDriverAgent stopped."
    assert xct.stopped and client.closed and c._xct is None and c.client is None


def test_stop_wda_falls_back_to_kill_without_killpg(isolated_paths, monkeypatch, fast_sleep):
    killed = []
    monkeypatch.delattr(connection.os, "killpg", raising=False)
    monkeypatch.setattr(connection.os, "kill", lambda pid, sig: killed.append(pid))
    c = new_conn(monkeypatch, IPHONE_MCP_UDID=UDID)

    c._proc = SimpleNamespace(pid=4321, poll=lambda: None)
    assert asyncio.run(c.stop_wda()) == "WebDriverAgent stopped."
    assert killed == [4321] and c._proc is None
    assert paths.device_state(UDID)["wda_pid"] is None


def test_stop_wda_never_signals_a_reused_pid(isolated_paths, monkeypatch):
    # Regression (security review): after a crash or reboot the stored PID can belong to another program.
    killed = []
    monkeypatch.setattr(connection.os, "killpg", lambda pid, sig: killed.append(pid), raising=False)
    monkeypatch.setattr(connection.os, "kill", lambda pid, sig: killed.append(pid))
    monkeypatch.setattr(paths, "pid_alive", lambda pid: True)
    monkeypatch.setattr(paths, "process_name", lambda pid: "Safari")
    paths.update_device_state(UDID, wda_pid=999)
    c = new_conn(monkeypatch, IPHONE_MCP_UDID=UDID)
    assert c.wda_running_pid() is None
    assert asyncio.run(c.stop_wda()) == "WebDriverAgent was not running (not started by iphone-mcp)."
    assert killed == []


def test_process_name_reads_ps(monkeypatch):
    monkeypatch.setattr(paths.os, "name", "posix")
    seen = []

    def run(cmd, **kw):
        seen.append(cmd)
        return subprocess.CompletedProcess(
            cmd, 0, stdout="/Applications/Xcode.app/Contents/Developer/usr/bin/xcodebuild\n"
        )

    monkeypatch.setattr(paths.subprocess, "run", run)
    assert paths.process_name(42) == "xcodebuild" and seen == [["ps", "-o", "comm=", "-p", "42"]]
    monkeypatch.setattr(paths.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, stdout=""))
    assert paths.process_name(42) is None
    monkeypatch.setattr(paths.os, "name", "nt")
    assert paths.process_name(42) is None


def test_stop_wda_ignores_a_process_that_is_already_gone(isolated_paths, monkeypatch, fast_sleep):
    def gone(pid, sig):
        raise ProcessLookupError(pid)

    monkeypatch.setattr(connection.os, "killpg", gone, raising=False)
    monkeypatch.setattr(connection.os, "kill", gone)
    monkeypatch.setattr(paths, "pid_alive", lambda pid: True)
    monkeypatch.setattr(paths, "process_name", lambda pid: "xcodebuild")  # stands in for xcodebuild
    paths.update_device_state(UDID, wda_pid=999)
    c = new_conn(monkeypatch, IPHONE_MCP_UDID=UDID)
    assert asyncio.run(c.stop_wda()) == "WebDriverAgent stopped."
    assert paths.device_state(UDID)["wda_pid"] is None
