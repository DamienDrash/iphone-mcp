# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The local forward to WebDriverAgent: pipes both ways, refuses requests not addressed to itself."""

import asyncio

import pytest

from iphone_mcp.forwarder import LocalForwarder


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


async def _talk(forwarder: LocalForwarder, request: bytes, until: bytes | None = None) -> bytes:
    port = await forwarder.start()
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(request.replace(b"{port}", str(port).encode()))
    await writer.drain()
    answer = b""
    while chunk := await asyncio.wait_for(reader.read(200), 5):
        answer += chunk
        if until is not None and answer.endswith(until):
            break
    writer.close()
    return answer


def test_pipes_both_directions_and_stop_closes_the_device_side():
    service = EchoService()

    async def connect():
        return service

    async def go():
        fw = LocalForwarder(connect)
        answer = await _talk(fw, b"get /status HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\nbody", until=b"BODY")
        await fw.stop()
        await fw.stop()  # twice is harmless
        return answer

    answer = asyncio.run(go())
    assert answer.startswith(b"GET /STATUS HTTP/1.1\r\nHOST: 127.0.0.1:") and answer.endswith(b"BODY")
    assert service.closed


@pytest.mark.parametrize("host", [b"localhost", b"LOCALHOST", b"[::1]"])
def test_other_names_for_this_computer_are_accepted(host):
    async def connect():
        return EchoService()

    async def go():
        fw = LocalForwarder(connect)
        answer = await _talk(fw, b"GET / HTTP/1.1\r\nHost: " + host + b":{port}\r\n\r\n", until=b"\r\n\r\n")
        await fw.stop()
        return answer

    assert asyncio.run(go()).startswith(b"GET / HTTP/1.1")


def test_closes_the_client_when_webdriveragent_is_unreachable():
    async def connect():
        raise ConnectionRefusedError("WDA not up")

    async def go():
        fw = LocalForwarder(connect)
        answer = await _talk(fw, b"GET /status HTTP/1.1\r\nHost: localhost:{port}\r\n\r\n")
        await fw.stop()
        return answer

    assert asyncio.run(go()) == b""


@pytest.mark.parametrize(
    "request_head",
    [
        b"GET /status HTTP/1.1\r\nHost: attacker.example:{port}\r\n\r\n",  # DNS rebinding
        b"GET /status HTTP/1.1\r\nHost: 127.0.0.1:1\r\n\r\n",  # another port
        b"GET /status HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n",  # no port
        b"GET /status HTTP/1.1\r\n\r\n",  # no Host at all
        b"GET /status HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nHost: evil\r\n\r\n",  # two Hosts
        b"GET /status HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n",  # header block never ends
    ],
)
def test_refuses_requests_not_addressed_to_itself(request_head, monkeypatch):
    monkeypatch.setattr("iphone_mcp.forwarder.HEAD_TIMEOUT", 0.2)
    reached = []

    async def connect():
        reached.append(True)
        return EchoService()

    async def go():
        fw = LocalForwarder(connect)
        answer = await _talk(fw, request_head)
        await fw.stop()
        return answer

    assert asyncio.run(go()).startswith(b"HTTP/1.1 421") and reached == []


def test_stop_ends_open_connections():
    async def connect():
        return EchoService()

    async def go():
        fw = LocalForwarder(connect)
        port = await fw.start()
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
        await writer.drain()
        await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
        await asyncio.wait_for(fw.stop(), 5)  # does not hang on the open connection
        rest = await asyncio.wait_for(reader.read(), 5)
        writer.close()
        return rest

    assert asyncio.run(go()) == b""
