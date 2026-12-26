# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import asyncio
import json

import pytest

from iphone_mcp import server
from iphone_mcp.connection import url_host
from iphone_mcp.wda import WDAError


def test_walk_tree_keeps_visible_meaningful_elements():
    tree = {
        "type": "Application",
        "label": "Settings",
        "rect": {"x": 0, "y": 0, "width": 430, "height": 932},
        "children": [
            {
                "type": "Button",
                "label": "Wi-Fi",
                "value": "Home",
                "rect": {"x": 0, "y": 200, "width": 430, "height": 44},
            },
            {"type": "Button", "label": "Offscreen", "rect": {"x": 0, "y": 2000, "width": 430, "height": 44}},
            {"type": "Other", "rect": {"x": 0, "y": 0, "width": 10, "height": 10}},
            {
                "type": "XCUIElementTypeSwitch",
                "label": "Airplane Mode",
                "value": "0",
                "isEnabled": "0",
                "rect": {"x": 350, "y": 150, "width": 51, "height": 31},
            },
        ],
    }
    out: list[str] = []
    server.walk_tree(tree, out, (430, 932))
    assert out == [
        '[Application] "Settings" @(215,466) 430×932',
        "  [Button] \"Wi-Fi\" value='Home' @(215,222) 430×44",
        "  [Switch] \"Airplane Mode\" value='0' (disabled) @(375,165) 51×31",
    ]


def test_predicate_escape():
    assert server.predicate_escape("it's") == "it\\'s"
    assert server.predicate_escape("a\\b") == "a\\\\b"


@pytest.mark.parametrize(
    "direction,expected",
    [
        ("down", (215.0, 699.0, 215.0, 233.0)),
        ("up", (215.0, 233.0, 215.0, 699.0)),
        ("left", (107.5, 466.0, 322.5, 466.0)),
        ("right", (322.5, 466.0, 107.5, 466.0)),
    ],
)
def test_scroll_vector(direction, expected):
    assert server.scroll_vector(direction, 0.5, (430, 932)) == expected


def test_resolve_app_known_names_and_bundle_ids(monkeypatch):
    async def unexpected_lookup():
        pytest.fail("Known app names should not require a device lookup")

    monkeypatch.setattr(server, "installed_apps", unexpected_lookup)
    assert asyncio.run(server.resolve_app("Einstellungen")) == "com.apple.Preferences"
    assert asyncio.run(server.resolve_app("Settings")) == "com.apple.Preferences"
    assert asyncio.run(server.resolve_app("com.example.app")) == "com.example.app"
    for names, bundle_id in [
        (("Calculator", "Rechner"), "com.apple.calculator"),
        (("Books", "Bücher"), "com.apple.iBooks"),
        (("Podcasts",), "com.apple.podcasts"),
        (("Translate", "Übersetzen"), "com.apple.Translate"),
        (("Freeform", "Freiform"), "com.apple.freeform"),
        (("Voice Memos", "Sprachmemos"), "com.apple.VoiceMemos"),
        (("FaceTime",), "com.apple.facetime"),
        (("Home",), "com.apple.Home"),
        (("Stocks", "Aktien"), "com.apple.stocks"),
        (("Find My", "Wo ist?"), "com.apple.findmy"),
    ]:
        for name in names:
            assert asyncio.run(server.resolve_app(name)) == bundle_id


def test_known_app_names_are_normalized():
    assert all(server.app_key(name) == name for name in server.KNOWN_APPS)


def test_apple_app_names_file():
    data = json.loads(server.APPLE_APP_NAMES.read_text("utf-8"))
    names = [name for app_names in data.values() for name in app_names]
    assert len(names) > 900
    assert len(names) == len(set(names))  # no name stands for two apps
    assert not set(names) & set(server.KNOWN_APPS)
    assert all(name and server.app_key(name) == name for name in names)
    assert set(data) <= set(server.KNOWN_APPS.values())


@pytest.mark.parametrize(
    ("name", "bundle_id"),
    [
        ("Calculatrice", "com.apple.calculator"),
        ("Calculadora", "com.apple.calculator"),
        ("Dov’è", "com.apple.findmy"),
        ("dov'è", "com.apple.findmy"),
        ("Hvor\u00a0er", "com.apple.findmy"),
        ("Reken\u00admachine", "com.apple.calculator"),
        ("ΡΥΘΜΊΣΕΙΣ", "com.apple.Preferences"),
        ("Настройки", "com.apple.Preferences"),
        ("الإعدادات", "com.apple.Preferences"),
        ("設定", "com.apple.Preferences"),
        ("সেটিংস", "com.apple.Preferences"),
        ("날씨", "com.apple.weather"),
    ],
)
def test_resolve_app_in_other_languages_without_app_list(monkeypatch, name, bundle_id):
    async def unavailable():
        raise OSError("no cable")

    monkeypatch.setattr(server, "installed_apps", unavailable)
    assert asyncio.run(server.resolve_app(name)) == bundle_id


def test_resolve_app_prefers_installed_app_over_foreign_apple_name(monkeypatch):
    async def apps():
        return {"Tempo": "com.example.tempo"}

    monkeypatch.setattr(server, "installed_apps", apps)
    assert asyncio.run(server.resolve_app("tempo")) == "com.example.tempo"
    assert asyncio.run(server.resolve_app("Clima")) == "com.apple.weather"


def test_missing_app_names_file_is_harmless(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "APPLE_APP_NAMES", tmp_path / "missing.json")
    server.apple_apps.cache_clear()
    try:
        assert server.apple_apps() == {}
    finally:
        server.apple_apps.cache_clear()


def test_resolve_app_unknown(monkeypatch):
    async def no_apps():
        return {}

    monkeypatch.setattr(server, "installed_apps", no_apps)
    with pytest.raises(WDAError):
        asyncio.run(server.resolve_app("Definitely Not An App"))


def test_url_host_brackets_ipv6():
    assert url_host("fd23::1") == "[fd23::1]"
    assert url_host("192.168.1.2") == "192.168.1.2"
