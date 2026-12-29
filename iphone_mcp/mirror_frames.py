# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The shape of each iPhone for the live mirror: corners, border, camera cut-out and where its buttons sit.

These are measurements in points; the page draws the frame from them, no pictures of Apple's are used. A model
that is missing here gets a frame derived from its screen size, so a new iPhone never looks broken, just plain.
"""

from __future__ import annotations

from typing import Any, NamedTuple


class Style(NamedTuple):
    border: tuple[int, int, int, int]  # top, right, bottom, left
    cutout: str  # "island", "notch", "hole" or "" (home button)
    cutout_size: tuple[int, int]
    buttons: tuple[tuple[str, str, int, int], ...]  # name, edge, distance from the edge's start, length


def _side_buttons(mute: int, up: int, down: int, power: int, lengths: tuple[int, int, int]) -> tuple:
    """Mute or action button and volume on the left, side button on the right, as on every iPhone but the Duo."""
    small, volume, side = lengths
    return (
        ("mute", "left", mute, small),
        ("volume-up", "left", up, volume),
        ("volume-down", "left", down, volume),
        ("lock", "right", power, side),
    )


ISLAND = (126, 37)
STYLES = {
    "home": Style((111, 28, 111, 28), "", (0, 0), _side_buttons(114, 188, 269, 188, (32, 62, 62))),
    "x": Style((29,) * 4, "notch", (223, 30), _side_buttons(147, 217, 306, 240, (35, 69, 113))),
    "11": Style((29,) * 4, "notch", (246, 33), _side_buttons(131, 194, 275, 216, (35, 64, 105))),
    "12mini": Style((22,) * 4, "notch", (242, 34), _side_buttons(138, 206, 297, 229, (32, 72, 117))),
    "12": Style((22,) * 4, "notch", (222, 32), _side_buttons(143, 207, 291, 230, (32, 72, 117))),
    "12max": Style((22,) * 4, "notch", (222, 32), _side_buttons(186, 249, 333, 272, (32, 66, 105))),
    "13mini": Style((22,) * 4, "notch", (176, 34), _side_buttons(138, 206, 297, 229, (32, 72, 117))),
    "13": Style((22,) * 4, "notch", (176, 34), _side_buttons(143, 207, 291, 230, (32, 72, 117))),
    "13max": Style((22,) * 4, "notch", (176, 34), _side_buttons(186, 249, 333, 272, (32, 66, 105))),
    "14pro": Style((21,) * 4, "island", ISLAND, _side_buttons(174, 239, 324, 284, (35, 68, 108))),
    "14promax": Style((20,) * 4, "island", ISLAND, _side_buttons(173, 237, 322, 282, (35, 69, 109))),
    "15pro": Style((18,) * 4, "island", ISLAND, _side_buttons(160, 221, 300, 262, (34, 64, 101))),
    "15promax": Style((18,) * 4, "island", ISLAND, _side_buttons(175, 255, 345, 270, (34, 64, 101))),
    "16promax": Style((18,) * 4, "island", ISLAND, _side_buttons(180, 268, 354, 293, (34, 64, 101))),
    "16e": Style((22,) * 4, "notch", (176, 34), _side_buttons(160, 221, 300, 262, (32, 72, 117))),
    "duo-closed": Style(
        (14, 22, 14, 26),
        "hole",
        (37, 37),
        (("volume-down", "top", 236, 66), ("volume-up", "top", 316, 66), ("lock", "right", 202, 113)),
    ),
    "duo-open": Style(
        (17,) * 4,
        "hole",
        (37, 37),
        (("volume-up", "left", 114, 63), ("volume-down", "left", 188, 63), ("lock", "top", 196, 107)),
    ),
}

R47, R53, R55, R62 = (47,) * 4, (53,) * 4, (55,) * 4, (62,) * 4
# ProductType: one entry per screen (style, width and height in pixels, scale, corners from top left clockwise)
Screen = tuple[str, int, int, int, tuple[int, int, int, int]]
_BY_STYLE: list[tuple[Screen, tuple[str, ...]]] = [
    (("home", 750, 1334, 2, (0,) * 4), ("iPhone12,8", "iPhone14,6")),
    (("11", 828, 1792, 2, (41,) * 4), ("iPhone11,8", "iPhone12,1")),
    (("x", 1125, 2436, 3, (39,) * 4), ("iPhone11,2", "iPhone12,3")),
    (("x", 1242, 2688, 3, (39,) * 4), ("iPhone11,4", "iPhone11,6", "iPhone12,5")),
    (("12mini", 1080, 2340, 3, (44,) * 4), ("iPhone13,1",)),
    (("12", 1170, 2532, 3, R47), ("iPhone13,2", "iPhone13,3")),
    (("12max", 1284, 2778, 3, R53), ("iPhone13,4",)),
    (("13mini", 1080, 2340, 3, (44,) * 4), ("iPhone14,4",)),
    (("13", 1170, 2532, 3, R47), ("iPhone14,2", "iPhone14,5", "iPhone14,7")),
    (("13max", 1284, 2778, 3, R53), ("iPhone14,3", "iPhone14,8")),
    (("14pro", 1179, 2556, 3, R55), ("iPhone15,2", "iPhone15,4")),
    (("14promax", 1290, 2796, 3, R55), ("iPhone15,3", "iPhone15,5")),
    (("15pro", 1179, 2556, 3, R55), ("iPhone16,1", "iPhone17,3")),
    (("15promax", 1290, 2796, 3, R55), ("iPhone16,2", "iPhone17,4")),
    (("15pro", 1206, 2622, 3, R62), ("iPhone17,1", "iPhone18,1", "iPhone18,3", "iPhone19,2")),
    (("16promax", 1320, 2868, 3, R62), ("iPhone17,2", "iPhone18,2", "iPhone19,3")),
    (("16promax", 1260, 2736, 3, R62), ("iPhone18,4",)),
    (("16e", 1170, 2532, 3, R47), ("iPhone17,5", "iPhone18,5")),
    (("duo-closed", 1398, 2034, 3, (8, 59, 59, 8)), ("iPhone19,4",)),
    (("duo-open", 2007, 2853, 3, R55), ("iPhone19,4",)),
]
SCREENS: dict[str, list[Screen]] = {}
for _screen, _products in _BY_STYLE:
    for _product in _products:
        SCREENS.setdefault(_product, []).append(_screen)


def frames(product: str | None) -> list[dict[str, Any]]:
    """The frames of a model for the page, one per screen; empty for a model that is not listed."""
    return [
        {"width": width, "height": height, "scale": scale, "corners": corners, **STYLES[style]._asdict()}
        for style, width, height, scale, corners in SCREENS.get(product or "", [])
    ]
