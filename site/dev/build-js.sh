#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Bundles the landing page's script: site/src/landing/*.js -> site/static/landing.js. Run it after a change to
# the source and commit both. The website build (uv run site/build.py) only copies the bundle, so it needs no Node.
# Needs Node.js with npx; esbuild (MIT) is fetched by npx and is not part of the repository or the site.
set -euo pipefail
cd "$(dirname "$0")/../.."
banner='// SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// Made from site/src/landing/*.js by site/dev/build-js.sh. Do not edit: change the source and run it again.'
${ESBUILD:-npx --yes esbuild@0.25.12} site/src/landing/main.js --bundle --format=iife --target=es2020 --minify \
  --legal-comments=none --banner:js="$banner" --outfile=site/static/landing.js
