# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import asyncio
from pathlib import Path

import pytest

from iphone_mcp import policy, server
from iphone_mcp.policy import PolicyDenied, PolicyError

ALL = {t.name for t in asyncio.run(server.mcp.list_tools())}


def write(tmp_path: Path, text: str, name: str = "policy.toml") -> Path:
    f = tmp_path / name
    f.write_text(text, encoding="utf-8")
    return f


def test_no_policy_is_the_default(tmp_path, monkeypatch):
    monkeypatch.delenv(policy.POLICY_ENV, raising=False)
    monkeypatch.setattr(policy, "DEFAULT_FILES", (tmp_path / "policy.toml",))
    assert policy.load(ALL) is None


def test_read_only_keeps_only_looking_tools(tmp_path):
    p = policy.load(ALL, write(tmp_path, "read_only = true"))
    assert p is not None
    visible = ALL - p.hidden_tools(ALL)
    assert visible == policy.READ_TOOLS & ALL
    assert "iphone_tap" not in visible and "iphone_screenshot" in visible


def test_json_policy_and_deny_tools(tmp_path):
    p = policy.load(ALL, write(tmp_path, '{"deny_tools": ["iphone_type"]}', "policy.json"))
    assert p is not None and p.hidden_tools(ALL) == {"iphone_type"}


@pytest.mark.parametrize(
    "text",
    [
        "read_only = 'yes'",
        "allowed_apps = 'com.example'",
        "deny_tools = ['iphone_fly']",
        "surprise = true",
        "not toml at all [",
    ],
)
def test_invalid_policy_fails_closed(tmp_path, text):
    with pytest.raises(PolicyError):
        policy.load(ALL, write(tmp_path, text))


def test_missing_policy_file_named_in_env_fails(tmp_path, monkeypatch):
    monkeypatch.setenv(policy.POLICY_ENV, str(tmp_path / "missing.toml"))
    with pytest.raises(PolicyError, match="cannot read"):
        policy.load(ALL)


def test_app_allow_list(tmp_path):
    p = policy.load(ALL, write(tmp_path, 'allowed_apps = ["com.example.app"]'))
    assert p is not None
    p.check_app("com.example.app")
    with pytest.raises(PolicyDenied):
        p.check_app("com.apple.MobileSMS")
    p.check_foreground("iphone_tap", "com.example.app")
    with pytest.raises(PolicyDenied):
        p.check_foreground("iphone_type", "com.apple.springboard")
    p.check_foreground("iphone_screenshot", "com.apple.springboard")  # looking is fine
    assert "iphone_open_url" in p.hidden_tools(ALL)  # a link could open any app


def test_url_allow_list(tmp_path):
    p = policy.load(ALL, write(tmp_path, 'allowed_apps = ["com.example.app"]\nallowed_urls = ["myapp://"]'))
    assert p is not None
    assert "iphone_open_url" not in p.hidden_tools(ALL)
    p.check_url("myapp://orders/1")
    with pytest.raises(PolicyDenied):
        p.check_url("https://example.com")


class FakeWDA:
    def __init__(self, bundle_id: str) -> None:
        self.bundle_id = bundle_id
        self.taps: list[tuple[float, float]] = []

    async def active_app(self) -> dict:
        return {"bundleId": self.bundle_id}

    async def tap(self, x: float, y: float, hold_ms: int = 50) -> None:
        self.taps.append((x, y))

    async def is_locked(self) -> bool:
        return False


def test_server_refuses_taps_outside_allowed_apps(tmp_path, monkeypatch):
    p = policy.load(ALL, write(tmp_path, 'allowed_apps = ["com.example.app"]'))
    monkeypatch.setattr(server, "POLICY", p)
    wda = FakeWDA("com.apple.springboard")

    async def fake_wda():
        return wda

    monkeypatch.setattr(server, "_wda", fake_wda)
    result = asyncio.run(server.iphone_tap(10, 10))
    assert result.startswith("Error:") and "not an allowed app" in result
    assert wda.taps == []
    wda.bundle_id = "com.example.app"
    assert asyncio.run(server.iphone_tap(10, 10)).startswith("Tapped")
    assert wda.taps == [(10, 10)]


def test_server_refuses_launching_other_apps(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "POLICY", policy.load(ALL, write(tmp_path, 'allowed_apps = ["com.example.app"]')))
    result = asyncio.run(server.iphone_launch_app("com.apple.MobileSMS"))
    assert result.startswith("Error:") and "only allows these apps" in result


def test_url_prefix_without_path_ends_at_the_host(tmp_path):
    # Regression (security review): "https://staging.example.com" also matched look-alike hosts.
    p = policy.parse({"allowed_urls": ["https://staging.example.com", "myapp://"]}, tmp_path / "p.toml")
    for url in ("https://staging.example.com", "https://staging.example.com/login", "myapp://open"):
        p.check_url(url)
    for url in ("https://staging.example.com.evil.net/", "https://staging.example.com@evil.net", "otherapp://"):
        with pytest.raises(policy.PolicyDenied):
            p.check_url(url)


def test_system_panels_are_off_with_an_app_allow_list(tmp_path):
    policy.parse({}, tmp_path / "p.toml").check_system_panel()  # no allow-list: allowed
    with pytest.raises(policy.PolicyDenied, match="system panels are off"):
        policy.parse({"allowed_apps": ["com.example.app"]}, tmp_path / "p.toml").check_system_panel()


def test_server_refuses_system_panels_inside_an_allowed_app(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "POLICY", policy.load(ALL, write(tmp_path, 'allowed_apps = ["com.example.app"]')))
    wda = FakeWDA("com.example.app")

    async def fake_wda():
        return wda

    monkeypatch.setattr(server, "_wda", fake_wda)
    result = asyncio.run(server.iphone_swipe(system="control_center"))
    assert result.startswith("Error:") and "system panels are off" in result
