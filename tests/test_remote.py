# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import asyncio
import json
import os
import socket
import threading
import time

import httpx2
import pytest
import uvicorn
from mcp.client.client import Client
from mcp.client.streamable_http import streamable_http_client
from starlette.testclient import TestClient

from iphone_mcp import cli, remote

TOKEN = "test-token-0123456789abcdef"
INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}},
}
ACCEPT = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


@pytest.fixture
def audit(tmp_path):
    return tmp_path / "remote.log"


@pytest.fixture
def client(audit):
    with TestClient(remote.build_app(TOKEN, audit)) as c:
        yield c


def test_missing_token_rejected(client, audit):
    r = client.post("/mcp", json=INIT, headers=ACCEPT)
    assert r.status_code == 401
    assert r.headers["www-authenticate"].startswith("Bearer")
    assert "rejected" in audit.read_text()


def test_wrong_token_rejected(client):
    r = client.post("/mcp", json=INIT, headers={**ACCEPT, "Authorization": "Bearer nope"})
    assert r.status_code == 401
    r = client.post("/mcp", json=INIT, headers={**ACCEPT, "Authorization": f"Basic {TOKEN}"})
    assert r.status_code == 401


def test_right_token_accepted(client):
    r = client.post("/mcp", json=INIT, headers={**ACCEPT, "Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 200
    assert "mcp-session-id" in r.headers


def test_tool_calls_logs_names_only():
    body = json.dumps(
        [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "iphone_type", "arguments": {"text": "secret"}},
            },
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ]
    ).encode()
    assert remote.tool_calls(body) == ["iphone_type"]
    assert remote.tool_calls(b"not json") == []


def test_tool_calls_survives_deeply_nested_json():
    # Regression: json.loads raised RecursionError, which ended the request with an unhandled exception.
    assert remote.tool_calls(b"[" * 200_000) == []


def test_token_generated_once_with_private_mode(tmp_path, monkeypatch):
    monkeypatch.delenv(remote.TOKEN_ENV, raising=False)
    file = tmp_path / "cfg" / "http-token"
    token, created = remote.load_token(file=file)
    assert created and len(token) >= remote.MIN_TOKEN_LENGTH
    if os.name != "nt":
        assert file.stat().st_mode & 0o777 == 0o600
    assert remote.load_token(file=file) == (token, False)
    rotated, created = remote.load_token(new=True, file=file)
    assert created and rotated != token


def test_token_from_env(tmp_path, monkeypatch):
    monkeypatch.setenv(remote.TOKEN_ENV, TOKEN)
    assert remote.load_token(file=tmp_path / "t") == (TOKEN, False)
    monkeypatch.setenv(remote.TOKEN_ENV, "short")
    with pytest.raises(remote.TokenError):
        remote.load_token(file=tmp_path / "t")


def test_is_loopback():
    assert remote.is_loopback("127.0.0.1") and remote.is_loopback("::1") and remote.is_loopback("localhost")
    assert not remote.is_loopback("0.0.0.0")


def test_http_options_need_http_flag():
    with pytest.raises(SystemExit):
        cli.main(["serve", "--port", "9000"])


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_http_server_starts_and_lists_tools(audit):
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(remote.build_app(TOKEN, audit), host="127.0.0.1", port=port, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 15
        while not server.started:
            assert time.monotonic() < deadline, "HTTP server did not start"
            time.sleep(0.05)

        async def list_tools() -> list[str]:
            async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {TOKEN}"}) as http:
                async with Client(streamable_http_client(f"http://127.0.0.1:{port}/mcp", http_client=http)) as c:
                    return [t.name for t in (await c.list_tools()).tools]

        names = asyncio.run(list_tools())
        assert "iphone_tap" in names and "iphone_screenshot" in names
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_tool_call_is_audited_without_arguments(client, audit):
    call = {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": "iphone_type", "arguments": {"text": "pin 1234"}},
    }
    client.post("/mcp", json=call, headers={**ACCEPT, "Authorization": f"Bearer {TOKEN}"})
    log = audit.read_text()
    entry = json.loads(log.splitlines()[-1])
    assert entry["event"] == "tool_call" and entry["tool"] == "iphone_type" and entry["client"] == "testclient"
    assert "1234" not in log


def test_health_check_needs_no_token(client):
    r = client.get("/healthz")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_failed_sign_ins_are_blocked_after_ten(client, audit):
    for _ in range(remote.MAX_FAILED_LOGINS_PER_MINUTE):
        assert client.post("/mcp", json=INIT, headers={**ACCEPT, "Authorization": "Bearer guess"}).status_code == 401
    r = client.post("/mcp", json=INIT, headers={**ACCEPT, "Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 429 and r.headers["retry-after"] == "60"
    assert '"event": "blocked"' in audit.read_text()


def test_rate_limit(audit, monkeypatch):
    monkeypatch.setenv(remote.RATE_LIMIT_ENV, "2")
    with TestClient(remote.build_app(TOKEN, audit)) as c:
        headers = {**ACCEPT, "Authorization": f"Bearer {TOKEN}"}
        assert [c.post("/mcp", json=INIT, headers=headers).status_code for _ in range(3)] == [200, 200, 429]
    assert '"event": "rate_limited"' in audit.read_text()


def test_audit_log_rotates(tmp_path, monkeypatch):
    monkeypatch.setenv(remote.AUDIT_MAX_MB_ENV, "1")
    monkeypatch.setenv(remote.AUDIT_BACKUPS_ENV, "2")
    log = remote.AuditLog(tmp_path / "remote.log")
    log.max_bytes = 300
    for i in range(20):
        log.write("tool_call", {"client": ("1.2.3.4", 1), "path": "/mcp"}, tool=f"t{i}")
    files = sorted(p.name for p in tmp_path.iterdir())
    assert files == ["remote.log", "remote.log.1", "remote.log.2"]
    assert all(json.loads(line)["event"] == "tool_call" for line in (tmp_path / "remote.log").read_text().splitlines())
    if os.name != "nt":
        assert (tmp_path / "remote.log").stat().st_mode & 0o777 == 0o600


def test_failed_sign_ins_through_a_tunnel_only_block_that_client(client):
    stranger = {**ACCEPT, "Authorization": "Bearer guess", "cf-connecting-ip": "203.0.113.9"}
    for _ in range(remote.MAX_FAILED_LOGINS_PER_MINUTE + 1):
        client.post("/mcp", json=INIT, headers=stranger)
    colleague = {**ACCEPT, "Authorization": f"Bearer {TOKEN}", "cf-connecting-ip": "198.51.100.7"}
    assert client.post("/mcp", json=INIT, headers=colleague).status_code == 200
