# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The guide for AI agents: it is served as the MCP skills extension asks, and names only what exists."""

import asyncio
import hashlib
import inspect
import re

import pytest
from mcp.server.extension import ResourceBinding
from mcp.shared.exceptions import MCPError

from iphone_mcp import cli, server, skills


def test_skill_follows_the_agent_skills_format():
    header = skills.frontmatter()
    assert set(header) == {"name", "description"} and header["name"] == "iphone-mcp"
    assert len(header["description"]) <= 1024 and ": " not in header["description"]
    assert len(skills.text().splitlines()) < 500


def test_skill_names_only_tools_that_exist_with_their_parameters():
    tools = {t.name: t for t in asyncio.run(server.mcp.list_tools())}
    text = skills.text()
    assert set(re.findall(r"\biphone_[a-z_]+\b", text)) <= set(tools)
    for name, arguments in re.findall(r"`(iphone_[a-z_]+)\(([^`]*)\)`", text):
        for parameter in re.findall(r"(\w+)=", arguments):
            assert parameter in inspect.signature(getattr(server, name)).parameters, (name, parameter)


def test_server_offers_the_skill():
    (binding,) = skills.Skills().resources()
    assert isinstance(binding, ResourceBinding)
    (content,) = asyncio.run(server.mcp.read_resource(skills.URI))
    raw = content.content.encode()
    listed = asyncio.run(skills._list(None, None))["skills"]
    assert listed == [asyncio.run(skills._get(None, skills._GetParams(uri=skills.URI)))["skill"]]
    (file,) = listed[0]["resources"]
    assert file["size"] == len(raw) and file["digest"] == "sha256:" + hashlib.sha256(raw).hexdigest()
    assert skills.URI in server.mcp.instructions
    with pytest.raises(MCPError):
        asyncio.run(skills._get(None, skills._GetParams(uri="skill://other/SKILL.md")))


def test_command_prints_or_installs_the_skill(tmp_path, capsys):
    assert cli.main(["skill"]) == 0
    assert capsys.readouterr().out.startswith("---\nname: iphone-mcp\n")
    assert cli.main(["skill", str(tmp_path)]) == 0
    assert (tmp_path / "iphone-mcp" / "SKILL.md").read_bytes().decode() == skills.text()
