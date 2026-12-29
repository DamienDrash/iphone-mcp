# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Command-line languages: complete catalogs, matching placeholders, safe fallback."""

import json
import re
from pathlib import Path

import pytest

from iphone_mcp import i18n

LOCALES = Path(i18n.__file__).parent / "locales"
ENGLISH = json.loads((LOCALES / "en.json").read_text("utf-8"))
PLACEHOLDER = re.compile(r"\{(\w*)\}")


@pytest.mark.parametrize("lang", sorted(i18n.LANGUAGES))
def test_catalog_is_complete_with_the_same_placeholders(lang):
    data = json.loads((LOCALES / f"{lang}.json").read_text("utf-8"))
    assert set(data) == set(ENGLISH), f"{lang}: missing {set(ENGLISH) - set(data)}, extra {set(data) - set(ENGLISH)}"
    for key, text in data.items():
        assert isinstance(text, str) and text.strip(), f"{lang}:{key} is empty"
        assert sorted(PLACEHOLDER.findall(text)) == sorted(PLACEHOLDER.findall(ENGLISH[key])), f"{lang}:{key}"
        # commands, variables and URLs must survive translation unchanged
        for token in re.findall(
            r"IPHONE_MCP_\w+|https://\S+|iphone-mcp (?:setup|doctor|start|stop|serve|auto-unlock|mirror)\b",
            ENGLISH[key],
        ):
            assert token in text, f"{lang}:{key} lost {token}"


def test_every_key_used_in_the_code_exists():
    used = set()
    for file in Path(i18n.__file__).parent.glob("*.py"):
        used |= set(re.findall(r"""\bt\(\s*["']([\w.]+)["']""", file.read_text("utf-8")))
        used |= set(
            re.findall(
                r"""["']((?:unlock|doctor|setup|remote|selftest|common|start|mirror)\.[\w.]+)["']""",
                file.read_text("utf-8"),
            )
        )
    used = {k for k in used if not k.endswith((".log", ".json", ".py", ".css", ".js"))}  # file names, not keys
    assert used, "no keys found"
    assert used <= set(ENGLISH), used - set(ENGLISH)


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({"IPHONE_MCP_LANG": "bg"}, "bg"),
        ({"IPHONE_MCP_LANG": "xx", "LANG": "de_DE.UTF-8"}, "en"),
        ({"LANG": "de_DE.UTF-8"}, "de"),
        ({"LC_ALL": "pt_BR.UTF-8", "LANG": "de_DE.UTF-8"}, "pt"),
        ({"LC_ALL": "C", "LANG": "zh_CN.UTF-8"}, "zh"),
        ({"LANG": "ja_JP.UTF-8"}, "en"),
        ({}, "en"),
    ],
)
def test_language_from_environment(monkeypatch, env, expected):
    for var in ("IPHONE_MCP_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(var, raising=False)
    for var, value in env.items():
        monkeypatch.setenv(var, value)
    assert i18n.language() == expected


def test_broken_translation_falls_back_to_english(monkeypatch):
    monkeypatch.setenv("IPHONE_MCP_LANG", "de")
    monkeypatch.setitem(i18n.catalog("de"), "doctor.teams", "Teams: {wrong}")
    assert i18n.t("doctor.teams", teams="ABC") == "Signing teams: ABC"
    monkeypatch.setitem(i18n.catalog("de"), "doctor.teams", "Signier-Teams: {teams}")
    assert i18n.t("doctor.teams", teams="ABC") == "Signier-Teams: ABC"
