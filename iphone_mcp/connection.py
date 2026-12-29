# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Finding and keeping a connection to WebDriverAgent on the iPhone.

Order of attempts:
1. IPHONE_MCP_WDA_URL (fixed address, works on any OS)
2. Xcode's CoreDevice tunnel (macOS; same address over cable *and* Wi-Fi; encrypted)
3. usbmux port forwarding over USB
4. Only with IPHONE_MCP_ALLOW_PLAIN_WIFI=1: usbmux over Wi-Fi sync and the iPhone's last known Wi-Fi IP.
   Both talk plain, unencrypted HTTP to WebDriverAgent across the local network, so they are off by default.
"""

from __future__ import annotations

import asyncio
import glob
import json
import os
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import paths
from .forwarder import LocalForwarder
from .wda import WDAClient, WDAConnectionError, WDAError

if TYPE_CHECKING:
    from .xctest_launcher import XCTestLauncher

WDA_PORT = 8100
KEEP_AWAKE_INTERVAL = 10  # seconds; iOS Auto-Lock is at least 30 s
STALE_AFTER = 60  # seconds an xcodebuild started by another process may take before it is replaced
NOT_CONNECTED = (
    "No connection to WebDriverAgent on the iPhone. Call iphone_start_agent first "
    "(iPhone on USB or on the same Wi-Fi as this computer, unlocked)."
)
PLAIN_WIFI_ENV = "IPHONE_MCP_ALLOW_PLAIN_WIFI"
PLAIN_WIFI_HINT = (
    " An unencrypted Wi-Fi route to this iPhone is known but switched off; set "
    f"{PLAIN_WIFI_ENV}=1 to allow it on a network you trust."
)


def url_host(ip: str) -> str:
    return f"[{ip}]" if ":" in ip else ip


async def coredevice_devices() -> list[dict]:
    """Physical iOS devices known to Xcode (`xcrun devicectl list devices`). Empty off macOS."""
    if not paths.IS_MAC or not shutil.which("xcrun"):
        return []
    with tempfile.NamedTemporaryFile(suffix=".json") as tmp:
        try:
            proc = await asyncio.create_subprocess_exec(
                "xcrun",
                "devicectl",
                "list",
                "devices",
                "--json-output",
                tmp.name,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.wait_for(proc.wait(), 30)
            data = json.loads(Path(tmp.name).read_text())
        except Exception:
            return []
    result = []
    for dev in data.get("result", {}).get("devices", []):
        hw = dev.get("hardwareProperties", {})
        if hw.get("platform") != "iOS" or hw.get("reality") != "physical":
            continue
        dp = dev.get("deviceProperties") or {}
        props = dict(dev.get("connectionProperties") or {})
        props.update(
            udid=hw.get("udid"),
            name=dp.get("name"),
            model=hw.get("marketingName"),
            os=dp.get("osVersionNumber"),
            developerMode=dp.get("developerModeStatus"),
        )
        result.append(props)
    return result


async def usbmux_devices_all() -> list:
    """Every iPhone usbmux sees (cable or Wi-Fi sync), USB first. Empty without pymobiledevice3/usbmuxd."""
    try:
        from pymobiledevice3 import usbmux

        devices = await usbmux.list_devices()
    except Exception:
        return []
    return sorted(devices, key=lambda d: 0 if d.connection_type == "USB" else 1)


async def usbmux_connect(serial: str, connection_type: str, port: int) -> Any:
    """A connection to a TCP port on the iPhone through usbmux (cable or Wi-Fi sync)."""
    from pymobiledevice3 import usbmux
    from pymobiledevice3.service_connection import ServiceConnection

    device = await usbmux.select_device(serial, connection_type=connection_type)
    if device is None:
        raise ConnectionError(f"iPhone {serial} is not connected over {connection_type}")
    sock = await device.connect(port)
    return await ServiceConnection.from_socket(sock, mux_device=device)


class Connection:
    """Holds exactly one live connection to WebDriverAgent."""

    def __init__(self) -> None:
        self.mode = os.environ.get("IPHONE_MCP_MODE", "auto").lower()  # auto | usb | wifi
        env_udid = os.environ.get("IPHONE_MCP_UDID")
        self.udid_source = "IPHONE_MCP_UDID" if env_udid else "setup default"
        self.udid = env_udid or paths.load(paths.WDA_FILE).get("udid")
        self.manual_url = os.environ.get("IPHONE_MCP_WDA_URL")
        self.client: WDAClient | None = None
        self.transport: str = "-"
        self._forwarder: LocalForwarder | None = None  # usbmux route, see forwarder.py
        self._lock = asyncio.Lock()
        self._proc: subprocess.Popen | None = None
        self.owner = "server"  # who starts WebDriverAgent: "server" (stopped with the last server) or "cli"
        cfg = paths.wda_config(self.udid)
        default_launcher = (
            "xcodebuild" if paths.IS_MAC and cfg.get("launcher", "xcodebuild") == "xcodebuild" else "pymobiledevice3"
        )
        self.launcher = os.environ.get("IPHONE_MCP_LAUNCHER", default_launcher).lower()
        self._xct: XCTestLauncher | None = None  # set when WebDriverAgent was started without Xcode
        self.keep_awake = os.environ.get("IPHONE_MCP_KEEP_AWAKE", "1").lower() not in ("0", "false", "no", "off")
        self.auto_recover = os.environ.get("IPHONE_MCP_AUTO_RECOVER", "1").lower() not in ("0", "false", "no", "off")
        # Plain HTTP to WebDriverAgent across the network (usbmux Wi-Fi sync, last known IP): opt-in only.
        self.allow_plain_wifi = os.environ.get(PLAIN_WIFI_ENV, "0").lower() in ("1", "true", "yes", "on")
        self._keep_awake_task: asyncio.Task | None = None

    def owns_running_agent(self) -> bool:
        """True while this process has a WebDriverAgent of its own running (xcodebuild or a runner)."""
        return (self._proc is not None and self._proc.poll() is None) or self._xct is not None

    async def select(self, udid: str) -> None:
        """Control another iPhone from now on. The caller checks that this is allowed (see iphone_select_device)."""
        async with self._lock:
            if self.client is not None:
                await self.client.close()
                self.client = None
            await self._stop_forward()
            self.transport = "-"
            self.udid, self.udid_source = udid, "iphone_select_device"
            cfg = paths.wda_config(udid)
            default_launcher = (
                "xcodebuild"
                if paths.IS_MAC and cfg.get("launcher", "xcodebuild") == "xcodebuild"
                else "pymobiledevice3"
            )
            self.launcher = os.environ.get("IPHONE_MCP_LAUNCHER", default_launcher).lower()

    # ---------- discovery ----------
    async def coredevice_info(self) -> dict | None:
        for dev in await coredevice_devices():
            if not self.udid or dev["udid"] == self.udid:
                return dev
        return None

    async def usbmux_devices(self) -> list:
        devices = await usbmux_devices_all()
        return [d for d in devices if d.serial == self.udid] if self.udid else devices

    async def _start_forward(self, serial: str, connection_type: str) -> int:
        """Forward a random local port to WebDriverAgent over usbmux; only requests addressed to it pass."""
        await self._stop_forward()

        async def connect() -> Any:
            return await usbmux_connect(serial, connection_type, WDA_PORT)

        self._forwarder = LocalForwarder(connect)
        return await self._forwarder.start()

    async def _stop_forward(self) -> None:
        forwarder, self._forwarder = self._forwarder, None
        if forwarder is not None:
            await forwarder.stop()

    async def _try(self, url: str, transport: str) -> WDAClient | None:
        client = WDAClient(url, timeout=30)
        try:
            st = await asyncio.wait_for(client.status(), 4)
        except (TimeoutError, WDAError):
            await client.close()
            return None
        ip = (st.get("ios") or {}).get("ip") if isinstance(st, dict) else None
        if ip:
            paths.update_device_state(self.udid, last_ip=ip)
        if self.client is not None and self.client is not client:
            await self.client.close()
        self.client, self.transport = client, transport
        self._ensure_keep_awake()
        return client

    # ---------- keep the screen awake ----------
    def _ensure_keep_awake(self) -> None:
        if self.keep_awake and (self._keep_awake_task is None or self._keep_awake_task.done()):
            self._keep_awake_task = asyncio.get_running_loop().create_task(self._keep_awake_loop())

    async def _keep_awake_loop(self) -> None:
        """Reset the iPhone's idle timer while this server is connected.

        A 1 ms touch just outside the screen counts as user activity for iOS but hits no UI
        (verified: unlike a status-bar tap it does not even scroll to top). Skipped while locked.
        """
        while self.keep_awake:
            await asyncio.sleep(KEEP_AWAKE_INTERVAL)
            client = self.client
            if client is None:
                continue
            try:
                if not await client.is_locked():
                    await client.tap(-5, -5, hold_ms=1)
            except Exception:  # noqa: BLE001 - connection hiccups are handled by get()
                pass

    def set_keep_awake(self, enabled: bool) -> None:
        self.keep_awake = enabled
        if enabled:
            if self.client is not None:
                self._ensure_keep_awake()
        elif self._keep_awake_task is not None:
            self._keep_awake_task.cancel()
            self._keep_awake_task = None

    # ---------- public ----------
    async def get(self) -> WDAClient:
        async with self._lock:
            if self.client is not None:
                try:
                    await asyncio.wait_for(self.client.status(), 4)
                    return self.client
                except (TimeoutError, WDAError):
                    await self.client.close()
                    self.client = None
                    await self._stop_forward()

            if self.manual_url:
                if c := await self._try(self.manual_url, f"fixed URL ({self.manual_url})"):
                    return c

            if self._xct is not None and self._xct.url:
                if c := await self._try(self._xct.url, self._xct.transport):
                    return c

            info = await self.coredevice_info()
            if info and info.get("tunnelState") == "connected" and info.get("tunnelIPAddress"):
                kind = "USB" if info.get("transportType") == "wired" else "Wi-Fi"
                allowed = self.mode == "auto" or (self.mode == "usb") == (kind == "USB")
                url = f"http://{url_host(info['tunnelIPAddress'])}:{WDA_PORT}"
                if allowed and (c := await self._try(url, f"{kind} (Xcode tunnel)")):
                    return c

            skipped_plain = False
            if self.mode in ("auto", "usb"):
                for dev in await self.usbmux_devices():
                    if dev.connection_type != "USB" and not self.allow_plain_wifi:
                        skipped_plain = True
                        continue
                    try:
                        port = await self._start_forward(dev.serial, dev.connection_type)
                    except Exception:
                        continue
                    label = "USB (usbmux)" if dev.connection_type == "USB" else "Wi-Fi (usbmux, unencrypted)"
                    if c := await self._try(f"http://127.0.0.1:{port}", label):
                        return c
                    await self._stop_forward()

            if self.mode in ("auto", "wifi"):
                ip = paths.device_state(self.udid).get("last_ip")
                if ip and not self.allow_plain_wifi:
                    skipped_plain = True
                elif ip:
                    if c := await self._try(f"http://{url_host(ip)}:{WDA_PORT}", f"Wi-Fi ({ip}, unencrypted)"):
                        return c

            raise WDAConnectionError(NOT_CONNECTED + (PLAIN_WIFI_HINT if skipped_plain else ""))

    async def recover(self) -> str:
        """(Re)start WebDriverAgent after it became unreachable. Raises WDAError with the reason if it can't."""
        if not self.auto_recover:
            raise WDAConnectionError(NOT_CONNECTED)
        if self.client is not None:
            await self.client.close()
            self.client = None
        await self._stop_forward()
        return await self.start_wda(timeout=120)

    # ---------- WebDriverAgent process (macOS only) ----------
    def wda_running_pid(self) -> int | None:
        if self._proc is not None:
            return self._proc.pid if self._proc.poll() is None else None
        # Only this iPhone's xcodebuild: a server for another iPhone must never wait for or replace it. The
        # PID comes from the state file, so it must still be an xcodebuild – never signal a reused number.
        pid = paths.device_state(self.udid).get("wda_pid")
        if not pid or not paths.pid_alive(pid):
            return None
        name = paths.process_name(pid)  # None on Windows, where xcodebuild does not exist anyway
        return pid if name == "xcodebuild" or (name is None and os.name == "nt") else None

    async def start_wda(self, timeout: float = 150) -> str:
        try:
            await self.get()
            return f"WebDriverAgent is already running, connected via {self.transport}."
        except WDAError:
            pass

        if self.launcher != "xcodebuild":
            return await self._start_without_xcode(timeout)
        cfg = paths.wda_config(self.udid)
        udid = self.udid or cfg.get("udid")
        wda_log = paths.wda_log(udid)
        runs = sorted(glob.glob(os.path.join(cfg.get("derived_data") or "", "Build/Products/*.xctestrun")))
        if not runs or not udid:
            raise WDAError("WebDriverAgent is not built yet. Run once in a terminal: iphone-mcp setup")

        # An xcodebuild started by another iphone-mcp process (e.g. a second agent window) may still be
        # bringing WebDriverAgent up: wait for it instead of killing it. Only if it stays unreachable for
        # STALE_AFTER seconds is it treated as a leftover and replaced.
        foreign = self.wda_running_pid() if self._proc is None else None

        def launch() -> None:
            log = open(wda_log, "a")
            paths.clear_wda_run(udid)
            self._proc = subprocess.Popen(
                [
                    "xcodebuild",
                    "test-without-building",
                    "-xctestrun",
                    runs[-1],
                    "-destination",
                    f"id={udid}",
                    "-derivedDataPath",
                    str(paths.wda_run_dir(udid)),
                ],
                stdout=log,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
            paths.update_device_state(self.udid, wda_pid=self._proc.pid, wda_owner=self.owner)

        if not self.wda_running_pid():  # an xcodebuild of ours may still be waiting, e.g. for an unlock
            paths.LOG_DIR.mkdir(parents=True, exist_ok=True)
            wda_log.write_text("")
            launch()
        attempts = 1
        loop = asyncio.get_running_loop()
        started = loop.time()
        deadline = started + timeout
        while loop.time() < deadline:
            try:
                await self.get()
                return f"WebDriverAgent is running, connected via {self.transport}."
            except WDAError:
                if foreign and loop.time() - started > STALE_AFTER and self.wda_running_pid() == foreign:
                    await self.stop_wda()  # leftover that never came up
                    foreign = None
                    launch()
                    continue
                log = wda_log.read_text(errors="ignore")
                if log.rfind("because the device is locked") > log.rfind("ServerURLHere"):
                    # xcodebuild keeps waiting and continues by itself once the iPhone is unlocked
                    raise WDAError(
                        "The iPhone is locked, so Xcode cannot start WebDriverAgent. Ask the user to unlock it "
                        "(passcode / Face ID), then call iphone_start_agent again."
                    ) from None
                if not self.wda_running_pid():
                    # e.g. the cable flaked or the Wi-Fi tunnel was still coming up: retry
                    if attempts >= 4:
                        tail = wda_log.read_text(errors="ignore")[-1500:]
                        raise WDAError(f"xcodebuild exited {attempts} times. End of {wda_log}:\n{tail}") from None
                    attempts += 1
                    await asyncio.sleep(3)
                    launch()
                await asyncio.sleep(3)
        raise WDAError(f"WebDriverAgent not ready after {timeout:.0f}s. Log: {wda_log}")

    async def _start_without_xcode(self, timeout: float) -> str:
        """Launch through pymobiledevice3 (no Xcode; works on Linux and Windows too)."""
        from .xctest_launcher import XCTestLauncher

        cfg = paths.wda_config(self.udid)
        if self._xct is None or not self._xct.running:
            if self._xct is not None:
                await self._xct.stop()
            self._xct = XCTestLauncher(
                udid=self.udid or cfg.get("udid"),
                runner_bundle_id=os.environ.get("IPHONE_MCP_RUNNER_BUNDLE_ID") or cfg.get("runner_bundle_id"),
                wifi=self.mode == "wifi",
            )
            try:
                await asyncio.wait_for(self._xct.start(), 60)
            except Exception as e:  # noqa: BLE001
                await self._xct.stop()
                self._xct = None
                hint = " Is the iPhone unlocked?" if "lock" in str(e).lower() else ""
                raise WDAError(f"Could not launch WebDriverAgent via pymobiledevice3: {e!r}.{hint}") from None
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while loop.time() < deadline:
            if (err := self._xct.runner_failed) is not None:
                await self._xct.stop()
                self._xct = None
                raise WDAError(
                    f"WebDriverAgent runner stopped: {err!r}. Unlock the iPhone and check that "
                    "Settings → Developer → Enable UI Automation is on."
                )
            try:
                await self.get()
                return f"WebDriverAgent is running (started without Xcode), connected via {self.transport}."
            except WDAError:
                await asyncio.sleep(2)
        raise WDAError(f"WebDriverAgent not ready after {timeout:.0f}s.")

    async def stop_wda(self) -> str:
        pid = self.wda_running_pid()
        if self.client is not None:
            await self.client.close()
            self.client = None
        await self._stop_forward()
        if self._xct is not None:
            await self._xct.stop()
            self._xct = None
            if not pid:
                return "WebDriverAgent stopped."
        if not pid:
            return "WebDriverAgent was not running (not started by iphone-mcp)."
        killpg = getattr(os, "killpg", None)  # not on Windows
        try:
            if killpg is not None:
                killpg(pid, signal.SIGTERM)  # xcodebuild runs in its own session: stop it with its children
            else:
                os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
        for _ in range(25):  # up to 5 s, also for an xcodebuild that another iphone-mcp process started
            if self.wda_running_pid() is None:
                if udid := self.udid or paths.wda_config(self.udid).get("udid"):
                    paths.clear_wda_run(udid)
                break
            await asyncio.sleep(0.2)  # still writing; if it takes longer, the next start clears the results
        self._proc = None
        paths.update_device_state(self.udid, wda_pid=None)
        return "WebDriverAgent stopped."
