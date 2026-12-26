# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The update notice of `iphone-mcp doctor`, without touching the network."""

import httpx
import pytest

from iphone_mcp import updates


@pytest.fixture
def pypi(monkeypatch):
    """Set the answer of PyPI; returns (answer, requests)."""
    answer = {"json": {"info": {"version": "1.5.0"}}}
    requests = []

    def get(url, **kwargs):
        requests.append((url, kwargs))
        if "error" in answer:
            raise answer["error"]
        return httpx.Response(answer.get("status", 200), request=httpx.Request("GET", url), **_body(answer))

    monkeypatch.setattr(updates.httpx, "get", get)
    monkeypatch.setattr(updates, "__version__", "1.4.0")
    monkeypatch.delenv(updates.UPDATE_CHECK_ENV, raising=False)
    return answer, requests


def _body(answer):
    return {"text": answer["text"]} if "text" in answer else {"json": answer["json"]}


@pytest.mark.parametrize(
    ("latest", "expected"),
    [
        ("1.5.0", "1.5.0"),
        ("1.10.0", "1.10.0"),
        ("1.4.0", None),
        ("1.3.9", None),
        ("1.5.0rc1", None),
        ("9.9.9\x1b[31m", None),
        ("9.9.9\n", None),
        (None, None),
    ],
)
def test_only_newer_plain_releases_count(pypi, latest, expected):
    pypi[0]["json"] = {"info": {"version": latest}}
    assert updates.newer_version() == expected


@pytest.mark.parametrize(
    "answer",
    [{"error": httpx.ConnectError("offline")}, {"error": httpx.ReadTimeout("slow")}, {"status": 503}]
    + [{"text": "<html>"}, {"json": []}, {"json": {"info": None}}],
)
def test_failures_are_silent(pypi, answer):
    pypi[0].update(answer)
    assert updates.newer_version() is None


@pytest.mark.parametrize("value", ["0", "false", "No", " off "])
def test_can_be_turned_off(pypi, monkeypatch, value):
    monkeypatch.setenv(updates.UPDATE_CHECK_ENV, value)
    assert updates.newer_version() is None
    assert pypi[1] == []


def test_request_says_nothing_about_the_user(pypi):
    updates.newer_version()
    assert pypi[1] == [(updates.PYPI_URL, {"timeout": 3, "headers": {"User-Agent": "iphone-mcp"}})]
