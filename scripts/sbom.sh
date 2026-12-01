#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
#
# CycloneDX 1.6 SBOM of iphone-mcp's runtime dependencies, as installed from uv.lock.
# Usage: scripts/sbom.sh <version> <wheel> <output.cdx.json>
# Installs exactly the locked runtime dependencies (hash-checked, no dev or fuzz tools) plus the given wheel
# into a throw-away environment and describes it with the official CycloneDX tool.
set -euo pipefail

version="$1"
wheel="$2"
out="$3"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

uv export --frozen --no-default-groups --no-emit-project --format requirements.txt -o "$work/requirements.txt" -q
uv venv -q "$work/runtime"
uv pip install -q --python "$work/runtime" --require-hashes -r "$work/requirements.txt"
uv pip install -q --python "$work/runtime" --no-deps "$wheel"
uvx -q --from cyclonedx-bom==9.0.1 cyclonedx-py environment "$work/runtime" --pyproject pyproject.toml \
  --mc-type application --spec-version 1.6 --output-reproducible -o "$work/sbom.json"
jq --arg v "$version" '.metadata.component.version = $v' "$work/sbom.json" > "$out"
jq -e --arg v "$version" '.bomFormat == "CycloneDX" and .metadata.component.name == "iphone-mcp"
  and .metadata.component.version == $v and (.components | length) > 0' "$out" > /dev/null
echo "SBOM: $out ($(jq '.components | length' "$out") components)"
