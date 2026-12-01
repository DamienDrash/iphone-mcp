# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import asyncio
import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient

from iphone_mcp import oauth, remote

ISSUER = "https://login.example.com/tenant/v2.0"
AUDIENCE = "api://iphone-mcp"
PUBLIC_URL = "https://iphone.example.com/mcp"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
ACCEPT = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}},
}


class FakeJWKClient:
    """Stands in for the identity provider's published key set."""

    class _Key:
        key = KEY.public_key()

    def get_signing_key_from_jwt(self, token: str):
        return self._Key()


def make_token(key=KEY, **overrides) -> str:
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": "abc123",
        "preferred_username": "ada@example.com",
        "scp": "iphone.use",
        "iat": now,
        "exp": now + 600,
        **overrides,
    }
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm="RS256")


def verify(verifier, token):
    return asyncio.run(verifier.verify_token(token))


CONFIG = oauth.OAuthConfig(issuer=ISSUER, audience=AUDIENCE, public_url=PUBLIC_URL, scopes=("iphone.use",))


@pytest.fixture
def verifier():
    return oauth.JWTVerifier(CONFIG, jwk_client=FakeJWKClient())  # type: ignore[arg-type]


def test_valid_token_names_the_person(verifier):
    access = verify(verifier, make_token())
    assert access is not None
    assert access.scopes == ["iphone.use"]
    assert access.claims and access.claims["name"] == "ada@example.com"


@pytest.mark.parametrize(
    "token",
    [
        make_token(aud="api://something-else"),
        make_token(iss="https://evil.example.com"),
        make_token(exp=int(time.time()) - 3600),
        make_token(exp=None),
        make_token(key=OTHER_KEY),
        "not-a-jwt",
    ],
)
def test_bad_tokens_are_refused(verifier, token):
    assert verify(verifier, token) is None


def test_symmetric_and_unsigned_tokens_are_refused(verifier):
    now = int(time.time())
    claims = {"iss": ISSUER, "aud": AUDIENCE, "exp": now + 600}
    assert verify(verifier, jwt.encode(claims, "secret", algorithm="HS256")) is None
    assert verify(verifier, jwt.encode(claims, None, algorithm="none")) is None


def test_scopes_from_entra_and_okta():
    assert oauth.scopes_of({"scp": "a b"}) == ["a", "b"]
    assert oauth.scopes_of({"scp": ["a", "b"]}) == ["a", "b"]
    assert oauth.scopes_of({"scope": "a"}) == ["a"]


def test_config_from_env(monkeypatch):
    monkeypatch.delenv(oauth.ISSUER_ENV, raising=False)
    assert oauth.config_from_env() is None
    monkeypatch.setenv(oauth.ISSUER_ENV, ISSUER)
    with pytest.raises(oauth.OAuthConfigError, match="AUDIENCE"):
        oauth.config_from_env()
    monkeypatch.setenv(oauth.AUDIENCE_ENV, AUDIENCE)
    monkeypatch.setenv(oauth.PUBLIC_URL_ENV, "http://iphone.example.com/mcp")
    with pytest.raises(oauth.OAuthConfigError, match="https"):
        oauth.config_from_env()
    monkeypatch.setenv(oauth.PUBLIC_URL_ENV, PUBLIC_URL)
    monkeypatch.setenv(oauth.SCOPES_ENV, "iphone.use")
    assert oauth.config_from_env() == CONFIG


@pytest.fixture
def client(verifier, tmp_path):
    with TestClient(remote.build_app(None, tmp_path / "remote.log", verifier=verifier, oauth=CONFIG)) as c:
        yield c


def test_oauth_metadata_is_public(client):
    r = client.get("/.well-known/oauth-protected-resource/mcp")
    assert r.status_code == 200
    data = r.json()
    assert data["resource"] == PUBLIC_URL
    assert data["authorization_servers"] == [ISSUER]


def test_oauth_rejects_without_token_and_points_to_metadata(client):
    r = client.post("/mcp", json=INIT, headers=ACCEPT)
    assert r.status_code == 401
    assert "resource_metadata=" in r.headers["www-authenticate"]
    assert "oauth-protected-resource" in r.headers["www-authenticate"]


def test_oauth_needs_the_scope(client):
    r = client.post("/mcp", json=INIT, headers={**ACCEPT, "Authorization": f"Bearer {make_token(scp='other')}"})
    assert r.status_code == 401


def test_oauth_accepts_and_logs_the_person(client, tmp_path):
    headers = {**ACCEPT, "Authorization": f"Bearer {make_token()}"}
    assert client.post("/mcp", json=INIT, headers=headers).status_code == 200
    call = {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "iphone_status", "arguments": {}}}
    client.post("/mcp", json=call, headers=headers)
    entries = [json.loads(line) for line in (tmp_path / "remote.log").read_text().splitlines()]
    assert {"event": "tool_call", "tool": "iphone_status", "user": "ada@example.com"}.items() <= entries[-1].items()


def test_only_https_or_this_computer_counts_as_secure():
    # Regression (security review): a plain prefix check accepted http://localhost.attacker.example.
    assert oauth.secure_url("https://login.example.com/tenant/v2.0")
    assert oauth.secure_url("http://localhost:8080/realms/test")
    assert oauth.secure_url("http://127.0.0.1/")
    for url in ("http://localhost.attacker.example/", "http://idp.example.com", "https://", "ftp://x", "http://[::1"):
        assert not oauth.secure_url(url), url


def test_an_insecure_key_set_url_is_refused(monkeypatch):
    monkeypatch.setenv(oauth.ISSUER_ENV, "https://idp.example.com")
    monkeypatch.setenv(oauth.AUDIENCE_ENV, "api://iphone-mcp")
    monkeypatch.setenv(oauth.PUBLIC_URL_ENV, "https://iphone.example.com/mcp")
    monkeypatch.setenv(oauth.JWKS_ENV, "http://localhost.attacker.example/keys")
    with pytest.raises(oauth.OAuthConfigError, match="IPHONE_MCP_OAUTH_JWKS_URL"):
        oauth.config_from_env()
