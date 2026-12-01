# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Language of the command line (setup, doctor, selftest, auto-unlock, remote banner).

Chosen by IPHONE_MCP_LANG, else the system locale (LC_ALL, LC_MESSAGES, LANG), else English. The MCP tools
themselves stay in English on purpose: their names, descriptions and results are read by the model, which
works best with one stable language and answers the user in theirs anyway.

Catalogs live in ``iphone_mcp/locales/<lang>.json``; a missing or broken entry falls back to English.
"""

from __future__ import annotations

import json
import os
from functools import cache
from importlib import resources

LANG_ENV = "IPHONE_MCP_LANG"
# The ten most spoken languages (Ethnologue 2025), plus Bulgarian and German.
LANGUAGES = {
    "en": "English",
    "zh": "中文（简体）",
    "hi": "हिन्दी",
    "es": "Español",
    "ar": "العربية",
    "fr": "Français",
    "bn": "বাংলা",
    "pt": "Português",
    "ru": "Русский",
    "id": "Bahasa Indonesia",
    "bg": "Български",
    "de": "Deutsch",
}


def language() -> str:
    for var in (LANG_ENV, "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(var, "").strip()
        if not value:
            continue
        code = value.split(".")[0].split("@")[0].replace("-", "_").split("_")[0].lower()
        if code in LANGUAGES:
            return code
        if var == LANG_ENV or code not in ("c", "posix"):
            return "en"
    return "en"


@cache
def catalog(lang: str) -> dict[str, str]:
    try:
        data = json.loads(resources.files(__package__).joinpath(f"locales/{lang}.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, str)}


def t(key: str, **values: object) -> str:
    """The text for `key` in the user's language, filled with `values`."""
    english = catalog("en")[key]
    text = catalog(language()).get(key, english)
    try:
        return text.format(**values)
    except (KeyError, IndexError, ValueError):  # a broken translation must never break the command
        return english.format(**values)
