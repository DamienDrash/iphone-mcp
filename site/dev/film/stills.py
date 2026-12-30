# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pictures for the version of the landing page without motion, cut from frames of the film.

  python stills.py RENDER_DIR SITE_MEDIA_DIR

RENDER_DIR/stills holds the closed phone rendered with its display lit (film.py --screen-on --list 0,34,292),
RENDER_DIR/d the film itself.
"""

import os
import sys

from PIL import Image

render, media = sys.argv[1], sys.argv[2]
# name: (folder, frame, crop box as fractions of the frame, output size)
STILLS = {
    "still-phone": ("stills", 292, (0.525, 0.0, 0.875, 1.0), (560, 1000)),
    "still-keys": ("stills", 34, (0.36, 0.0, 1.0, 0.64), (1000, 625)),
    "still-apart": ("d", 150, (0.40, 0.11, 1.0, 0.89), (1000, 812)),
}
for name, (folder, frame, box, size) in STILLS.items():
    path = os.path.join(render, folder, "f%04d.png" % frame)
    if not os.path.exists(path):
        print("missing", path)
        continue
    im = Image.open(path).convert("RGBA")
    w, h = im.size
    im = im.crop((round(box[0] * w), round(box[1] * h), round(box[2] * w), round(box[3] * h))).resize(
        size, Image.LANCZOS
    )
    im.save(os.path.join(media, name + ".webp"), "WEBP", quality=84, alpha_quality=85, method=6)
    print(name, os.path.getsize(os.path.join(media, name + ".webp")) // 1024, "kB")
