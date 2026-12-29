# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared fixtures: keep every test away from the real home directory and environment."""

from pathlib import Path

import pytest

from iphone_mcp import paths, policy, setup_wda

ENV_VARS = (
    "IPHONE_MCP_UDID",
    "IPHONE_MCP_LAUNCHER",
    "IPHONE_MCP_MODE",
    "IPHONE_MCP_WDA_URL",
    "IPHONE_MCP_KEEP_AWAKE",
    "IPHONE_MCP_AUTO_RECOVER",
    "IPHONE_MCP_RUNNER_BUNDLE_ID",
    "IPHONE_MCP_TEAM_ID",
    "IPHONE_MCP_BUNDLE_ID",
    "IPHONE_MCP_STOP_ON_EXIT",
    "IPHONE_MCP_ALLOW_PLAIN_WIFI",
    "IPHONE_MCP_WDA_SHA256",
    "IPHONE_MCP_WDA_COMMIT",
    policy.POLICY_ENV,
)


@pytest.fixture(autouse=True)
def isolated_paths(monkeypatch, tmp_path) -> Path:
    """Point config, data and log locations at tmp_path and clear iphone-mcp environment variables."""
    config, data, logs = tmp_path / "config", tmp_path / "data", tmp_path / "logs"
    monkeypatch.setattr(paths, "CONFIG_DIR", config)
    monkeypatch.setattr(paths, "DATA_DIR", data)
    monkeypatch.setattr(paths, "LOG_DIR", logs)
    monkeypatch.setattr(paths, "STATE_FILE", config / "state.json")
    monkeypatch.setattr(paths, "WDA_FILE", config / "wda.json")
    monkeypatch.setattr(paths, "WDA_SRC", data / "WebDriverAgent")
    monkeypatch.setattr(paths, "WDA_DERIVED", data / "DerivedData")
    monkeypatch.setattr(paths, "WDA_RUNS", data / "TestRuns")
    monkeypatch.setattr(paths, "WDA_LOG", logs / "wda.log")
    monkeypatch.setattr(paths, "BUILD_LOG", logs / "build.log")
    monkeypatch.setattr(setup_wda, "UNSIGNED_IPA", data / "WebDriverAgentRunner-unsigned.ipa")
    monkeypatch.setattr(policy, "DEFAULT_FILES", (config / "policy.toml", config / "policy.json"))
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    return tmp_path


@pytest.fixture(autouse=True)
def english(monkeypatch):
    """Tests check English texts, whatever the language of the machine running them."""
    monkeypatch.setenv("IPHONE_MCP_LANG", "en")
