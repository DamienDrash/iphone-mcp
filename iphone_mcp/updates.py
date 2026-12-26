# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Is there a newer release? Asked only by `iphone-mcp doctor`, never by the running server.

One GET request to PyPI for the public package page; it carries nothing about the user, the iPhone or the
installed version. IPHONE_MCP_UPDATE_CHECK=0 turns it off. Without internet doctor simply says nothing.
"""

from __future__ import annotations

import os
import re

import httpx

from . import __version__

UPDATE_CHECK_ENV = "IPHONE_MCP_UPDATE_CHECK"
PYPI_URL = "https://pypi.org/pypi/iphone-mcp/json"
HELP_URL = "https://github.com/DamienDrash/iphone-mcp#-updating"


def _parts(version: object) -> tuple[int, ...] | None:
    """(1, 4, 0) for "1.4.0"; None for anything but a plain release number."""
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,6}(\.[0-9]{1,6}){2}", version):
        return None
    return tuple(int(p) for p in version.split("."))


def newer_version() -> str | None:
    """The latest release on PyPI if it is newer than this one, else None (also when the check is off or fails)."""
    if os.environ.get(UPDATE_CHECK_ENV, "1").strip().lower() in ("0", "false", "no", "off"):
        return None
    try:
        response = httpx.get(PYPI_URL, timeout=3, headers={"User-Agent": "iphone-mcp"})
        response.raise_for_status()
        latest = response.json()["info"]["version"]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return None
    new, current = _parts(latest), _parts(__version__)
    return latest if new and current and new > current else None
