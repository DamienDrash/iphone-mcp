# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
#
# /// script
# requires-python = ">=3.11"
# dependencies = ["markdown-it-py==4.4.0", "pygments==2.21.1"]
# ///
"""Build the project website (landing page and documentation) into site/_build.

Run from the repository root:

    uv run site/build.py

The landing page (site/pages/index.html) is written by hand. The documentation pages are generated from
README.md, docs/*.md, CHANGELOG.md and SKILL.md, so they cannot drift from the repository. The build stops
with an error when a mapped README heading disappears, a new README section or docs file is not mapped,
a link or anchor does not resolve, or a page breaks one of the checks at the end.
"""

from __future__ import annotations

import hashlib
import html
import json
import posixpath
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

from markdown_it import MarkdownIt
from markdown_it.token import Token
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
OUT = SITE / "_build"

BASE_URL = "https://damiendrash.github.io"
BASE_PATH = "/iphone-mcp/"  # GitHub Pages serves a project site below this path
REPO_URL = "https://github.com/DamienDrash/iphone-mcp"
PYPI_URL = "https://pypi.org/project/iphone-mcp/"
SPONSOR_URL = "https://github.com/sponsors/DamienDrash"
RAW_ASSET_PREFIX = "https://raw.githubusercontent.com/DamienDrash/iphone-mcp/main/"
SITE_NAME = "iphone-mcp"
AUTHOR = "Damien Frigewski"

# Ownership proof for Google Search Console and Bing Webmaster Tools. Both values are public by design
# (they are read from the page) and belong to the maintainer's accounts. They go on the landing page only.
GOOGLE_SITE_VERIFICATION = "2ECpJujWOnPQMiJ5hYfD0oTC7qByS4a-7PT4LCJXKa8"
BING_SITE_VERIFICATION = "E25F98B75408FB595A8781E6AA0617C4"

LANDING_TITLE = "iphone-mcp: MCP server to control a real iPhone with AI agents"
# The landing page is a dark studio in both system settings; the documentation follows the system.
THEME_LANDING = '<meta name="theme-color" content="#0b0b0d">'
THEME_DOCS = (
    '<meta name="theme-color" content="#f5f2ea" media="(prefers-color-scheme: light)">\n'
    '<meta name="theme-color" content="#0b0b0d" media="(prefers-color-scheme: dark)">'
)
# Sets the class that switches the landing page from the still document to the scroll film, before the
# first paint. site/static/landing.js takes it away again if the film cannot be played.
MOTION_SWITCH = (
    '<script>if(!matchMedia("(prefers-reduced-motion: reduce)").matches&&window.createImageBitmap)'
    'document.documentElement.classList.add("motion")</script>'
)
# The first two files of the film, fetched early so the phone is there with the first paint (both as "fetch":
# that is how landing.js asks for them, and a preload of another kind would be fetched a second time). The media queries
# are those of landing.css and landing.js: the upright cut for narrow or tall windows, the wide cut otherwise.
FILM_PRELOAD = "\n".join(
    f'<link rel="preload" href="{BASE_PATH}media/film/{cut}/{name}" as="{kind}"{extra} media="{media}">'
    for cut, media in (
        ("m", "(max-width: 760px), (max-aspect-ratio: 4/5)"),
        ("d", "(min-width: 761px) and (min-aspect-ratio: 4/5)"),
    )
    for name, kind, extra in (("track.json", "fetch", " crossorigin"), ("first.webp", "fetch", " crossorigin"))
)
# The headings' cut of the typeface: on the landing page it sets the largest text of the first view.
CASUAL_PRELOAD = f'<link rel="preload" href="{BASE_PATH}static/fonts/recursive-casual.woff2" as="font" type="font/woff2" crossorigin>'
# The first picture of the recording on the phone's display: the largest picture of the first view.
POSTER_PRELOAD = (
    f'<link rel="preload" href="{BASE_PATH}media/screen-poster.webp" as="image" '
    'media="(prefers-reduced-motion: no-preference)">'
)
# The capsule of the live mirror, rebuilt for the page: it says who is scrolling and pauses the page's agent.
WHO_CAPSULE = (
    '<div class="who" id="who" hidden><span class="capsule-dot" aria-hidden="true"></span>'
    '<span class="who-text" id="who-text" role="status">you · scroll</span>'
    '<button class="capsule-btn" type="button" data-agent-toggle>Pause agent</button></div>'
)
MODEL_NOTE = (
    '<p class="fine">The phone on the start page is a generic 3D model made for it. It carries no logo, its chip '
    "markings are invented, and it is not a teardown of any real product. The recordings on its display are real.</p>"
)
LANDING_DESCRIPTION = (
    "Free, open-source MCP server that lets Claude Code, Codex and other AI agents see and control "
    "a real iPhone over USB or Wi-Fi. No jailbreak, no account, no cloud."
)
OG_IMAGE = "og.png"  # 1200 x 630, made by site/dev/make-assets.sh
OG_IMAGE_ALT = "iphone-mcp gives your AI agent eyes and hands on a real iPhone. Beside it a titanium phone taken apart into its layers."


class BuildError(Exception):
    """Something in the repository no longer matches what the site expects."""


# --------------------------------------------------------------------------------------------------------
# What goes where
# --------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Part:
    """One piece of a documentation page: a README section (by its GitHub anchor) or a whole file."""

    source: str  # repository path, e.g. "README.md" or "docs/enterprise.md"
    anchor: str = ""  # README only: the GitHub anchor of the "##" heading, e.g. "-quick-start"
    lead: bool = False  # True: the part's own top heading is dropped, the page's h1 stands for it


def readme(anchor: str, lead: bool = False) -> Part:
    return Part("README.md", anchor, lead)


def file(path: str, lead: bool = True) -> Part:
    return Part(path, "", lead)


@dataclass
class Page:
    slug: str
    nav: str  # short name in the navigation
    h1: str
    title: str  # <title>, unique
    description: str  # meta description, unique
    parts: list[Part]
    # filled in while building
    body: str = ""
    toc: list[tuple[str, str]] = field(default_factory=list)
    modified: str = ""

    @property
    def path(self) -> str:
        return f"{BASE_PATH}docs/{self.slug}/"

    @property
    def sources(self) -> list[str]:
        return list(dict.fromkeys(p.source for p in self.parts))


SKILL_PATH = "iphone_mcp/skills/iphone-mcp/SKILL.md"

