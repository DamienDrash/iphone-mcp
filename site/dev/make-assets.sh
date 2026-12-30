#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Makes the small films and pictures of the website from the originals in assets/ and writes them to
# site/media and site/root (the frames of the landing page's film are made separately, see site/dev/README.md).
# Run it after assets/mirror.gif, assets/demo.gif or assets/mirror.png changed
# (site/build.py notices and says so), then commit the result.
# Needs ffmpeg (with libx264 and libwebp) and Google Chrome or Chromium; neither is needed to build the site.
# Usage: site/dev/make-assets.sh        (FFMPEG=/path/to/ffmpeg and CHROME=/path/to/chrome override the search)
set -euo pipefail

cd "$(dirname "$0")/../.."
ffmpeg="${FFMPEG:-ffmpeg}"
chrome="${CHROME:-}"
if [ -z "$chrome" ]; then
  for candidate in "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" google-chrome chromium chromium-browser; do
    if command -v "$candidate" >/dev/null 2>&1; then chrome="$candidate"; break; fi
  done
fi
[ -n "$chrome" ] || { echo "Google Chrome or Chromium not found; set CHROME" >&2; exit 1; }

media=site/media
even="scale=trunc(iw/2)*2:trunc(ih/2)*2:flags=lanczos"

# The two GIFs (2.2 MB and 0.2 MB) as silent H.264 films of under 100 kB each, and one still picture of each.
for name in mirror demo; do
  "$ffmpeg" -loglevel error -y -i "assets/$name.gif" -an -movflags +faststart -pix_fmt yuv420p -vf "$even" \
    -c:v libx264 -preset veryslow -crf 26 -r 15 "$media/$name.mp4"
done
"$ffmpeg" -loglevel error -y -ss 4 -i assets/mirror.gif -frames:v 1 -c:v libwebp -quality 82 "$media/mirror-poster.webp"
"$ffmpeg" -loglevel error -y -ss 11 -i "$media/demo.mp4" -frames:v 1 -c:v libwebp -quality 82 "$media/demo-poster.webp"
"$ffmpeg" -loglevel error -y -i assets/mirror.png -vf scale=1120:-1:flags=lanczos -c:v libwebp -quality 84 "$media/mirror-states.webp"

# The same recording cut down to the display alone: the landing page plays it on the display of the phone in its
# film. The still is the picture the film's own display shows (the left phone of assets/mirror.png, as in
# site/dev/film/README.md), so the two can be cross-faded.
"$ffmpeg" -loglevel error -y -i assets/mirror.gif -an -movflags +faststart -pix_fmt yuv420p \
  -vf "crop=343:744:37:66,scale=472:1024:flags=lanczos" -c:v libx264 -preset veryslow -crf 25 -r 15 "$media/screen.mp4"
"$ffmpeg" -loglevel error -y -i "$media/screen.mp4" -frames:v 1 -c:v libwebp -quality 80 "$media/screen-poster.webp"
"$ffmpeg" -loglevel error -y -i assets/mirror.png -vf "crop=688:1492:106:204,scale=472:1024:flags=lanczos" \
  -frames:v 1 -c:v libwebp -quality 86 "$media/screen-still.webp"

# The picture for shared links and the icons, drawn by the browser from site/dev/*.html.
shot() {  # shot <page> <width> <height> <output>
  "$chrome" --headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=1 \
    --window-size="$2,$3" --screenshot="$PWD/$4" "file://$PWD/site/dev/$1" >/dev/null 2>&1
}
shot og.html 1200 630 site/root/og.png
shot 'icon.html?180' 180 180 site/root/apple-touch-icon.png
shot 'icon.html?32' 32 32 site/root/favicon-32.png

# Remember which originals these were made from.
python3 - <<'PY'
import hashlib, json, pathlib
paths = ["assets/mirror.gif", "assets/demo.gif", "assets/mirror.png"]
digests = {p: hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest() for p in paths}
pathlib.Path("site/media/sources.json").write_text(json.dumps(digests, indent=2) + "\n")
PY
echo "Done. Check the result with: uv run site/build.py"
