# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The skill (SKILL.md) that teaches an agent to use iphone-mcp well, served over MCP (SEP-2640)."""

import hashlib
from collections.abc import Sequence
from importlib import resources
from pathlib import Path
from typing import Any

from mcp.server.extension import Extension, MethodBinding, ResourceBinding
from mcp.server.mcpserver.resources import TextResource
from mcp.shared.exceptions import MCPError
from mcp_types import INVALID_PARAMS
from pydantic import BaseModel, ConfigDict

NAME = "iphone-mcp"
URI = f"skill://{NAME}/SKILL.md"
CACHE = {"resultType": "complete", "ttlMs": 300_000, "cacheScope": "public"}


def text() -> str:
    return resources.files(__name__).joinpath(NAME, "SKILL.md").read_bytes().decode().replace("\r\n", "\n")


def frontmatter() -> dict[str, str]:
    """The header of SKILL.md; it has only plain "key: value" lines."""
    header = text().split("---\n", 2)[1]
    return {key: value for key, _, value in (line.partition(": ") for line in header.splitlines())}


def install(folder: Path) -> Path:
    """Copy the skill into a client's folder of skills, for example ~/.claude/skills."""
    target = folder.expanduser() / NAME / "SKILL.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(text().encode())
    return target


def entry() -> dict[str, Any]:
    raw = text().encode()
    file = {"uri": URI, "digest": "sha256:" + hashlib.sha256(raw).hexdigest(), "size": len(raw)}
    return {"uri": URI, "frontmatter": frontmatter(), "resources": [file]}


class _ListParams(BaseModel):
    model_config = ConfigDict(extra="allow")


class _GetParams(_ListParams):
    uri: str


async def _list(_context: Any, _params: Any) -> dict[str, Any]:
    return {"skills": [entry()], **CACHE}


async def _get(_context: Any, params: _GetParams) -> dict[str, Any]:
    if params.uri != URI:
        raise MCPError(INVALID_PARAMS, f"Unknown skill: {params.uri}")
    return {"skill": entry(), **CACHE}


class Skills(Extension):
    identifier = "io.modelcontextprotocol/skills"

    def resources(self) -> Sequence[ResourceBinding]:
        about = frontmatter()["description"]
        return [
            ResourceBinding(TextResource(uri=URI, name=NAME, description=about, mime_type="text/markdown", text=text()))
        ]

    def methods(self) -> Sequence[MethodBinding]:
        return [MethodBinding("skills/list", _ListParams, _list), MethodBinding("skills/get", _GetParams, _get)]
