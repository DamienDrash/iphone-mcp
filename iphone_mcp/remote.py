# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Remote mode: serve the MCP server over Streamable HTTP, guarded by a bearer token or company sign-in (OAuth).

For support-style remote control: the computer next to the iPhone runs `iphone-mcp serve --http`, and an
agent elsewhere connects to it through a private network (Tailscale) or a tunnel (Cloudflare Tunnel).
WebDriverAgent itself (port 8100 on the iPhone) has no authentication and is never exposed: only this
server talks to it.
"""

from __future__ import annotations

import hmac
import ipaddress
import json
import logging
import os
import secrets
import sys
import time
from collections import deque
from collections.abc import Awaitable, Callable, MutableMapping
from datetime import datetime
from pathlib import Path
from typing import Any

from mcp.server.auth.provider import TokenVerifier
from mcp.server.auth.routes import build_resource_metadata_url
from pydantic import AnyHttpUrl

from . import paths
from .oauth import OAuthConfig

TOKEN_ENV = "IPHONE_MCP_TOKEN"
TOKEN_FILE = paths.CONFIG_DIR / "http-token"
AUDIT_LOG = paths.LOG_DIR / "remote.log"
MIN_TOKEN_LENGTH = 16
MAX_BODY = 4 * 1024 * 1024  # a tools/call request is tiny; bigger requests are refused (413), never passed on unlogged
HEALTH_PATH = "/healthz"
# The header a tunnel in front sets with the real client, trusted only when chosen and only from loopback:
# Tailscale Serve and Cloudflare Tunnel pass on headers the client sends itself, so the other one is forgeable.
TRUSTED_PROXY_ENV = "IPHONE_MCP_TRUSTED_PROXY"
PROXY_HEADERS = {"tailscale": b"tailscale-user-login", "cloudflare": b"cf-connecting-ip"}
MAX_TOOL_NAME = 64  # longer names are cut in the audit log
MAX_LOGGED_STEPS = 50  # tools listed per iphone_batch call
MAX_LOGGED_CALLS = 20  # per request; a bigger JSON-RPC batch is logged as one summary line
MAX_KEYS = 10_000  # rate-limit keys kept in memory; beyond that new keys share one bucket
RATE_LIMIT_ENV = "IPHONE_MCP_RATE_LIMIT"  # requests per minute and person (OAuth) or client address
DEFAULT_RATE_LIMIT = 300
MAX_FAILED_LOGINS_PER_MINUTE = 10  # per address, against guessing the token
AUDIT_MAX_MB_ENV = "IPHONE_MCP_AUDIT_MAX_MB"
AUDIT_BACKUPS_ENV = "IPHONE_MCP_AUDIT_BACKUPS"

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]


class TokenError(Exception):
    pass


def load_token(new: bool = False, file: Path | None = None) -> tuple[str, bool]:
    """The bearer token clients must send. Returns (token, freshly_created).

    IPHONE_MCP_TOKEN wins; otherwise the token stored in the config dir (mode 0600) is used, and one is
    generated on first use or with `new=True` (rotating it locks out everyone who had the old one)."""
    file = file or TOKEN_FILE
    env = os.environ.get(TOKEN_ENV, "").strip()
    if env:
        if len(env) < MIN_TOKEN_LENGTH:
            raise TokenError(f"{TOKEN_ENV} is too short: use at least {MIN_TOKEN_LENGTH} random characters")
        return env, False
    if not new:
        try:
            stored = file.read_text().strip()
            if len(stored) >= MIN_TOKEN_LENGTH:
                return stored, False
        except OSError:
            pass
    token = secrets.token_urlsafe(32)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.unlink(missing_ok=True)
    fd = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(token + "\n")
    return token, True


def _header(scope: Scope, name: bytes) -> str:
    for key, value in scope.get("headers", []):
        if key.lower() == name:
            return value.decode("latin-1")
    return ""


def proxy_header(name: str | None = None) -> bytes | None:
    """The trusted tunnel header from IPHONE_MCP_TRUSTED_PROXY (tailscale, cloudflare or none)."""
    name = (name if name is not None else os.environ.get(TRUSTED_PROXY_ENV, "none")).strip().lower()
    if name in ("", "none", "off", "0"):
        return None
    if name not in PROXY_HEADERS:
        raise ValueError(f"{TRUSTED_PROXY_ENV} must be one of {', '.join(PROXY_HEADERS)} or none, got {name!r}")
    return PROXY_HEADERS[name]


def client_address(scope: Scope, trusted: bytes | None = None) -> str:
    """The peer address, plus the real client the trusted tunnel reports (only for loopback peers)."""
    peer = str((scope.get("client") or ("?", 0))[0])
    if trusted and is_loopback(peer) and (value := _header(scope, trusted).split(",")[0].strip()):
        return f"{peer} ({trusted.decode()}: {value[:200]})"
    return peer


def call_details(body: bytes) -> list[tuple[str, list[str]]]:
    """Tools called in a JSON-RPC request body (single message or batch), each with the tools of its steps
    when it is iphone_batch. Other arguments are ignored."""
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):  # not JSON, or nested too deeply (found by fuzzing)
        return []
    messages = data if isinstance(data, list) else [data]
    calls = []
    for m in messages:
        if isinstance(m, dict) and m.get("method") == "tools/call":
            params = m.get("params")
            name = params.get("name") if isinstance(params, dict) else None
            steps: list[str] = []
            if name == "iphone_batch" and isinstance(params, dict):
                args = params.get("arguments")
                raw = args.get("steps") if isinstance(args, dict) else None
                if isinstance(raw, list):
                    steps = [
                        str(st.get("tool") or "?") if isinstance(st, dict) else "?" for st in raw[:MAX_LOGGED_STEPS]
                    ]
                    if len(raw) > MAX_LOGGED_STEPS:  # the server refuses more than 50 steps anyway
                        steps.append(f"(+{len(raw) - MAX_LOGGED_STEPS} more)")
            calls.append((str(name) if name else "?", steps))
    return calls


def tool_calls(body: bytes) -> list[str]:
    """Names of the tools called in a JSON-RPC request body (single message or batch). Arguments are ignored."""
    return [name for name, _ in call_details(body)]


class AuditLog:
    """One JSON object per line (time, event, tool, user, client – never arguments, so no typed text and no
    screenshots), rotated by size so it can be shipped to a SIEM without filling the disk."""

    def __init__(self, file: Path, trusted: bytes | None = None) -> None:
        self.file = file
        self.trusted = trusted
        self.max_bytes = max(1, _int_env(AUDIT_MAX_MB_ENV, 10)) * 1024 * 1024
        self.backups = max(1, _int_env(AUDIT_BACKUPS_ENV, 5))

    def write(self, event: str, scope: Scope, **fields: Any) -> bool:
        """Append one record; False if it could not be written."""
        record = {
            "ts": datetime.now().astimezone().isoformat(timespec="milliseconds"),
            "event": event,
            **{k: v for k, v in fields.items() if v is not None},
            "client": client_address(scope, self.trusted),
            "path": scope.get("path"),
        }
        line = json.dumps(record, ensure_ascii=False) + "\n"
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            if self.file.exists() and self.file.stat().st_size + len(line) > self.max_bytes:
                self._rotate()
            fd = os.open(self.file, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as f:
                f.write(line)
        except OSError:
            return False
        return True

    def _rotate(self) -> None:
        for i in range(self.backups - 1, 0, -1):
            older = self.file.with_name(f"{self.file.name}.{i}")
            if older.exists():
                older.replace(self.file.with_name(f"{self.file.name}.{i + 1}"))
        self.file.replace(self.file.with_name(f"{self.file.name}.1"))


class RateLimiter:
    """Sliding one-minute window per key (a person, a token or an address)."""

    def __init__(self, per_minute: int) -> None:
        self.per_minute = per_minute
        self.hits: dict[str, deque[float]] = {}

    @staticmethod
    def _trim(window: deque[float], now: float) -> deque[float]:
        while window and window[0] <= now - 60:
            window.popleft()
        return window

    def full(self, key: str) -> bool:
        """Only looks: never creates an entry, so checking cannot fill the memory."""
        if self.per_minute <= 0:
            return False
        window = self.hits.get(key) if key in self.hits or len(self.hits) < MAX_KEYS else self.hits.get("*")
        return window is not None and len(self._trim(window, time.monotonic())) >= self.per_minute

    def allow(self, key: str) -> bool:
        if self.per_minute <= 0:
            return True
        now = time.monotonic()
        if key not in self.hits and len(self.hits) >= MAX_KEYS:
            self.hits = {k: v for k, v in self.hits.items() if self._trim(v, now)}  # forget idle keys
            if len(self.hits) >= MAX_KEYS:
                key = "*"  # too many distinct clients: the newcomers share one bucket
        window = self._trim(self.hits.setdefault(key, deque()), now)
        if len(window) >= self.per_minute:
            return False
        window.append(now)
        return True


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "").strip() or default)
    except ValueError:
        return default


class Gate:
    """ASGI wrapper in front of the MCP app: health check, sign-in (shared token or company OAuth), rate
    limits and the audit log."""

    def __init__(
        self,
        app: ASGIApp,
        log_file: Path,
        *,
        token: str | None = None,
        verifier: TokenVerifier | None = None,
        oauth: OAuthConfig | None = None,
        known_tools: set[str] | None = None,
        trusted_proxy: bytes | None = None,
    ) -> None:
        if (token is None) == (verifier is None):
            raise ValueError("give either a token or an OAuth verifier")
        self.app = app
        self.token = token.encode() if token else None
        self.verifier = verifier
        self.oauth = oauth
        self.known_tools = known_tools
        self.trusted = trusted_proxy
        self.audit_log = AuditLog(log_file, trusted_proxy)
        self.limit = RateLimiter(_int_env(RATE_LIMIT_ENV, DEFAULT_RATE_LIMIT))
        self.failures = RateLimiter(MAX_FAILED_LOGINS_PER_MINUTE)

    def audit(self, event: str, scope: Scope, **fields: Any) -> bool:
        return self.audit_log.write(event, scope, **fields)

    def client_key(self, scope: Scope) -> str:
        """Key for the failed sign-in block: the peer, and behind the trusted tunnel the client it reports.
        Behind a tunnel every request comes from 127.0.0.1, so without it one stranger's guesses would lock
        everyone out; a header from any other source can be forged and is ignored."""
        peer = str((scope.get("client") or ("?", 0))[0])
        if self.trusted and is_loopback(peer) and (value := _header(scope, self.trusted).strip()):
            return f"{peer}|{value[:200]}"
        return peer

    async def identify(self, scope: Scope) -> tuple[str | None, str, str]:
        """(who, error, key): the signed-in person or token holder (None with the reason) and the stable key
        for the rate limit (issuer and subject with OAuth – display names can change)."""
        scheme, _, given = _header(scope, b"authorization").partition(" ")
        given = given.strip()
        if scheme.lower() != "bearer" or not given:
            return None, "missing bearer token", ""
        if self.token is not None:
            ok = hmac.compare_digest(given.encode(), self.token)
            return ("token", "", "") if ok else (None, "wrong token", "")
        assert self.verifier is not None
        access = await self.verifier.verify_token(given)
        if access is None:
            return None, "invalid or expired token", ""
        missing = [s for s in (self.oauth.scopes if self.oauth else ()) if s not in access.scopes]
        if missing:
            return None, f"missing scope {' '.join(missing)}", ""
        claims = access.claims or {}
        who = str(claims.get("name") or access.subject or access.client_id)
        return who, "", f"{claims.get('iss')}|{access.subject or access.client_id}"

    async def respond(
        self, send: Send, status: int, payload: dict, headers: tuple[tuple[bytes, bytes], ...] = ()
    ) -> None:
        body = json.dumps(payload).encode()
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                    (b"cache-control", b"no-store"),
                    *headers,
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})

    def challenge(self, error: str) -> tuple[tuple[bytes, bytes], ...]:
        if self.oauth:
            metadata = build_resource_metadata_url(AnyHttpUrl(self.oauth.public_url))
            value = f'Bearer error="invalid_token", error_description="{error}", resource_metadata="{metadata}"'
        else:
            value = 'Bearer realm="iphone-mcp"'
        return ((b"www-authenticate", value.encode()),)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":  # starts the session manager
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":  # e.g. WebSocket: nothing here speaks it, so nothing gets through
            return
        path = scope.get("path", "")
        peer = self.client_key(scope)
        if path == HEALTH_PATH and scope.get("method") in ("GET", "HEAD"):
            await self.respond(send, 200, {"status": "ok"})
            return
        if self.oauth and path.startswith("/.well-known/"):  # public metadata that tells clients where to sign in
            await self.app(scope, receive, send)
            return
        if self.failures.full(f"fail:{peer}"):  # checked before the token, so guessing stops here
            self.audit("blocked", scope, reason="too many failed sign-ins")
            await self.respond(send, 429, {"error": "too_many_requests"}, ((b"retry-after", b"60"),))
            return
        who, error, user_key = await self.identify(scope)
        if who is None:
            self.failures.allow(f"fail:{peer}")
            self.audit("rejected", scope, reason=error)
            await self.respond(send, 401, {"error": "unauthorized", "detail": error}, self.challenge(error))
            return
        if not self.limit.allow(f"user:{user_key}" if self.oauth else f"peer:{peer}"):
            self.audit("rate_limited", scope, user=who)
            await self.respond(send, 429, {"error": "too_many_requests"}, ((b"retry-after", b"60"),))
            return
        if scope.get("method") != "POST":
            await self.app(scope, receive, send)
            return

        # Read the whole request to log its tool calls, then hand the same bytes to the MCP app. A request
        # too big to read is refused, so no tool call gets past the audit log.
        chunks: list[bytes] = []
        size = 0
        more = True
        while more:
            message = await receive()
            if message["type"] != "http.request":
                return  # client went away
            chunks.append(message.get("body", b""))
            size += len(chunks[-1])
            more = message.get("more_body", False)
            if size > MAX_BODY:
                self.audit("rejected", scope, reason="request too large", user=who if self.oauth else None)
                await self.respond(send, 413, {"error": "request_too_large"})
                return
        body = b"".join(chunks)
        if not self.log_tool_calls(scope, body, who if self.oauth else None):
            await self.respond(send, 503, {"error": "audit_log_unavailable"})
            return
        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)

    def _tool_name(self, name: str) -> str:
        if self.known_tools is not None:
            return name if name in self.known_tools else "?"  # unknown names are refused by the server anyway
        return name[:MAX_TOOL_NAME]

    def log_tool_calls(self, scope: Scope, body: bytes, user: str | None) -> bool:
        """Audit the tool calls in a request (fail closed: False if the log cannot be written)."""
        calls = [(self._tool_name(n), [self._tool_name(t) for t in steps]) for n, steps in call_details(body)]
        if len(calls) > MAX_LOGGED_CALLS:
            return self.audit("tool_call", scope, tool="(batch)", count=len(calls), user=user)
        # iphone_batch is logged with the tool of every step, so the log shows what it did.
        return all(
            self.audit("tool_call", scope, tool=name, user=user, **({"steps": steps} if steps else {}))
            for name, steps in calls
        )


def build_app(
    token: str | None = None,
    log_file: Path | None = None,
    *,
    verifier: TokenVerifier | None = None,
    oauth: OAuthConfig | None = None,
) -> ASGIApp:
    from mcp.server.auth.settings import AuthSettings
    from mcp.server.transport_security import TransportSecuritySettings

    from .server import mcp

    # DNS-rebinding protection checks the Host header against localhost, which would reject requests that
    # Tailscale Serve or Cloudflare Tunnel forward with the public host name. The sign-in already stops a
    # rebinding attack: a browser on another site cannot send a header it does not know.
    security = TransportSecuritySettings(enable_dns_rebinding_protection=False)
    if oauth and verifier:
        # Resource-server mode of the MCP SDK: it checks the token again and serves the protected-resource
        # metadata that tells MCP clients which identity provider to sign in with.
        inner = mcp._lowlevel_server.streamable_http_app(
            transport_security=security,
            auth=AuthSettings(
                issuer_url=AnyHttpUrl(oauth.issuer),
                resource_server_url=AnyHttpUrl(oauth.public_url),
                required_scopes=list(oauth.scopes) or None,
                validate_token_resource=False,  # JWTVerifier checks the audience itself
            ),
            token_verifier=verifier,
        )
    else:
        inner = mcp.streamable_http_app(transport_security=security)
    known = {t.name for t in mcp._tool_manager.list_tools()}
    return Gate(
        inner,
        log_file or AUDIT_LOG,
        token=token,
        verifier=verifier,
        oauth=oauth,
        known_tools=known,
        trusted_proxy=proxy_header(),
    )


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def serve_http(host: str = "127.0.0.1", port: int = 8765, new_token: bool = False) -> int:
    import uvicorn

    from . import oauth
    from . import policy as _policy
    from .server import _cleanup_on_exit, apply_policy

    try:
        summary = apply_policy()
        oauth_config = oauth.config_from_env()
        verifier = oauth.JWTVerifier(oauth_config) if oauth_config else None
        token, created = (None, False) if oauth_config else load_token(new=new_token)
        trusted = proxy_header()
    except (TokenError, _policy.PolicyError, oauth.OAuthConfigError, ValueError) as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2

    shown = f"[{host}]" if ":" in host else host
    url = f"http://{shown}:{port}/mcp"
    print(f"iphone-mcp remote mode: {url} (Streamable HTTP)")
    if oauth_config:
        print(f"Sign-in: company accounts from {oauth_config.issuer} (audience {oauth_config.audience})")
        print(f"Public address: {oauth_config.public_url}")
        if oauth_config.scopes:
            print(f"Required scopes: {' '.join(oauth_config.scopes)}")
    elif created:
        print(f"New access token (stored in {TOKEN_FILE}, shown only now):\n\n    {token}\n")
        print("Connect from another machine, e.g. through Tailscale (see README 'Remote access'):")
        print(f'    claude mcp add --transport http iphone https://<host>/mcp --header "Authorization: Bearer {token}"')
    elif os.environ.get(TOKEN_ENV):
        print(f"Access token: from {TOKEN_ENV}")
    else:
        print(f"Access token: stored in {TOKEN_FILE} (new one: --new-token)")
    if summary:
        print(summary)
    if trusted:
        print("Behind a tunnel: the client address comes from the tunnel's header (IPHONE_MCP_TRUSTED_PROXY).")
    if not is_loopback(host):
        print(f"! Listening on {host}: reachable from every network this computer is in. Prefer the default")
        print("  127.0.0.1 behind Tailscale Serve or Cloudflare Tunnel. Never expose port 8100 (WebDriverAgent).")
    print(f"Tool calls are logged to {AUDIT_LOG} (JSON lines). Health check: {HEALTH_PATH}. Stop with Ctrl+C.")
    sys.stdout.flush()

    # Session IDs in the SDK's info lines work like short-lived credentials: keep them out of the terminal.
    for name in ("mcp.server.streamable_http", "mcp.server.streamable_http_manager"):
        logging.getLogger(name).setLevel(logging.WARNING)

    from . import autounlock, server
    from .server import conn

    server.REMOTE = True
    if autounlock.enabled(conn.udid):
        print(
            "Auto-unlock is on for this iPhone and "
            + (
                "allowed over remote access (IPHONE_MCP_AUTO_UNLOCK_REMOTE=1)."
                if autounlock.remote_allowed()
                else "off for remote access (set IPHONE_MCP_AUTO_UNLOCK_REMOTE=1 to allow it)."
            )
        )
    paths.register_client(os.getpid(), conn.udid)  # same iPhone key as the cleanup in server.py
    try:
        uvicorn.run(build_app(token, verifier=verifier, oauth=oauth_config), host=host, port=port, log_level="warning")
    finally:
        _cleanup_on_exit()
    return 0
