# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Turns rendered frames (film.py) into what the landing page loads, in site/media/film/<d|m>/.

  python pack.py RENDER_DIR SITE_MEDIA_DIR [--only desktop|mobile]

Per cut: WebP frames with alpha, packed 16 to a file (plain concatenation, byte sizes in track.json) and the
first frame on its own. The frames the page rests on (h####.png, rendered larger) go in as s###.webp, one file
each: the page swaps them in when the scroll stands still. word.bin holds the groups of parts that stand in
front of each letter of the giant word, cropped to their boxes, from the large render of that one frame.
track.json also says, per frame, where the display, the body outline and the labelled parts are. A pack whose
frames are not all rendered yet is left out.
"""

import argparse
import io
import json
import os
import shutil

import numpy as np
from PIL import Image

LABELLED = [
    "CoverGlass",
    "OLEDPanel",
    "HeatSpreader",
    "Frame",
    "LogicBoard",
    "Battery",
    "CameraModule",
    "WirelessCoil",
    "BackGlass",
    "USBCPort",
]
PACK = 16
CUTS = {
    "desktop": dict(src="d", out="d", step=1, q=80, sharp_q=92),
    "mobile": dict(src="m", out="m", step=2, q=76, sharp_q=88),
}
# exploder start values of the 19 parts (studio/explode.json): the page counts the parts that have left
STARTS = [
    0.0,
    0.039,
    0.044,
    0.086,
    0.093,
    0.111,
    0.133,
    0.14,
    0.162,
    0.175,
    0.177,
    0.209,
    0.214,
    0.226,
    0.234,
    0.243,
    0.258,
    0.3,
    0.45,
]


def webp(im, q, alpha=60):
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=q, alpha_quality=alpha, method=5)
    return buf.getvalue()


def flat(q):
    return [round(v, 4) for pt in q for v in pt]


def pack(cut, cfg, render, media):
    src = os.path.join(render, cfg["src"])
    out = os.path.join(media, "film", cfg["out"])
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    tr = json.load(open(os.path.join(src, "track.json")))
    step = cfg["step"]
    nums = list(range(0, tr["total"], step))
    frames = []
    for f in nums:
        t = tr["frames"][f]
        d = dict(e=t["explode"], l=int(t["live"]), s=flat(t["screen"]), b=flat(t["body"]))
        if t["explode"] > 0.9:
            d["p"] = {k: [round(v, 4) for v in t["parts"][k]] for k in LABELLED}
            d["lp"], d["lb"] = t["port"], t["batt"]
        frames.append(d)
    packs, size, missing = [], 0, 0
    for a in range(0, len(nums), PACK):
        chunk = nums[a : a + PACK]
        paths = [os.path.join(src, "f%04d.png" % f) for f in chunk]
        if not all(os.path.exists(p) for p in paths):
            missing += 1
            continue
        blobs = [webp(Image.open(p).convert("RGBA"), cfg["q"]) for p in paths]
        name = "p%02d.bin" % (a // PACK)
        with open(os.path.join(out, name), "wb") as fh:
            for b in blobs:
                fh.write(b)
        packs.append({"file": name, "from": a, "sizes": [len(b) for b in blobs]})
        size += sum(len(b) for b in blobs)
    first = os.path.join(src, "f0000.png")
    if os.path.exists(first):
        open(os.path.join(out, "first.webp"), "wb").write(webp(Image.open(first).convert("RGBA"), 88, 90))
    # the frames the page rests on, rendered larger
    sharp, sharp_size = {}, 0
    for n, f in enumerate(nums):
        path = os.path.join(src, "h%04d.png" % f)
        if not os.path.exists(path):
            continue
        im = Image.open(path).convert("RGBA")
        name = "s%03d.webp" % n
        blob_s = webp(im, cfg["sharp_q"], 80)
        open(os.path.join(out, name), "wb").write(blob_s)
        sharp[str(n)] = [name, im.width, im.height]
        sharp_size += len(blob_s)
    # the word: the groups of parts in front of each letter, from the large render of its frame
    word, blob = None, b""
    for n, f in enumerate(nums):
        paths = [os.path.join(src, "hl%04d_%d.png" % (f, k)) for k in range(1, 7)]
        if not all(os.path.exists(p) for p in paths) or not tr["frames"][f].get("word"):
            continue
        items = []
        for k, p in enumerate(paths):
            im = Image.open(p).convert("RGBA")
            if k == 5:  # the cover glass is rendered as a pane over black: here its brightness is its opacity,
                px = np.asarray(im).astype(np.float32)  # so the last letter shows through it
                lum = px[..., :3].max(-1) / 255.0
                px[..., 3] *= np.clip(lum * 2.2 + 0.22, 0, 1)
                im = Image.fromarray(px.astype(np.uint8), "RGBA")
            x0, y0, x1, y1 = im.getchannel("A").point(lambda v: 255 if v > 2 else 0).getbbox() or (0, 0, 2, 2)
            x0, y0 = x0 & ~1, y0 & ~1
            data = webp(im.crop((x0, y0, x1, y1)), cfg["sharp_q"], 80)
            items.append([x0, y0, x1 - x0, y1 - y0, len(data)])
            blob += data
            scale = im.width / tr["size"][0]
        word = dict(
            frame=n,
            file="word.bin",
            scale=scale,
            glyphs=tr["glyphs"],
            layers=items,
            quads=[flat(q) for q in tr["frames"][f]["word"]],
        )
    data = dict(
        size=tr["size"],
        total=len(nums),
        keys={k: v // step for k, v in tr["keys"].items()},
        first="first.webp",
        starts=STARTS,
        packs=packs,
        frames=frames,
    )
    data["sharp"] = sharp
    if word:
        open(os.path.join(out, "word.bin"), "wb").write(blob)
        data["word"] = word
    json.dump(data, open(os.path.join(out, "track.json"), "w"), separators=(",", ":"))
    print(
        "%s: %d frames, %d packs (%d not rendered yet), frames %.2f MB, %d large frames %.2f MB, word %.2f MB, track %d kB"
        % (
            cut,
            len(nums),
            len(packs),
            missing,
            size / 1e6,
            len(sharp),
            sharp_size / 1e6,
            len(blob) / 1e6,
            os.path.getsize(os.path.join(out, "track.json")) // 1024,
        )
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("render")
    ap.add_argument("media")
    ap.add_argument("--only")
    a = ap.parse_args()
    for cut, cfg in CUTS.items():
        if not a.only or a.only == cut:
            pack(cut, cfg, a.render, a.media)