GROUPS: list[tuple[str, list[Page]]] = [
    (
        "Start",
        [
            Page(
                "quick-start",
                "Quick start",
                "Quick start",
                "Quick start: connect Claude Code or Codex to your iPhone",
                "Set up iphone-mcp in four steps: prepare the iPhone, build WebDriverAgent with your Apple ID, "
                "add the MCP server to Claude Code, Codex or Cursor, and ask.",
                [readme("-quick-start", lead=True), readme("-how-it-works"), readme("-updating")],
            ),
            Page(
                "tools",
                "Tools",
                "MCP tools for controlling an iPhone",
                "MCP tools: screenshot, UI tree, tap and type on an iPhone",
                "Every tool iphone-mcp gives an AI agent, from iphone_screenshot and iphone_ui_tree to "
                "iphone_tap_text and iphone_batch, plus screen lock behaviour and self-healing.",
                [readme("-tools", lead=True), readme("-screen-lock"), readme("-reliability")],
            ),
            Page(
                "agent-guide",
                "Guide for agents",
                "Guide for agents (SKILL.md)",
                "Guide for AI agents: how to operate an iPhone (SKILL.md)",
                "The skill that teaches an AI agent to work with an iPhone: which tool fits which job, when to "
                "ask the user first, what to do after a failure, and use cases.",
                [readme("-guide-for-agents-skillmd", lead=True), file(SKILL_PATH, lead=False)],
            ),
        ],
    ),
    (
        "Features",
        [
            Page(
                "live-mirror",
                "Live mirror",
                "Live mirror: watch the agent, pause it, take over",
                "Live iPhone mirror on the desktop, also in the EU",
                "iphone-mcp mirror shows your iPhone live on the desktop. Watch the agent tap, pause it with one "
                "click and take over. Needs iOS 27; not Apple's iPhone Mirroring.",
                [readme("-live-mirror", lead=True)],
            ),
            Page(
                "wifi",
                "Wi-Fi",
                "Control the iPhone over Wi-Fi",
                "Control an iPhone over Wi-Fi without a cable",
                "Pair the iPhone once by cable, then let your agent control it over the encrypted Xcode tunnel "
                "on the same Wi-Fi. Unencrypted routes stay off unless you allow them.",
                [readme("-wi-fi", lead=True)],
            ),
            Page(
                "linux-windows",
                "Linux & Windows",
                "Linux and Windows",
                "Automate an iPhone from Linux or Windows without Xcode",
                "Start WebDriverAgent on Linux and Windows through pymobiledevice3's root-free tunnel, sign the "
                "prebuilt app with your Apple ID, and see which setups are tested.",
                [readme("-linux--windows", lead=True)],
            ),
            Page(
                "remote-access",
                "Remote access",
                "Remote access (support)",
                "Remote access to an iPhone over Tailscale or Cloudflare",
                "Run iphone-mcp as an HTTP server with an access token behind Tailscale or Cloudflare Tunnel, "
                "so your agent can help with an iPhone that is somewhere else.",
                [readme("-remote-access-support", lead=True)],
            ),
            Page(
                "several-iphones",
                "Several iPhones",
                "Several iPhones",
                "Control several iPhones: one MCP server per device",
                "Run one iphone-mcp server per iPhone with IPHONE_MCP_UDID, or switch between set-up phones "
                "inside one server with iphone_list_devices and iphone_select_device.",
                [readme("-several-iphones", lead=True)],
            ),
        ],
    ),
    (
        "Reference",
        [
            Page(
                "configuration",
                "CLI & configuration",
                "Command line and configuration",
                "Command line and environment variables of iphone-mcp",
                "All iphone-mcp commands (doctor, setup, selftest, mirror, serve) and every IPHONE_MCP_* "
                "environment variable, with defaults and the places where files are written.",
                [readme("-command-line"), readme("-configuration")],
            ),
            Page(
                "troubleshooting",
                "Troubleshooting",
                "Troubleshooting",
                "Troubleshooting WebDriverAgent, signing and connection",
                "Fixes for common problems: a locked iPhone, signing errors during setup, a signature that "
                "expired after 7 days, no Wi-Fi connection, and a runner that exits at once.",
                [readme("-troubleshooting", lead=True)],
            ),
            Page(
                "architecture",
                "Architecture",
                "Architecture",
                "Architecture: MCP server, WebDriverAgent and the iPhone",
                "How iphone-mcp is built: its modules, how the MCP server reaches WebDriverAgent over the Xcode "
                "tunnel or usbmux, which data is stored, and where trust changes hands.",
                [file("docs/architecture.md")],
            ),
            Page(
                "changelog",
                "Changelog",
                "Changelog and versioning",
                "Changelog and versioning policy",
                "What changed in every iphone-mcp release, and the Semantic Versioning promise for MCP tools, "
                "CLI commands and environment variables since 1.0.",
                [readme("-versioning"), file("CHANGELOG.md")],
            ),
            Page(
                "roadmap",
                "Roadmap",
                "Roadmap",
                "Roadmap: what is planned and what is not",
                "What is planned for iphone-mcp in the coming year, and what is deliberately left out.",
                [file("docs/roadmap.md")],
            ),
        ],
    ),
    (
        "Safety & security",
        [
            Page(
                "safety",
                "Safety",
                "Safety",
                "Safety: an AI agent on your real phone",
                "How iphone-mcp keeps an agent on your own phone in check: asking before real-world actions, "
                "the pause button, no passwords, and the risks of auto-unlock.",
                [readme("-safety", lead=True)],
            ),
            Page(
                "security",
                "Security assurance",
                "Security requirements and assurance case",
                "Security assurance: threat model and trust boundaries",
                "What iphone-mcp protects against and what it cannot: threat model, trust boundaries, input "
                "validation, hardening, verification and known limitations.",
                [file("docs/security-assurance.md")],
            ),
            Page(
                "security-review",
                "Security review",
                "Security review, December 2026",
                "Security review of iphone-mcp, December 2026",
                "Findings of the December 2026 security review of all modules and GitHub workflows, what was "
                "fixed, what was found sound and which residual risks are accepted.",
                [file("docs/security-review-2026-12.md")],
            ),
        ],
    ),
    (
        "Teams & alternatives",
        [
            Page(
                "teams",
                "Teams & companies",
                "iphone-mcp for teams and companies",
                "For teams: admin policy, company sign-in, audit log, MDM",
                "Optional features for companies: an admin policy that limits apps and tools, OAuth sign-in with "
                "Entra ID, Okta or Google, an audit log, and managed iPhones.",
                [file("docs/enterprise.md")],
            ),
            Page(
                "comparison",
                "Comparison",
                "iphone-mcp compared with other ways to automate a real iPhone",
                "Comparison: iphone-mcp, device clouds, mobile-mcp, Appium",
                "Prices and features of BrowserStack, TestMu AI, AWS Device Farm, Firebase Test Lab, Kobiton, "
                "Sauce Labs, mobile-mcp and appium-mcp next to iphone-mcp, with sources.",
                [file("docs/COMPARISON.md")],
            ),
            Page(
                "licensing",
                "Licensing",
                "Licensing",
                "Licensing: GPL-3.0 and what it means for company use",
                "Why iphone-mcp is under GPL-3.0-or-later, what internal use with proprietary apps and agents "
                "means, third-party components and trademarks.",
                [file("docs/LICENSING.md"), readme("-license--credits")],
            ),
        ],
    ),
]
PAGES: list[Page] = [page for _, pages in GROUPS for page in pages]

