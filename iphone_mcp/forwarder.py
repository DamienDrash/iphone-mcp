# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Local port forward to WebDriverAgent that only serves requests addressed to itself.

WebDriverAgent has no authentication, and whoever reaches its port controls the iPhone. The forward listens
on 127.0.0.1 at a random port, and before a connection is passed on, its first request must carry
``Host: 127.0.0.1:<port>`` (or ``localhost`` / ``[::1]``). A web page that reaches the port through DNS
rebinding sends its own host name and gets ``421 Misdirected Request``: browsers cannot set ``Host``, and they
never reuse a connection across host names, so checking the first request of each connection is enough.

The device side is anything with async ``sendall``, ``recv_any`` and ``close`` (pymobiledevice3's
``ServiceConnection``): a service connection through a tunnel, or a usbmux connection.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from typing import Any

log = logging.getLogger(__name__)

MISDIRECTED = b"HTTP/1.1 421 Misdirected Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
HEAD_TIMEOUT = 10  # seconds for the first request's header block
LOCAL_HOSTS = ("127.0.0.1", "localhost", "[::1]")

Connect = Callable[[], Awaitable[Any]]


async def request_head(reader: asyncio.StreamReader, port: int) -> bytes | None:
    """The first request's header block, if it has exactly one Host and that Host is this forward."""
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), HEAD_TIMEOUT)
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, TimeoutError, ConnectionError):
        return None
    hosts = [
        line.split(b":", 1)[1].strip().lower() for line in head.split(b"\r\n")[1:] if line.lower().startswith(b"host:")
    ]
    allowed = {f"{h}:{port}".encode() for h in LOCAL_HOSTS}
    return head if len(hosts) == 1 and hosts[0] in allowed else None


class LocalForwarder:
    def __init__(self, connect: Connect) -> None:
        self.connect = connect
        self.port = 0
        self._server: asyncio.base_events.Server | None = None
        self._handlers: set[asyncio.Task] = set()

    async def start(self) -> int:
        """Listen on 127.0.0.1 at a random free port; returns the port."""
        self._server = await asyncio.start_server(self._accept, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]
        return self.port

    async def stop(self) -> None:
        server, self._server = self._server, None
        if server is None:
            return
        server.close()
        # End open connections first: since Python 3.12.1 wait_closed() waits for every accepted connection.
        handlers = list(self._handlers)
        for task in handlers:
            task.cancel()
        if handlers:
            await asyncio.gather(*handlers, return_exceptions=True)
        with contextlib.suppress(Exception):
            await asyncio.wait_for(server.wait_closed(), 5)

    async def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        if task is not None:
            self._handlers.add(task)
        try:
            await self.handle(reader, writer)
        finally:
            if task is not None:
                self._handlers.discard(task)

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        port = writer.get_extra_info("sockname")[1]
        head = await request_head(reader, port)
        if head is None:
            with contextlib.suppress(Exception):
                writer.write(MISDIRECTED)
                await writer.drain()
                writer.close()
            return
        try:
            remote = await self.connect()
        except Exception as e:  # noqa: BLE001
            log.debug("cannot reach WebDriverAgent: %r", e)
            writer.close()
            return
        try:
            await remote.sendall(head)
            tasks = [
                asyncio.create_task(_local_to_remote(reader, remote)),
                asyncio.create_task(_remote_to_local(remote, writer)),
            ]
            try:
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for t in tasks:
                    t.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
        except Exception as e:  # noqa: BLE001
            log.debug("forwarded connection ended: %r", e)
        finally:
            with contextlib.suppress(Exception):
                await remote.close()
            with contextlib.suppress(Exception):
                writer.close()


async def _local_to_remote(reader: asyncio.StreamReader, remote: Any) -> None:
    while data := await reader.read(65536):
        await remote.sendall(data)


async def _remote_to_local(remote: Any, writer: asyncio.StreamWriter) -> None:
    while data := await remote.recv_any(65536):
        writer.write(data)
        await writer.drain()
