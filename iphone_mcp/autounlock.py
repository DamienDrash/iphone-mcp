# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional automatic unlock: enter the iPhone's passcode when the phone is locked.

Off by default, and it stays off unless the owner turns it on in a terminal with `iphone-mcp auto-unlock on`,
after reading what it means. The passcode is kept in the operating system's credential store (macOS Keychain,
Windows Credential Manager, Secret Service on Linux) through the `keyring` package, never in a file, a
setting, a log or a tool result, and an agent can neither read nor change it.

One attempt only: if the iPhone is still locked after entering the code, auto-unlock switches itself off,
so a wrong or changed passcode can never count down to iOS's "Erase Data" limit.
"""

from __future__ import annotations

import os
from typing import Any

from .i18n import t

SERVICE = "iphone-mcp"


class AutoUnlockError(Exception):
    pass


def _keyring() -> Any:
    try:
        import keyring  # type: ignore[import-not-found]
        from keyring.errors import NoKeyringError  # type: ignore[import-not-found]  # noqa: F401
    except ImportError as e:
        raise AutoUnlockError(t("unlock.install_hint")) from e
    backend = keyring.get_keyring()
    name = f"{type(backend).__module__}.{type(backend).__name__}".lower()
    # Refuse stores that would keep the code in a readable file or nowhere at all.
    if "fail" in name or "plaintext" in name or "null" in name or getattr(backend, "priority", 1) <= 0:
        raise AutoUnlockError(t("unlock.no_store", backend=type(backend).__name__))
    return keyring


def _account(udid: str | None) -> str:
    return f"passcode:{udid or 'default'}"


def remote_allowed() -> bool:
    """Over `serve --http`, auto-unlock also needs IPHONE_MCP_AUTO_UNLOCK_REMOTE=1."""
    return os.environ.get("IPHONE_MCP_AUTO_UNLOCK_REMOTE", "0").lower() in ("1", "true", "yes", "on")


def passcode(udid: str | None) -> str | None:
    """The stored passcode for this iPhone, or None when auto-unlock is off (or unavailable)."""
    try:
        return _keyring().get_password(SERVICE, _account(udid)) or None
    except Exception:  # noqa: BLE001 - missing package or locked store: auto-unlock is simply off
        return None


def enabled(udid: str | None) -> bool:
    return passcode(udid) is not None


def store(udid: str | None, code: str) -> None:
    code = code.strip()
    if not code or len(code) > 64 or not code.isprintable():
        raise AutoUnlockError(t("unlock.invalid"))
    _keyring().set_password(SERVICE, _account(udid), code)


def clear(udid: str | None) -> bool:
    """Forget the passcode; True if one was stored."""
    try:
        kr = _keyring()
        if kr.get_password(SERVICE, _account(udid)) is None:
            return False
        kr.delete_password(SERVICE, _account(udid))
        return True
    except AutoUnlockError:
        return False