# README sections that are not rendered as documentation: where links to them lead instead.
README_ALIASES: dict[str, str] = {
    "-highlights": f"{BASE_PATH}#what-it-does",
    "-why-iphone-mcp": f"{BASE_PATH}docs/comparison/",
    "-teams--companies": f"{BASE_PATH}docs/teams/",
    "-contributing": f"{REPO_URL}/blob/main/CONTRIBUTING.md",
    "-author": f"{BASE_PATH}#support",
    "-support-the-project": f"{BASE_PATH}#support",
}

# Pictures the documentation may show: repository path -> (file in site/media, width, height).
# The files in site/media are made from the originals by site/dev/make-assets.sh.
IMAGES: dict[str, tuple[str, int, int]] = {
    "assets/mirror.png": ("mirror-states.webp", 1120, 1143),
}

# Questions on the landing page. The visible list and the FAQPage data are both made from this.
FAQ: list[tuple[str, str]] = [
    (
        "Do I have to jailbreak the iPhone?",
        "No. iphone-mcp uses WebDriverAgent, the XCUITest-based agent that Appium also uses. It is built and "
        "signed with your own Apple ID (a free one works) and installed like any app you develop yourself. "
        "You turn on Developer Mode and “Enable UI Automation” in the iPhone's settings once.",
    ),
    (
        "Does it work without a Mac?",
        "Everything except building WebDriverAgent works on Linux and Windows. You download Appium's prebuilt, "
        "unsigned WebDriverAgent with <code>iphone-mcp setup --prebuilt</code>, sign it with your Apple ID "
        "(Sideloadly on Windows with a free Apple ID, zsign on Linux with a paid account) and install it with "
        "<code>iphone-mcp setup --ipa</code>. Starting it without Xcode needs iOS 17.4 or later. Real Linux and "
        "Windows hosts starting WebDriverAgent have not been tested with a device yet.",
    ),
    (
        "Is the live mirror Apple's iPhone Mirroring, and does it work in the EU?",
        "It is not Apple's iPhone Mirroring and does not use, patch or unlock it. The picture comes from the "
        "developer service behind Xcode's Device Hub, through pymobiledevice3. That is why it also works in the "
        "EU, where Apple does not offer its own app. The mirror needs iOS 27 or later.",
    ),
    (
        "Which iOS versions and iPhones have been tested?",
        "The full test ran on an iPhone 15 Pro Max with iOS 26.6 and iOS 27.3, from macOS 27 with Xcode 27, "
        "over cable and Wi-Fi. iOS 17 and 18, other iPhone models for the live mirror, and Windows with a "
        "device have not been tested yet. Reports are welcome.",
    ),
    (
        "Which MCP clients can use it?",
        "Claude Code, OpenAI Codex, Claude Desktop, Cursor, VS Code and any other MCP client that can start a "
        "local server. For remote use it also runs as an HTTP server with an access token.",
    ),
    (
        "What does it cost, and where does my data go?",
        "iphone-mcp is free and open source under GPL-3.0-or-later, with no account, subscription or cloud. "
        "Device traffic stays between your computer and your phone. Screenshots and the UI tree do go to the "
        "model your MCP client uses, under that provider's terms.",
    ),
    (
        "Can the agent unlock my iPhone or type my passcode?",
        "The agent can wake the screen; you enter the passcode or use Face ID. iphone-mcp never types "
        "passwords, and never a passcode unless you turn on auto-unlock yourself. Auto-unlock is off by "
        "default and meant for test devices without personal data.",
    ),
    (
        "Can one agent control several iPhones?",
        "One server controls one iPhone. Run one server per iPhone and tell each which one it is with "
        "<code>IPHONE_MCP_UDID</code>, or switch between set-up phones inside one server. Two physical iPhones "
        "at the same time have not been tested yet.",
    ),
]


# --------------------------------------------------------------------------------------------------------
# Markdown sources
# --------------------------------------------------------------------------------------------------------

MD = MarkdownIt("commonmark", {"html": True}).enable(["table", "strikethrough"])
_FORMATTER = HtmlFormatter(nowrap=True)


def gh_slug(text: str) -> str:
    """The anchor GitHub gives a heading: lower case, punctuation and emoji removed, spaces become hyphens."""
    return re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")


def clean_heading(text: str) -> str:
    """A heading without its leading emoji."""
    return re.sub(r"^[^\w\[(\"'`]+", "", text).strip()


def site_id(text: str) -> str:
    """The id of a heading on the site: readable, starting with a letter; a release becomes "v1-5-0"."""
    if release := re.match(r"\d+\.\d+\.\d+\b", text):
        return "v" + release.group(0).replace(".", "-")
    ident = gh_slug(text).strip("-") or "section"
    return f"s-{ident}" if ident[0].isdigit() else ident


def inline_text(token: Token) -> str:
    return "".join(c.content for c in token.children or [] if c.type in ("text", "code_inline"))


@dataclass
class Heading:
    line: int
    level: int
    text: str
    slug: str  # GitHub anchor, unique within the file


@dataclass
class Source:
    path: str
    lines: list[str]
    headings: list[Heading]

    def by_slug(self, slug: str) -> Heading | None:
        return next((h for h in self.headings if h.slug == slug), None)


_sources: dict[str, Source] = {}


def source(path: str) -> Source:
    """A Markdown file of the repository with its headings and their GitHub anchors."""
    if path not in _sources:
        full = ROOT / path
        if not full.is_file():
            raise BuildError(f"{path}: file not found")
        text = full.read_text(encoding="utf-8")
        lines = text.split("\n")
        if lines and lines[0].strip() == "---":  # YAML front matter (SKILL.md)
            end = lines.index("---", 1)
            lines[: end + 1] = [""] * (end + 1)
        tokens = MD.parse("\n".join(lines))
        headings: list[Heading] = []
        seen: dict[str, int] = {}
        for i, tok in enumerate(tokens):
            if tok.type == "heading_open" and tok.map:
                text = inline_text(tokens[i + 1])
                slug = gh_slug(text)
                n = seen.get(slug, 0)
                seen[slug] = n + 1
                headings.append(Heading(tok.map[0], int(tok.tag[1]), text, f"{slug}-{n}" if n else slug))
        _sources[path] = Source(path, lines, headings)
    return _sources[path]


def part_lines(part: Part) -> tuple[int, int]:
    """First and one-past-last line of a part in its source file."""
    src = source(part.source)
    if not part.anchor:
        return 0, len(src.lines)
    head = src.by_slug(part.anchor)
    if head is None or head.level != 2:
        raise BuildError(f"README.md: the section with the anchor #{part.anchor} is gone. Update site/build.py.")
    later = [h.line for h in src.headings if h.level <= 2 and h.line > head.line]
    return head.line, (later[0] if later else len(src.lines))


