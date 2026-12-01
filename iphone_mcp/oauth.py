# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional sign-in through the company identity provider (OAuth 2.1 / OpenID Connect) for remote mode.

Instead of one shared access token, every person signs in with their company account (Microsoft Entra ID,
Okta, Google Workspace, Auth0, Keycloak, …). iphone-mcp is then an OAuth *resource server* as the MCP
specification describes it: it publishes where clients get a token (`/.well-known/oauth-protected-resource`),
checks each JWT access token's signature against the provider's published keys, its issuer, audience, expiry
and scopes, and writes the person's name into the audit log. It never sees passwords.

Turned on only when IPHONE_MCP_OAUTH_ISSUER is set; everyone else keeps the simple token.
"""

from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx
import jwt
from mcp.server.auth.provider import AccessToken

ISSUER_ENV = "IPHONE_MCP_OAUTH_ISSUER"
AUDIENCE_ENV = "IPHONE_MCP_OAUTH_AUDIENCE"
JWKS_ENV = "IPHONE_MCP_OAUTH_JWKS_URL"
SCOPES_ENV = "IPHONE_MCP_OAUTH_SCOPES"
PUBLIC_URL_ENV = "IPHONE_MCP_PUBLIC_URL"

# Asymmetric algorithms only: a shared-secret algorithm (HS256) or "none" would let anyone who knows the
# public key or nothing at all forge a token.
ALGORITHMS = ["RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA"]
LEEWAY_SECONDS = 30
CACHE_SIZE = 256
# Claims that name the person, most readable first (Entra: preferred_username/upn, Okta/Google: email).
NAME_CLAIMS = ("preferred_username", "upn", "email", "unique_name", "sub")


class OAuthConfigError(Exception):
    pass


@dataclass(frozen=True)
class OAuthConfig:
    issuer: str
    audience: str
    public_url: str
    jwks_url: str | None = None
    scopes: tuple[str, ...] = ()


def config_from_env() -> OAuthConfig | None:
    issuer = os.environ.get(ISSUER_ENV, "").strip()
    if not issuer:
        return None
    audience = os.environ.get(AUDIENCE_ENV, "").strip()
    public_url = os.environ.get(PUBLIC_URL_ENV, "").strip()
    missing = [name for name, value in ((AUDIENCE_ENV, audience), (PUBLIC_URL_ENV, public_url)) if not value]
    if missing:
        raise OAuthConfigError(f"{ISSUER_ENV} is set, so these are needed too: {', '.join(missing)}")
    jwks_url = os.environ.get(JWKS_ENV, "").strip() or None
    for name, value in ((ISSUER_ENV, issuer), (PUBLIC_URL_ENV, public_url), (JWKS_ENV, jwks_url or "https://x")):
        if not secure_url(value):
            raise OAuthConfigError(f"{name} must be an https:// URL, got {value!r}")
    return OAuthConfig(
        issuer=issuer,
        audience=audience,
        public_url=public_url,
        jwks_url=jwks_url,
        scopes=tuple(os.environ.get(SCOPES_ENV, "").split()),
    )


def secure_url(url: str) -> bool:
    """https with a host name, or plain http only to this computer (for testing with a local provider).
    The host is parsed, so http://localhost.attacker.example does not count as local."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return False
    if not host:
        return False
    return parts.scheme == "https" or (parts.scheme == "http" and host in ("localhost", "127.0.0.1", "::1"))


def discover_jwks_url(issuer: str, timeout: float = 10) -> str:
    """The provider's key set address from its OpenID configuration."""
    url = issuer.rstrip("/") + "/.well-known/openid-configuration"
    try:
        r = httpx.get(url, timeout=timeout, follow_redirects=False)
        r.raise_for_status()
        jwks = r.json()["jwks_uri"]
    except (httpx.HTTPError, ValueError, KeyError) as e:
        raise OAuthConfigError(f"could not read {url}: {e}") from e
    if not secure_url(str(jwks)):
        raise OAuthConfigError(f"{url} names a key set that is not https: {jwks}")
    return str(jwks)


def scopes_of(claims: dict[str, Any]) -> list[str]:
    """Scopes from `scope` (RFC 9068) or `scp` (Entra: string, Okta: list)."""
    raw = claims.get("scope", claims.get("scp", ""))
    if isinstance(raw, list):
        return [str(s) for s in raw]
    return str(raw).split()


def person(claims: dict[str, Any]) -> str:
    for name in NAME_CLAIMS:
        if value := claims.get(name):
            return str(value)
    return "?"


class JWTVerifier:
    """Checks JWT access tokens against the identity provider's keys (MCP SDK `TokenVerifier`)."""

    def __init__(self, config: OAuthConfig, jwk_client: jwt.PyJWKClient | None = None) -> None:
        self.config = config
        self._jwks = jwk_client or jwt.PyJWKClient(
            config.jwks_url or discover_jwks_url(config.issuer), cache_keys=True, lifespan=3600, timeout=10
        )
        self._cache: dict[str, tuple[AccessToken, float]] = {}

    def _decode(self, token: str) -> dict[str, Any]:
        key = self._jwks.get_signing_key_from_jwt(token)
        return jwt.decode(
            token,
            key.key,
            algorithms=ALGORITHMS,
            audience=self.config.audience,
            issuer=self.config.issuer,
            leeway=LEEWAY_SECONDS,
            options={"require": ["exp", "iss", "aud"]},
        )

    async def verify_token(self, token: str) -> AccessToken | None:
        now = time.time()
        if cached := self._cache.get(token):
            if cached[1] > now:
                return cached[0]
            self._cache.pop(token, None)
        try:
            claims = await asyncio.to_thread(self._decode, token)
        except (jwt.PyJWTError, OSError):
            return None
        access = AccessToken(
            token=token,
            client_id=str(claims.get("azp") or claims.get("client_id") or claims.get("appid") or "?"),
            scopes=scopes_of(claims),
            expires_at=int(claims["exp"]),
            subject=str(claims.get("sub")) if claims.get("sub") else None,
            claims={"iss": claims.get("iss"), "name": person(claims)},
        )
        if len(self._cache) >= CACHE_SIZE:
            self._cache.clear()
        self._cache[token] = (access, float(claims["exp"]))
        return access
