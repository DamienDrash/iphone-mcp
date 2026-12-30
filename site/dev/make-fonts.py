# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cuts the website's three font files from the Recursive variable font (SIL OFL 1.1).

  uvx --from 'fonttools[woff]' python site/dev/make-fonts.py Recursive_VF.woff2 [--pages site/_build]

The whole variable font has five axes and weighs 317 kB, most of it the masters between its corners. The site
uses three small corners of that space:

  recursive-text.woff2    the text: weight 300 to 1000 and the axis from proportional to monospaced
  recursive-casual.woff2  the headings: casual, slanted, one weight
  recursive-flex.woff2    the headings on their way from casual to monospaced (the landing page fetches it only
                          when its "agent" takes over the scrolling)

The text font keeps Latin-1 and every character the built pages use; the two heading fonts keep ASCII and a
little punctuation. Characters the font never had (Cyrillic, CJK, symbols) fall back to the system font as before.
"""

import argparse
import glob
import io
import os
from html.parser import HTMLParser

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

FEATURES = ["kern", "liga", "calt", "rvrn", "ccmp", "locl", "mark", "mkmk", "rlig", "frac", "sups", "case"]
PUNCTUATION = [0xA0, 0xA9, 0xB7, 0xD7, 0xE9, 0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x2026, 0x2191]
HEADING_WEIGHT = 790


class PageText(HTMLParser):
    """Collects the characters a page shows: its text without markup, scripts and styles."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.chars = set()
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        self.hidden += tag in ("script", "style")

    def handle_endtag(self, tag):
        self.hidden -= tag in ("script", "style")

    def handle_data(self, data):
        if not self.hidden:
            self.chars |= {ord(c) for c in data}


def cut(src, out, unicodes, limits):
    font = TTFont(src)
    options = subset.Options()
    options.layout_features = FEATURES
    options.notdef_outline = True
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=unicodes)
    subsetter.subset(font)
    buffer = io.BytesIO()  # the instancer wants a font as it is on disk
    font.flavor = None
    font.save(buffer)
    buffer.seek(0)
    font = instancer.instantiateVariableFont(TTFont(buffer), limits)
    font.flavor = "woff2"
    font.save(out)
    print(out, os.path.getsize(out), "bytes,", len(font.getGlyphOrder()), "glyphs")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source", help="the Recursive variable font (axes MONO, CASL, wght, slnt, CRSV)")
    ap.add_argument("--pages", default="site/_build", help="built pages whose characters the text font must keep")
    ap.add_argument("--out", default="site/static/fonts")
    a = ap.parse_args()
    cmap = set(TTFont(a.source).getBestCmap())
    used = set()
    for path in glob.glob(os.path.join(a.pages, "**", "*.html"), recursive=True):
        page = PageText()
        with open(path, encoding="utf-8") as f:
            page.feed(f.read())
        page.close()
        used |= page.chars
    arrows = [0x2190, 0x2192, 0x2193, 0x20AC, 0x2022, 0x2212, 0x2713]
    text = sorted((set(range(0x20, 0x7F)) | set(range(0xA0, 0x100)) | used | set(PUNCTUATION) | set(arrows)) & cmap)
    heading = sorted((set(range(0x20, 0x7F)) | set(PUNCTUATION)) & cmap)
    cut(a.source, os.path.join(a.out, "recursive-text.woff2"), text, {"CRSV": 0.5, "CASL": 0, "slnt": 0})
    cut(
        a.source,
        os.path.join(a.out, "recursive-casual.woff2"),
        heading,
        {"CRSV": 0.5, "CASL": 1, "slnt": -15, "MONO": 0, "wght": HEADING_WEIGHT},
    )
    cut(a.source, os.path.join(a.out, "recursive-flex.woff2"), heading, {"CRSV": 0.5, "wght": HEADING_WEIGHT})


if __name__ == "__main__":
    main()