# (source path, GitHub anchor) -> URL on the site
ANCHORS: dict[tuple[str, str], str] = {}
# source path -> URL of the page that shows the whole file
FILE_PAGES: dict[str, str] = {}


def check_mapping() -> None:
    """Every README section and every docs/*.md file has a place, and every mapped section exists."""
    rd = source("README.md")
    mapped = {p.anchor for page in PAGES for p in page.parts if p.source == "README.md"}
    for anchor in mapped | set(README_ALIASES):
        head = rd.by_slug(anchor)
        if head is None or head.level != 2:
            raise BuildError(f"README.md: the section with the anchor #{anchor} is gone. Update site/build.py.")
    for head in rd.headings:
        if head.level == 2 and head.slug not in mapped and head.slug not in README_ALIASES:
            raise BuildError(
                f"README.md: the new section “{head.text}” (#{head.slug}) is on no page. "
                "Add it to GROUPS or README_ALIASES in site/build.py."
            )
    files = {p.source for page in PAGES for p in page.parts if not p.anchor}
    for doc in sorted((ROOT / "docs").glob("*.md")):
        rel = doc.relative_to(ROOT).as_posix()
        if rel not in files:
            raise BuildError(f"{rel} is on no page. Add it to GROUPS in site/build.py.")
    for page in PAGES:
        if len(f"{page.title} | {SITE_NAME}") > 70 or not 70 <= len(page.description) <= 165:
            raise BuildError(f"docs/{page.slug}: title over 70 characters, or description not between 70 and 165")
    titles = [p.title for p in PAGES] + [LANDING_TITLE]
    descriptions = [p.description for p in PAGES] + [LANDING_DESCRIPTION]
    for kind, values in (("title", titles), ("description", descriptions)):
        doubles = {v for v in values if values.count(v) > 1}
        if doubles:
            raise BuildError(f"Two pages share the {kind}: {sorted(doubles)}")


# --------------------------------------------------------------------------------------------------------
# Rendering Markdown
# --------------------------------------------------------------------------------------------------------


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def resolve_link(href: str, src_path: str) -> str:
    """Turn a link as written in a repository file into the right address on the site or on GitHub."""
    if href.startswith(RAW_ASSET_PREFIX):
        href, src_path = href[len(RAW_ASSET_PREFIX) :], "README.md"
    if re.match(r"^[a-z][a-z0-9+.-]*:", href):
        return href
    target, _, fragment = href.partition("#")
    path = posixpath.normpath(posixpath.join(posixpath.dirname(src_path), target)) if target else src_path
    if path.startswith(".."):
        raise BuildError(f"{src_path}: the link {href} leaves the repository")
    full = ROOT / path
    if not full.exists():
        raise BuildError(f"{src_path}: the link {href} points to {path}, which does not exist")
    if path.endswith(".md") and full.is_file() and fragment and source(path).by_slug(fragment) is None:
        raise BuildError(f"{src_path}: the link {href} names an anchor that {path} does not have")
    if fragment and (path, fragment) in ANCHORS:
        return ANCHORS[(path, fragment)]
    if path == "README.md":
        if not fragment:
            return BASE_PATH
        if fragment in README_ALIASES:
            return README_ALIASES[fragment]
        head = source(path).by_slug(fragment)
        raise BuildError(f"{src_path}: no page shows the README heading “{head.text if head else fragment}”")
    if path in FILE_PAGES and not fragment:
        return FILE_PAGES[path]
    if path in FILE_PAGES:
        raise BuildError(f"{src_path}: the anchor in {href} is not on the page for {path}")
    kind = "tree" if full.is_dir() else "blob"
    return f"{REPO_URL}/{kind}/main/{path}" + (f"#{fragment}" if fragment else "")


def image_tag(src: str, alt: str, width: str | None, src_path: str) -> str:
    """An <img> for a picture from the repository, served from the site itself with its real proportions."""
    if src.startswith(RAW_ASSET_PREFIX):
        path = src[len(RAW_ASSET_PREFIX) :]
    else:
        path = posixpath.normpath(posixpath.join(posixpath.dirname(src_path), src))
    if path not in IMAGES:
        raise BuildError(f"{src_path}: the picture {src} is not in IMAGES in site/build.py")
    name, w, h = IMAGES[path]
    shown = min(int(width), w) if width and width.isdigit() else w
    return (
        f'<img src="{BASE_PATH}media/{name}" alt="{esc(alt)}" width="{shown}" height="{round(h * shown / w)}" '
        'loading="lazy" decoding="async">'
    )


def fix_html(fragment: str, src_path: str) -> str:
    """Raw HTML inside Markdown: local pictures, working links, no presentational attributes."""

    def img(match: re.Match[str]) -> str:
        attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', match.group(0)))
        return image_tag(attrs.get("src", ""), html.unescape(attrs.get("alt", "")), attrs.get("width"), src_path)

    def link(match: re.Match[str]) -> str:
        return f'href="{esc(resolve_link(html.unescape(match.group(1)), src_path))}"'

    fragment = re.sub(r"&(?![a-zA-Z#]\w*;)", "&amp;", fragment)
    fragment = re.sub(r"<img\b[^>]*>", img, fragment)
    fragment = re.sub(r'href="([^"]*)"', link, fragment)
    return re.sub(r'\salign="center"', ' class="center"', fragment)


def render_code(code: str, lang: str) -> str:
    try:
        body = highlight(code, get_lexer_by_name(lang), _FORMATTER) if lang else esc(code)
    except ClassNotFound:
        body = esc(code)
    label = f' data-lang="{esc(lang)}"' if lang else ""
    return f'<div class="code"{label}><pre><code>{body.rstrip()}</code></pre></div>\n'


_NODE = r'(\w+)(?:\["([^"]*)"\])?'
_EDGE = re.compile(
    rf"^{_NODE}\s*"
    r'(?:(--)\s*(?:"([^"]*)"|([^">-][^>]*?))\s*-->|(-->)|(-\.)\s*(?:"([^"]*)"|([^">.][^>]*?))\s*\.->)'
    rf"\s*{_NODE}$"
)


