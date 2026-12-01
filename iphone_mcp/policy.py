# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional admin policy: limit what an agent may do on the iPhone.

Nobody needs this for personal use – without a policy file every tool works as before. Teams and companies can
pin the agent to their own apps, switch off tools or allow only looking:

    # ~/.config/iphone-mcp/policy.toml  (or the path in IPHONE_MCP_POLICY)
    read_only = false
    allowed_apps = ["com.example.myapp", "com.apple.TestFlight"]
    deny_tools = ["iphone_type"]
    allowed_urls = ["https://staging.example.com/", "myapp://"]
    auto_unlock = false   # never enter a stored passcode (see autounlock.py)

The policy is checked by the server itself, so the agent cannot switch it off. It is a guard rail for agents,
not a sandbox: for hard isolation use the iPhone's own controls (Single App Mode, MDM restrictions).
A policy file that cannot be read or has unknown keys stops the server instead of being ignored (fail closed).
"""

from __future__ import annotations

import json
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import paths
from .wda import WDAError

POLICY_ENV = "IPHONE_MCP_POLICY"
DEFAULT_FILES = (paths.CONFIG_DIR / "policy.toml", paths.CONFIG_DIR / "policy.json")

# Tools that only look; they stay available in read-only mode.
READ_TOOLS = frozenset(
    {
        "iphone_status",
        "iphone_screenshot",
        "iphone_ui_tree",
        "iphone_wait_for",
        "iphone_list_apps",
        "iphone_list_devices",
        "iphone_start_agent",  # needed to look at all; changes nothing on the screen
        "iphone_stop_agent",
        "iphone_keep_awake",
    }
)
# Tools that act inside the foreground app; with allowed_apps they only work while an allowed app is in front.
IN_APP_TOOLS = frozenset(
    {"iphone_tap", "iphone_tap_text", "iphone_swipe", "iphone_scroll", "iphone_pinch", "iphone_drag", "iphone_type"}
)
KNOWN_KEYS = {"read_only", "allowed_apps", "deny_tools", "allowed_urls", "auto_unlock"}


class PolicyError(Exception):
    """The policy file is invalid; the server must not start."""


class PolicyDenied(WDAError):
    """A tool call is not allowed by the policy (reported to the agent like any other tool error)."""


@dataclass(frozen=True)
class Policy:
    source: Path
    read_only: bool = False
    allowed_apps: frozenset[str] = field(default_factory=frozenset)
    deny_tools: frozenset[str] = field(default_factory=frozenset)
    allowed_urls: tuple[str, ...] = ()
    auto_unlock: bool = True  # false: never enter a stored passcode, even if the owner turned it on

    def hidden_tools(self, all_tools: set[str]) -> set[str]:
        """Tools to remove from the server entirely, so the agent never sees them."""
        hidden = set(self.deny_tools)
        if self.read_only:
            hidden |= all_tools - READ_TOOLS
        if self.allowed_apps and not self.allowed_urls:
            hidden.add("iphone_open_url")  # a link can open any app
        return hidden & all_tools

    def check_app(self, bundle_id: str) -> None:
        if self.allowed_apps and bundle_id not in self.allowed_apps:
            raise PolicyDenied(
                f"the admin policy ({self.source}) only allows these apps: {', '.join(sorted(self.allowed_apps))}"
            )

    def check_foreground(self, tool: str, bundle_id: str) -> None:
        if tool in IN_APP_TOOLS and self.allowed_apps and bundle_id not in self.allowed_apps:
            raise PolicyDenied(
                f"{bundle_id or 'this screen'} is not an allowed app under the admin policy ({self.source}). "
                f"Open an allowed app with iphone_launch_app: {', '.join(sorted(self.allowed_apps))}"
            )

    def check_system_panel(self) -> None:
        """Control Center and Notification Center act outside the allowed apps."""
        if self.allowed_apps:
            raise PolicyDenied(
                f"system panels are off under the admin policy ({self.source}): it only allows these apps: "
                f"{', '.join(sorted(self.allowed_apps))}"
            )

    def check_url(self, url: str) -> None:
        url = _with_root_path(url.strip())
        if self.allowed_urls and not any(url.startswith(prefix) for prefix in self.allowed_urls):
            raise PolicyDenied(
                f"the admin policy ({self.source}) only allows URLs starting with: {', '.join(self.allowed_urls)}"
            )

    def summary(self) -> str:
        parts = []
        if self.read_only:
            parts.append("read-only")
        if self.allowed_apps:
            parts.append(f"apps: {', '.join(sorted(self.allowed_apps))}")
        if self.deny_tools:
            parts.append(f"tools off: {', '.join(sorted(self.deny_tools))}")
        if self.allowed_urls:
            parts.append(f"URLs: {', '.join(self.allowed_urls)}")
        if not self.auto_unlock:
            parts.append("auto-unlock off")
        return f"Admin policy {self.source}: " + ("; ".join(parts) or "no restrictions")


def _with_root_path(url: str) -> str:
    """`https://host` → `https://host/`, so a prefix ends at the host name: without it, the prefix
    `https://staging.example.com` would also match `https://staging.example.com.evil.net` or
    `https://staging.example.com@evil.net`."""
    scheme, sep, rest = url.partition("://")
    if sep and scheme.lower() in ("http", "https") and not any(c in rest for c in "/?#"):
        return url + "/"
    return url


def _strings(data: dict, key: str, source: Path) -> list[str]:
    value = data.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise PolicyError(f"{source}: '{key}' must be a list of non-empty strings")
    return [v.strip() for v in value]


def parse(data: object, source: Path, known_tools: set[str] | None = None) -> Policy:
    if not isinstance(data, dict):
        raise PolicyError(f"{source}: expected a table / object at the top level")
    unknown = set(data) - KNOWN_KEYS
    if unknown:
        raise PolicyError(f"{source}: unknown keys {sorted(unknown)} (allowed: {sorted(KNOWN_KEYS)})")
    read_only = data.get("read_only", False)
    if not isinstance(read_only, bool):
        raise PolicyError(f"{source}: 'read_only' must be true or false")
    auto_unlock = data.get("auto_unlock", True)
    if not isinstance(auto_unlock, bool):
        raise PolicyError(f"{source}: 'auto_unlock' must be true or false")
    deny = _strings(data, "deny_tools", source)
    if known_tools is not None and (bad := set(deny) - known_tools):
        raise PolicyError(f"{source}: unknown tools in 'deny_tools': {sorted(bad)}")
    return Policy(
        source=source,
        read_only=read_only,
        allowed_apps=frozenset(_strings(data, "allowed_apps", source)),
        deny_tools=frozenset(deny),
        allowed_urls=tuple(_with_root_path(u) for u in _strings(data, "allowed_urls", source)),
        auto_unlock=auto_unlock,
    )


def policy_file() -> Path | None:
    if env := os.environ.get(POLICY_ENV, "").strip():
        return Path(env).expanduser()  # set explicitly: must exist
    return next((f for f in DEFAULT_FILES if f.exists()), None)


def load(known_tools: set[str] | None = None, file: Path | None = None) -> Policy | None:
    """The active policy, or None when there is none (the default)."""
    file = file or policy_file()
    if file is None:
        return None
    try:
        raw = file.read_bytes()
    except OSError as e:
        raise PolicyError(f"cannot read policy file {file}: {e.strerror or e}") from e
    try:
        data = json.loads(raw) if file.suffix.lower() == ".json" else tomllib.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise PolicyError(f"{file} is not valid {'JSON' if file.suffix.lower() == '.json' else 'TOML'}: {e}") from e
    return parse(data, file, known_tools)