def render_flowchart(code: str, where: str) -> str:
    """A Mermaid flowchart as plain HTML: the parts, then every connection as one line.

    Only the small subset used in this repository is understood; anything else stops the build.
    """
    labels: dict[str, str] = {}
    groups: list[tuple[str, list[str]]] = [("", [])]
    edges: list[tuple[str, str, str, bool]] = []
    current = 0

    def node(name: str, label: str | None) -> str:
        if name not in labels:
            groups[current][1].append(name)
        if label or name not in labels:
            labels[name] = label or labels.get(name) or name
        return name

    lines = [ln.strip() for ln in code.strip().splitlines() if ln.strip()]
    if not lines or not lines[0].startswith("flowchart"):
        raise BuildError(f"{where}: only Mermaid flowcharts can be shown")
    for line in lines[1:]:
        if m := re.match(rf"^subgraph\s+{_NODE}$", line):
            groups.append((m.group(2) or m.group(1), []))
            current = len(groups) - 1
        elif line == "end":
            current = 0
        elif m := _EDGE.match(line):
            a = node(m.group(1), m.group(2))
            b = node(m.group(10), m.group(11))
            label = m.group(4) or m.group(5) or m.group(8) or m.group(9) or ""
            edges.append((a, b, label.strip(), bool(m.group(7))))
        elif m := re.match(rf"^{_NODE}$", line):
            node(m.group(1), m.group(2))
        else:
            raise BuildError(f"{where}: this line of the diagram is not understood: {line}")

    def text(label: str) -> str:
        return esc(re.sub(r"\s*<br\s*/?>\s*", " ", label))

    out = ['<figure class="flow">']
    boxes = [g for g in groups if g[1]]
    if any(title for title, _ in boxes):
        out.append('<div class="flow-groups">')
        for title, names in boxes:
            head = f"<strong>{text(title)}</strong>" if title else ""
            items = "".join(f"<li>{text(labels[n])}</li>" for n in names)
            out.append(f'<div class="flow-group">{head}<ul>{items}</ul></div>')
        out.append("</div>")
    out.append('<ol class="flow-edges">')
    for a, b, label, dotted in edges:
        via = f'<span class="flow-via">{text(label)}</span>' if label else ""
        cls = ' class="dotted"' if dotted else ""
        out.append(
            f'<li{cls}><span class="flow-node">{text(labels[a])}</span>'
            f'<span class="flow-arrow">{via}<span aria-hidden="true">→</span><span class="sr">to</span></span>'
            f'<span class="flow-node">{text(labels[b])}</span></li>'
        )
    out.append("</ol></figure>\n")
    return "".join(out)


def render_tokens(tokens: list[Token], src_path: str) -> str:
    """Tokens to HTML, with links, pictures, tables and code blocks made fit for the site."""
    chunks: list[str] = []
    pending: list[Token] = []

    def flush() -> None:
        if pending:
            chunks.append(MD.renderer.render(pending, MD.options, {}))
            pending.clear()

    def walk(toks: list[Token]) -> None:
        for tok in toks:
            if tok.type == "link_open":
                tok.attrSet("href", resolve_link(str(tok.attrGet("href")), src_path))
            elif tok.type in ("html_inline", "html_block"):
                tok.content = fix_html(tok.content, src_path)
            elif tok.type == "image":
                tok.type, tok.content = "html_inline", image_tag(str(tok.attrGet("src")), tok.content, None, src_path)
            elif tok.type in ("th_open", "td_open") and tok.attrGet("style"):
                align = str(tok.attrGet("style")).split(":")[-1].strip()
                tok.attrs = {"class": f"ta-{align}"}
            if tok.type == "th_open":
                tok.attrSet("scope", "col")
            if tok.children:
                walk(tok.children)

    walk(tokens)
    in_table = False
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.type in ("table_open", "table_close"):
            in_table = tok.type == "table_open"
        if in_table and tok.type == "inline":
            # Commands in a narrow column may wrap between words, but never inside an option such as --http.
            for child in tok.children or []:
                if child.type == "code_inline" and " " in child.content:
                    words = "</span> <span>".join(esc(w) for w in child.content.split(" "))
                    child.type, child.content = "html_inline", f"<code><span>{words}</span></code>"
        if tok.type == "fence":
            flush()
            lang = tok.info.strip().split()[0] if tok.info.strip() else ""
            chunks.append(
                render_flowchart(tok.content, src_path) if lang == "mermaid" else render_code(tok.content, lang)
            )
        elif tok.type == "table_open":
            flush()
            heads = []
            j = i
            while tokens[j].type != "thead_close":
                if tokens[j].type == "inline":
                    heads.append(inline_text(tokens[j]))
                j += 1
            label = "Table: " + ", ".join(h for h in heads if h) if any(heads) else "Table"
            if heads and not heads[0]:
                row_headers(tokens, i)
            chunks.append(f'<div class="table-wrap" role="group" aria-label="{esc(label)}" tabindex="0">')
            pending.append(tok)
        elif tok.type == "table_close":
            pending.append(tok)
            flush()
            chunks.append("</div>\n")
        else:
            pending.append(tok)
        i += 1
    flush()
    return "".join(chunks)


def row_headers(tokens: list[Token], start: int) -> None:
    """A table whose first column names the rows (its head cell is empty): make those cells row headers."""
    cell = 0
    for tok in tokens[start:]:
        if tok.type == "table_close":
            break
        if tok.type == "tr_open":
            cell = 0
        elif tok.type in ("th_open", "td_open"):
            cell += 1
            if cell == 1:
                tok.tag = "td" if tok.type == "th_open" else "th"
                tok.attrs = {k: v for k, v in tok.attrs.items() if k != "scope"}
                if tok.tag == "th":
                    tok.attrSet("scope", "row")
        elif tok.type in ("th_close", "td_close") and cell == 1:
            tok.tag = "td" if tok.type == "th_close" else "th"


@dataclass
class Prepared:
    part: Part
    tokens: list[Token]


def prepare(page: Page) -> list[Prepared]:
    """Parse a page's parts, settle heading levels and ids, and note where every GitHub anchor now lives."""
    used: set[str] = set()
    prepared: list[Prepared] = []
    for part in page.parts:
        src = source(part.source)
        start, end = part_lines(part)
        by_line = {h.line: h for h in src.headings}
        tokens = MD.parse("\n".join(src.lines[start:end]))
        levels = [int(t.tag[1]) for t in tokens if t.type == "heading_open"]
        top = min(levels, default=2)
        # A lead part hangs directly under the page's h1; any other part starts at h2.
        shift = (1 if part.lead else 2) - top
        kept: list[Token] = []
        dropped_top = False
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if tok.type != "heading_open":
                kept.append(tok)
                i += 1
                continue
            assert tok.map is not None
            head = by_line[tok.map[0] + start]
            level = int(tok.tag[1])
            if part.lead and level == top and not dropped_top:
                dropped_top = True
                ANCHORS[(part.source, head.slug)] = page.path
                i += 3
                continue
            inline = tokens[i + 1]
            text = clean_heading(inline_text(inline))
            if inline.children and inline.children[0].type == "text":
                inline.children[0].content = clean_heading(inline.children[0].content)
            ident = base = site_id(text)
            n = 1
            while ident in used:
                ident = f"{base}-{n}"
                n += 1
            used.add(ident)
            new = min(level + shift, 6)
            tok.tag = tokens[i + 2].tag = f"h{new}"
            tok.attrSet("id", ident)
            ANCHORS[(part.source, head.slug)] = f"{page.path}#{ident}"
            if new == 2:
                page.toc.append((ident, text))
            kept.extend(tokens[i : i + 3])
            i += 3
        prepared.append(Prepared(part, kept))
    return prepared


def readme_table(anchor: str, index: int = 0) -> str:
    """One table of a README section as HTML, for the landing page."""
    part = readme(anchor)
    start, end = part_lines(part)
    tokens = MD.parse("\n".join(source("README.md").lines[start:end]))
    opens = [i for i, t in enumerate(tokens) if t.type == "table_open"]
    closes = [i for i, t in enumerate(tokens) if t.type == "table_close"]
    if index >= len(opens):
        raise BuildError(f"README.md: table {index + 1} of the section #{anchor} is gone")
    return render_tokens(tokens[opens[index] : closes[index] + 1], "README.md")


# --------------------------------------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------------------------------------


def read_version() -> str:
    text = (ROOT / "iphone_mcp" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'^__version__\s*=\s*"([^"]+)"', text, re.M)
    if not match:
        raise BuildError("iphone_mcp/__init__.py: __version__ not found")
    return match.group(1)


def last_modified(paths: list[str]) -> str:
    """Date of the last commit that touched one of the paths (today for files not committed yet)."""
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "log", "-1", "--format=%cs", "--", *paths],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        out = ""
    dirty = subprocess.run(
        ["git", "-C", str(ROOT), "status", "--porcelain", "--", *paths], capture_output=True, text=True
    ).stdout.strip()
    return out if out and not dirty else date.today().isoformat()


def fill(template: str, values: dict[str, str]) -> str:
    """Replace {{name}} in a template; an unknown name stops the build."""

    def sub(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in values:
            raise BuildError(f"template: nothing known as {{{{{key}}}}}")
        return values[key]

    return re.sub(r"\{\{\s*([a-z0-9_]+)\s*\}\}", sub, template)


def json_ld(data: object) -> str:
    text = json.dumps(data, ensure_ascii=False, indent=None).replace("<", "\\u003c")
    return f'<script type="application/ld+json">{text}</script>'


def strip_tags(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", text))


def absolute(path: str) -> str:
    return BASE_URL + path


def head_meta(title: str, description: str, path: str, kind: str, extra: str = "") -> str:
    url = absolute(path)
    image = absolute(BASE_PATH + OG_IMAGE)
    return "\n".join(
        [
            f"<title>{esc(title)}</title>",
            f'<meta name="description" content="{esc(description)}">',
            f'<link rel="canonical" href="{url}">',
            f'<meta property="og:type" content="{kind}">',
            f'<meta property="og:site_name" content="{SITE_NAME}">',
            f'<meta property="og:title" content="{esc(title)}">',
            f'<meta property="og:description" content="{esc(description)}">',
            f'<meta property="og:url" content="{url}">',
            f'<meta property="og:image" content="{image}">',
            '<meta property="og:image:width" content="1200">',
            '<meta property="og:image:height" content="630">',
            f'<meta property="og:image:alt" content="{esc(OG_IMAGE_ALT)}">',
            '<meta name="twitter:card" content="summary_large_image">',
            f'<meta name="twitter:title" content="{esc(title)}">',
            f'<meta name="twitter:description" content="{esc(description)}">',
            f'<meta name="twitter:image" content="{image}">',
            f'<meta name="twitter:image:alt" content="{esc(OG_IMAGE_ALT)}">',
            extra,
        ]
    ).strip()


def doc_nav(current: str) -> str:
    out = []
    for group, pages in GROUPS:
        out.append(f'<div class="nav-group"><p class="nav-title">{esc(group)}</p><ul>')
        for page in pages:
            here = ' aria-current="page"' if page.slug == current else ""
            out.append(f'<li><a href="{page.path}"{here}>{esc(page.nav)}</a></li>')
        out.append("</ul></div>")
    return "".join(out)


def breadcrumbs(items: list[tuple[str, str]]) -> dict[str, object]:
    return {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i, "name": name, "item": absolute(path)}
            for i, (name, path) in enumerate(items, 1)
        ],
    }


def person() -> dict[str, str]:
    return {"@type": "Person", "name": AUTHOR, "url": "https://github.com/DamienDrash"}


def source_links(page: Page) -> str:
    links = [f'<a href="{REPO_URL}/blob/main/{src}">{esc(src)}</a>' for src in page.sources]
    return " and ".join(links)


# What the shared template gets on every page that is not the landing page.
PLAIN_PAGE = {"theme": THEME_DOCS, "head_extra": "", "header_extra": "", "foot_extra": ""}


def build_docs(common: dict[str, str]) -> None:
    base = (SITE / "templates" / "base.html").read_text(encoding="utf-8")
    doc = (SITE / "templates" / "doc.html").read_text(encoding="utf-8")
    prepared = {page.slug: prepare(page) for page in PAGES}  # first all anchors, then the links
    for page in PAGES:
        for part in page.parts:
            if not part.anchor:
                FILE_PAGES[part.source] = page.path
    for n, page in enumerate(PAGES):
        page.body = "".join(render_tokens(p.tokens, p.part.source) for p in prepared[page.slug])
        page.modified = last_modified(page.sources)
        toc = "".join(f'<li><a href="#{i}">{esc(t)}</a></li>' for i, t in page.toc)
        prev_page = PAGES[n - 1] if n else None
        next_page = PAGES[n + 1] if n + 1 < len(PAGES) else None
        pager = ""
        if prev_page:
            pager += f'<a class="prev" href="{prev_page.path}"><span>Previous</span>{esc(prev_page.nav)}</a>'
        if next_page:
            pager += f'<a class="next" href="{next_page.path}"><span>Next</span>{esc(next_page.nav)}</a>'
        ld = {
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "TechArticle",
                    "headline": page.h1,
                    "description": page.description,
                    "url": absolute(page.path),
                    "dateModified": page.modified,
                    "inLanguage": "en",
                    "author": person(),
                    "isPartOf": {"@type": "WebSite", "name": SITE_NAME, "url": absolute(BASE_PATH)},
                    "about": {"@type": "SoftwareApplication", "name": SITE_NAME, "url": absolute(BASE_PATH)},
                },
                breadcrumbs([(SITE_NAME, BASE_PATH), ("Documentation", f"{BASE_PATH}docs/"), (page.nav, page.path)]),
            ],
        }
        main = fill(
            doc,
            common
            | {
                "nav": doc_nav(page.slug),
                "crumb": esc(page.nav),
                "h1": esc(page.h1),
                "toc": f'<nav class="toc" aria-label="On this page"><p>On this page</p><ul>{toc}</ul></nav>'
                if len(page.toc) > 1
                else "",
                "body": page.body,
                "sources": source_links(page),
                "modified": page.modified,
                "pager": pager,
            },
        )
        title = f"{page.title} | {SITE_NAME}"
        write(
            f"docs/{page.slug}/index.html",
            fill(
                base,
                common
                | {
                    "head": head_meta(title, page.description, page.path, "article", json_ld(ld)),
                    "body_class": "docs",
                    "menu_link": '<a class="menu-link" href="#doc-nav">Menu</a>',
                    "main": main,
                    **PLAIN_PAGE,
                },
            ),
        )

    # Overview of all documentation pages
    listing = []
    for group, pages in GROUPS:
        listing.append(f'<section class="doc-index-group"><h2>{esc(group)}</h2><ul>')
        for page in pages:
            listing.append(f'<li><a href="{page.path}">{esc(page.nav)}</a><span>{esc(page.description)}</span></li>')
        listing.append("</ul></section>")
    description = (
        "Documentation of iphone-mcp: quick start, MCP tools, live mirror, Wi-Fi, Linux and Windows, remote "
        "access, configuration, safety, troubleshooting, teams, comparison and changelog."
    )
    ld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "CollectionPage",
                "name": "iphone-mcp documentation",
                "description": description,
                "url": absolute(f"{BASE_PATH}docs/"),
                "inLanguage": "en",
            },
            breadcrumbs([(SITE_NAME, BASE_PATH), ("Documentation", f"{BASE_PATH}docs/")]),
        ],
    }
    main = fill(
        (SITE / "templates" / "doc-index.html").read_text(encoding="utf-8"),
        common | {"nav": doc_nav(""), "listing": "".join(listing)},
    )
    write(
        "docs/index.html",
        fill(
            base,
            common
            | {
                "head": head_meta(
                    f"Documentation | {SITE_NAME}", description, f"{BASE_PATH}docs/", "website", json_ld(ld)
                ),
                "body_class": "docs",
                "menu_link": '<a class="menu-link" href="#doc-nav">Menu</a>',
                "main": main,
                **PLAIN_PAGE,
            },
        ),
    )


def check_landing_commands(page: str) -> None:
    """Every command shown on the hand-written landing page must stand in the README word for word."""
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for block in re.findall(r'<pre class="cmd"[^>]*><code>(.*?)</code></pre>', page, re.S):
        for line in strip_tags(block).splitlines():
            line = line.strip()
            if line and line not in text:
                raise BuildError(f"site/pages/index.html: the README no longer has this line: {line}")


def build_landing(common: dict[str, str]) -> None:
    base = (SITE / "templates" / "base.html").read_text(encoding="utf-8")
    faq = "".join(f"<details><summary>{esc(q)}</summary><p>{a}</p></details>" for q, a in FAQ)
    main = fill(
        (SITE / "pages" / "index.html").read_text(encoding="utf-8"),
        common
        | {
            "tools_table": readme_table("-tools"),
            "cost_table": readme_table("-why-iphone-mcp"),
            "platform_table": readme_table("-linux--windows", 0),
            "tested_table": readme_table("-linux--windows", 1),
            "faq": faq,
        },
    )
    check_landing_commands(main)
    url = absolute(BASE_PATH)
    ld = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "WebSite", "name": SITE_NAME, "url": url, "inLanguage": "en"},
            {
                "@type": "SoftwareApplication",
                "name": SITE_NAME,
                "description": LANDING_DESCRIPTION,
                "url": url,
                "applicationCategory": "DeveloperApplication",
                "operatingSystem": "macOS, Linux, Windows",
                "softwareVersion": common["version"],
                "softwareRequirements": "Python 3.11 or later, an iPhone with Developer Mode",
                "license": "https://spdx.org/licenses/GPL-3.0-or-later.html",
                "isAccessibleForFree": True,
                "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
                "downloadUrl": PYPI_URL,
                "installUrl": PYPI_URL,
                "releaseNotes": absolute(f"{BASE_PATH}docs/changelog/"),
                "softwareHelp": absolute(f"{BASE_PATH}docs/"),
                "image": absolute(BASE_PATH + OG_IMAGE),
                "author": person(),
                "sameAs": [REPO_URL, PYPI_URL],
            },
            {
                "@type": "FAQPage",
                "mainEntity": [
                    {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": strip_tags(a)}}
                    for q, a in FAQ
                ],
            },
        ],
    }
    verification = (
        f'<meta name="google-site-verification" content="{GOOGLE_SITE_VERIFICATION}">\n'
        f'<meta name="msvalidate.01" content="{BING_SITE_VERIFICATION}">\n'
    )
    write(
        "index.html",
        fill(
            base,
            common
            | {
                "head": head_meta(LANDING_TITLE, LANDING_DESCRIPTION, BASE_PATH, "website", verification + json_ld(ld)),
                "body_class": "landing",
                "menu_link": "",
                "main": main,
                "theme": THEME_LANDING,
                "head_extra": f'{CASUAL_PRELOAD}\n{POSTER_PRELOAD}\n<link rel="stylesheet" href="{common["landing_css"]}">\n{MOTION_SWITCH}\n'
                f'<script src="{common["landing_js"]}" defer></script>\n{FILM_PRELOAD}',
                "header_extra": WHO_CAPSULE,
                "foot_extra": MODEL_NOTE,
            },
        ),
    )


def build_extras(common: dict[str, str]) -> None:
    base = (SITE / "templates" / "base.html").read_text(encoding="utf-8")
    main = fill((SITE / "pages" / "404.html").read_text(encoding="utf-8"), common)
    head = (
        f"<title>Page not found | {SITE_NAME}</title>\n"
        '<meta name="description" content="This page does not exist. Go to the iphone-mcp documentation.">\n'
        '<meta name="robots" content="noindex">'
    )
    write(
        "404.html",
        fill(base, common | {"head": head, "body_class": "plain", "menu_link": "", "main": main} | PLAIN_PAGE),
    )

    landing_modified = last_modified(["README.md", "site/pages/index.html", "iphone_mcp/__init__.py"])
    docs_modified = max(p.modified for p in PAGES)
    urls = [(BASE_PATH, landing_modified), (f"{BASE_PATH}docs/", docs_modified)]
    urls += [(p.path, p.modified) for p in PAGES]
    rows = "".join(f"<url><loc>{absolute(p)}</loc><lastmod>{m}</lastmod></url>\n" for p, m in urls)
    write(
        "sitemap.xml",
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{rows}</urlset>\n',
    )

    lines = [
        f"# {SITE_NAME}",
        "",
        f"> {LANDING_DESCRIPTION}",
        "",
        f"Version {common['version']}. An MCP server (Model Context Protocol) written in Python, started with "
        "`uvx iphone-mcp`. It drives WebDriverAgent on a physical iPhone and offers tools such as "
        "iphone_screenshot, iphone_ui_tree, iphone_tap_text, iphone_type and iphone_batch. Licence: "
        "GPL-3.0-or-later. Not affiliated with Apple.",
        "",
    ]
    for group, pages in GROUPS:
        lines += [f"## {group}", ""]
        lines += [f"- [{p.nav}]({absolute(p.path)}): {p.description}" for p in pages]
        lines.append("")
    lines += [
        "## Source",
        "",
        f"- [GitHub repository]({REPO_URL}): source code, issues and releases",
        f"- [PyPI package]({PYPI_URL}): `uvx iphone-mcp` or `pip install iphone-mcp`",
        f"- [SKILL.md]({RAW_ASSET_PREFIX}{SKILL_PATH}): the guide for agents as plain Markdown",
        f"- [README.md]({RAW_ASSET_PREFIX}README.md): the whole manual in one Markdown file",
        "",
    ]
    write("llms.txt", "\n".join(lines))
    write(".nojekyll", "")


_written: list[str] = []


def write(rel: str, text: str) -> None:
    target = OUT / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(re.sub(r"[ \t]+$", "", text, flags=re.M), encoding="utf-8")
    _written.append(rel)


def copy_static() -> dict[str, str]:
    """Copy style, script, pictures and root files; style and script get their hash in the name."""
    names: dict[str, str] = {}
    (OUT / "static").mkdir(parents=True)
    for name in ("site.css", "site.js", "landing.css", "landing.js"):
        data = (SITE / "static" / name).read_bytes()
        stem, ext = name.rsplit(".", 1)
        hashed = f"{stem}.{hashlib.sha256(data).hexdigest()[:10]}.{ext}"
        (OUT / "static" / hashed).write_bytes(data)
        names[name] = f"{BASE_PATH}static/{hashed}"
    shutil.copytree(SITE / "static" / "fonts", OUT / "static" / "fonts")  # the stylesheet names the font by this path
    shutil.copytree(SITE / "media", OUT / "media", ignore=shutil.ignore_patterns("sources.json"))
    for item in sorted((SITE / "root").iterdir()):  # favicons, social picture; also the place for other root files
        shutil.copy2(item, OUT / item.name)
    return names


def check_media() -> None:
    """The films and pictures in site/media must have been made from the current files in assets/."""
    recorded = json.loads((SITE / "media" / "sources.json").read_text(encoding="utf-8"))
    for path, digest in recorded.items():
        if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != digest:
            raise BuildError(f"{path} has changed. Run site/dev/make-assets.sh to renew site/media.")
    for item in sorted([*(SITE / "media").iterdir(), *(SITE / "root").iterdir()]):
        if item.stat().st_size == 0:
            raise BuildError(f"{item.relative_to(ROOT)} is empty. Run site/dev/make-assets.sh.")


# --------------------------------------------------------------------------------------------------------
# Checks on the finished pages
# --------------------------------------------------------------------------------------------------------


class PageCheck(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []
        self.links: list[str] = []
        self.resources: list[str] = []
        self.headings: list[int] = []
        self.json_ld: list[str] = []
        self.images_without_size: list[str] = []
        self._in_ld = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        if "id" in a:
            self.ids.append(a["id"])
        if tag == "a" and "href" in a:
            self.links.append(a["href"])
        if tag in ("img", "script", "source", "video", "iframe", "audio"):
            self.resources += [a[k] for k in ("src", "poster") if a.get(k)]
        if tag == "link" and a.get("rel") != "canonical":
            self.resources.append(a.get("href", ""))
        if tag == "img" and not (a.get("width") and a.get("height")):
            self.images_without_size.append(a.get("src", ""))
        if re.fullmatch(r"h[1-6]", tag):
            self.headings.append(int(tag[1]))
        self._in_ld = tag == "script" and a.get("type") == "application/ld+json"

    def handle_endtag(self, tag: str) -> None:
        self._in_ld = False

    def handle_data(self, data: str) -> None:
        if self._in_ld:
            self.json_ld.append(data)


def check_output() -> None:
    """No broken internal link or anchor, nothing loaded from elsewhere, one h1, headings in order."""
    pages: dict[str, PageCheck] = {}
    for rel in _written:
        if rel.endswith(".html"):
            check = PageCheck()
            check.feed((OUT / rel).read_text(encoding="utf-8"))
            pages[rel] = check
    problems: list[str] = []
    if not (OUT / OG_IMAGE).is_file():
        problems.append(f"{OG_IMAGE} is missing; run site/dev/make-assets.sh")
    for rel, check in pages.items():
        doubles = {i for i in check.ids if check.ids.count(i) > 1}
        if doubles:
            problems.append(f"{rel}: ids used twice: {sorted(doubles)}")
        if check.headings.count(1) != 1:
            problems.append(f"{rel}: needs exactly one h1, has {check.headings.count(1)}")
        for before, after in zip(check.headings, check.headings[1:], strict=False):
            if after > before + 1:
                problems.append(f"{rel}: heading h{after} follows h{before}")
        for res in check.resources:
            if not res.startswith(BASE_PATH):
                problems.append(f"{rel}: loads {res}, which is not part of the site")
            elif not (OUT / res[len(BASE_PATH) :]).is_file():
                problems.append(f"{rel}: {res} is missing")
        problems += [f"{rel}: picture without width and height: {src}" for src in check.images_without_size]
        for block in check.json_ld:
            try:
                json.loads(block)
            except ValueError as exc:
                problems.append(f"{rel}: structured data is not valid JSON ({exc})")
        for href in check.links:
            if href.startswith("#"):
                target, fragment = rel, href[1:]
            elif href.startswith(BASE_PATH):
                path, _, fragment = href[len(BASE_PATH) :].partition("#")
                target = path + "index.html" if path.endswith("/") or not path else path
            elif re.match(r"^(https://|mailto:)", href):
                continue
            else:
                problems.append(f"{rel}: link {href} is neither inside the site nor a full https address")
                continue
            if not (OUT / target).is_file():
                problems.append(f"{rel}: link {href} leads to no page")
            elif fragment and target in pages and fragment not in pages[target].ids:
                problems.append(f"{rel}: link {href} names an anchor the page does not have")
    if problems:
        raise BuildError("The finished pages have problems:\n  " + "\n  ".join(problems))


def main() -> int:
    try:
        check_mapping()
        check_media()
        if OUT.exists():
            shutil.rmtree(OUT)
        static = copy_static()
        version = read_version()
        common = {
            "base": BASE_PATH,
            "css": static["site.css"],
            "js": static["site.js"],
            "landing_css": static["landing.css"],
            "landing_js": static["landing.js"],
            "version": version,
            "repo": REPO_URL,
            "pypi": PYPI_URL,
            "sponsor": SPONSOR_URL,
            "year": str(date.today().year),
        }
        build_docs(common)
        build_landing(common)
        build_extras(common)
        check_output()
    except BuildError as exc:
        print(f"site/build.py: {exc}", file=sys.stderr)
        return 1
    print(f"Built {len(_written)} files for iphone-mcp {version} in {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
