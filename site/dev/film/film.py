# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Renders the scroll film of the landing page from the studio's phone.blend (read only, never saved).

One timeline, two cuts: `desktop` (16:10) and `mobile` (1:2 portrait). Every channel (camera orbit, lens
shift, explode, light rotation, depth of field, part lifts) is keyed in CUTS and interpolated with a
monotone cubic, so the camera never overshoots and scrubbing backwards is the same film reversed.

  python film.py --cut desktop --out OUT [--frames A-B | --list 0,30] [--scale 0.25] [--samples 40]
  python film.py --cut desktop --out OUT --track-only      # track.json only
  python film.py --cut desktop --out OUT --layers --list 162,164   # the groups of parts in front of each letter
                                                                  # of the giant word, as l####_K.png

Frames are transparent PNGs (the page shows through, also through lone glass panes). track.json says, per
frame, where the display and the body outline land in the picture (for the live recording and the glowing
edge the page lays over the frames) and where each part is (for the labels). Frames marked `live` are
rendered with the display off: the page plays the real recording there.
"""

import argparse
import json
import math
import os
import sys
import time

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Quaternion, Vector

STUDIO = os.environ.get("STUDIO") or os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "studio")
)
sys.path.insert(0, STUDIO)

CH = [
    "t",
    "az",
    "el",
    "dist",
    "tx",
    "ty",
    "tz",
    "sx",
    "sy",
    "explode",
    "light",
    "fstop",
    "tilt",
    "clear",
    "port",
    "batt",
    "spread",
    "lum",
]
# rear parts that travel on, past the camera, while `clear` goes to 1 (they would hide the board macro)
CLEAR_PARTS = ["BackGlass", "LensRings", "CameraModule", "MagSafeRing", "WirelessCoil", "Screws", "Battery"]
CLEAR_TRAVEL = 34.0  # cm along the depth axis
PORT_DROP, BATT_RISE = -4.2, 6.0  # cm: the port sinks out of the open stack, the battery rises out of it
# The giant word of the page stands between the layers of the open stack, one letter per gap. LAYERS lists the
# groups of parts from the back to the front; letter k stands between group k and group k + 1.
LAYERS = [
    ["BackGlass", "LensRings"],
    ["MagSafeRing", "WirelessCoil", "Screws"],
    ["CameraModule", "Battery", "TapticEngine", "SpeakerModule", "LogicBoard", "USBCPort"],
    ["Frame", "SIMTray"],
    ["HeatSpreader", "EarpieceSpeaker", "FrontSensors"],
    ["DisplayFlex", "OLEDPanel"],
    ["CoverGlass"],
]
SCREEN_HALF = (3.662, 7.932)  # display half size in the OLED panel's own space (cm)
SCREEN_Y = -0.032
BODY_HALF = (3.88, 8.15)
RIM_WATTS = 200.0  # two strip lights behind the phone that follow the camera: they draw both edges on black
GLASS_IOR = 1.25  # cover glass with an anti-reflective coat: soft boxes mirror as a sheen, not a white sheet
# The light of the open stack. The studio's rig is made for the closed phone; taken apart, its parts catch the
# soft boxes full on and wash out. Every value below is blended in with the explode value, so the light never
# jumps: the closed phone keeps the studio's light unchanged.
LOOK = {
    "rim_open": 0.15,  # share of the rim strips that is left when the stack is open
    "exposure_open": 0.0,  # stops
    "env_open": 1.0,  # factor on the environment's strength
    # factor per soft box of the studio's rig: the two strips that light the faces flat nearly go out, the key
    # that grazes them carries the picture
    "lights_open": {
        "Key": 2.2,
        "Top": 1.5,
        "StripL": 0.1,
        "StripR": 0.1,
        "BackKey": 1.5,
        "EdgeBackLeft": 1.5,
        "EdgeFrontRight": 1.5,
    },
    "glass_tint": 1.0,  # base colour of the cover glass (1 = clear)
    # the one soft box of the rig that may mirror in the cover glass (the hero's sheen); any other turns the
    # lone pane into a white sheet at some angle of the orbit
    "glass_lights": ["Sheen"],
    # one strip light that only the lone cover glass sees, placed where the pane mirrors it into the camera:
    # its one reflection. Radiance, distance from the pane, size, roll, and where on the pane it lies (cm)
    "sheen": 0.32,
    "sheen_dist": 60.0,
    "sheen_size": [2.2, 80.0],
    "sheen_roll": 25.0,
    "sheen_at": [1.5, 0.0],
    "mats": {},  # material name -> {input name: value}, set on the Principled BSDF
}
if os.environ.get("FILM_LOOK"):
    LOOK.update(json.loads(os.environ["FILM_LOOK"]))
# The word of the page stands in the open stack. For it the groups of LAYERS move further apart until the gaps
# between them are `gap` cm wide (channel `spread`), and each gap takes one letter (the cut's "word"):
# in the wide cut the letters stand upright and face the camera, `side` cm towards the part behind them so the
# part in front covers less; in the upright cut, where the stack lies flat, they lie on the layer below them,
# `back` cm away from the camera so the layer above covers their top.
GROUP_SPAN = [(10.4, 10.4), (6.5, 8.7), (1.7, 5.1), (-0.4, 0.4), (-5.6, -3.5), (-8.4, -6.8), (-10.6, -10.6)]


def K(
    name,
    t,
    az,
    el,
    dist,
    target=(0, 0, 0),
    shift=(0, 0),
    explode=0.0,
    light=0.0,
    fstop=64,
    tilt=0.0,
    clear=0.0,
    port=0.0,
    batt=0.0,
    spread=0.0,
    lum=1.0,
):
    return name, [t, az, el, dist, *target, *shift, explode, light, fstop, tilt, clear, port, batt, spread, lum]


# az 0 = straight on the front glass, positive = the camera moves to the phone's right-hand side, 180 = behind.
# dist in cm. shift = lens shift (fraction of the frame width): negative x puts the phone right of centre.
CUTS = {
    "desktop": {
        "res": (1600, 1000),
        "word": {"glyphs": "HANDS?", "gap": 5.8, "size": 8.8, "side": -1.3},
        "keys": [
            # hero: three-quarter front; the page plays the recording on the dark display
            K("hero", 0, 28, 5, 90, (0, 0, 0.2), (-0.215, 0.0), 0.0, -40),
            K("", 8, 25, 5, 88, (0, 0, 0.2), (-0.215, 0.0), 0.0, -30),
            # touch: down the glass to the keys, the green ring of a tap on the 4
            K("keys", 34, -25, 30, 22, (-1.0, -0.41, -3.6), (-0.30, 0.0), 0.0, 0, 5.6),
            # across the keys, sinking below the edge
            K("edge", 58, 10, -22, 20, (-1.4, -0.41, -5.2), (-0.30, 0.0), 0.0, 0, 5.6),
            # where do the hands go: the port
            K("port", 82, 28, -60, 17, (0.0, 0.0, -8.1), (-0.24, 0.0), 0.0, 0, 8),
            # so we took one apart: pull back, the seam opens, the layers leave
            K("seam", 104, 50, 8, 92, (0, 0.2, 0), (-0.13, 0.0), 0.06, 0),
            K("half", 128, 52, 11, 108, (0, 0.6, 0), (-0.17, 0.0), 0.55, -10),
            K("apart", 150, 54, 13, 122, (0, 0.8, 0), (-0.19, 0.0), 1.0, -20),
            # the word: the layers move further apart, the camera steps back until the stack fills the picture
            K("word", 166, 64, 9, 150, (0, 1.8, 0), (-0.005, -0.018), 1.0, -24, spread=1.0),
            # and together again, on to what carries the hands: port and battery leave the stack
            K("hands", 180, 61, 12, 120, (0, 0.8, 0), (-0.19, 0.0), 1.0, -24),
            K("lift1", 192, 64, 12, 119, (0, 0.8, 0), (-0.19, 0.0), 1.0, -26, port=1.0),
            K("lift2", 204, 67, 12, 118, (0, 0.8, 0), (-0.19, 0.0), 1.0, -28, port=1.0, batt=1.0),
            # your device, your signature: in to the logic board from behind
            K("board", 230, 130, 14, 15, (-2.0, 2.45, 4.7), (-0.30, 0.0), 1.0, 60, 5.6, clear=1.0),
            K("", 238, 166, 17, 80, (0, 1.5, 2), (-0.16, 0.0), 1.0, 30, clear=0.5),
            # adds no part: seen from behind, about to close
            K("behind", 248, 195, 12, 106, (0, 0.8, 0), (-0.17, 0.0), 0.92, 45),
            # same phone, new hands: it closes while the camera passes its side (the light is turned down there:
            # the bare band would mirror the strips), then home to the front
            K("", 261, 250, 9, 104, (0, 0.3, 0), (-0.19, 0.0), 0.30, 60, lum=0.7),
            K("shut", 270, 292, 5, 100, (0, 0, 0), (-0.20, 0.0), 0.0, 230, lum=0.45),
            K("front", 282, 345, 3, 100, (0, 0, 0), (-0.20, 0.0), 0.0, 340),
            K("end", 292, 360, 0, 100, (0, 0, 0), (-0.20, 0.0), 0.0, 360),
        ],
    },
    # Portrait: the phone lies back and comes apart upwards, so the stack fills a tall screen.
    "mobile": {
        "res": (640, 1280),
        "word": {"glyphs": "?SDNAH", "gap": 5.2, "lie": (16.0, 9.6), "back": 0.6, "lift": 0.3},
        # the top light would wash out the faces that look up
        "look": {
            "lights_open": {
                "Key": 2.2,
                "Top": 0.3,
                "StripL": 0.1,
                "StripR": 0.1,
                "BackKey": 1.5,
                "EdgeBackLeft": 1.5,
                "EdgeFrontRight": 1.5,
            },
        },
        "keys": [
            K("hero", 0, 24, 5, 94, (0, 0, 0.2), (0, -0.17), 0.0, 180),
            K("", 8, 22, 5, 90, (0, 0, 0.2), (0, -0.17), 0.0, 180),
            K("keys", 34, -25, 30, 27, (0.6, -0.41, -3.6), (0, -0.12), 0.0, 180, 5.6),
            K("edge", 58, 8, -20, 23, (-0.2, -0.41, -5.2), (0, -0.12), 0.0, 180, 5.6),
            K("port", 82, 28, -64, 20, (0.0, 0.0, -8.1), (0, -0.12), 0.0, 180, 8),
            K("seam", 104, 30, 12, 96, (0, 0, 0), (0, -0.12), 0.06, 180, 64, -40),
            K("half", 128, 30, 22, 128, (0, 0, 0), (0, -0.15), 0.55, 150, 64, -90),
            K("apart", 150, 30, 25, 138, (0, 0, 0), (0, -0.17), 1.0, 150, 64, -90),
            K("word", 166, 33, 31, 178, (0, 0, 0), (0, -0.15), 1.0, 150, 64, -90, spread=1.0),
            K("hands", 180, 36, 25, 136, (0, 0, 0), (0, -0.17), 1.0, 150, 64, -90),
            K("lift1", 192, 39, 25, 135, (0, 0, 0), (0, -0.17), 1.0, 150, 64, -90, port=1.0),
            K("lift2", 204, 42, 25, 134, (0, 0, 0), (0, -0.17), 1.0, 150, 64, -90, port=1.0, batt=1.0),
            K("board", 230, 157, 20, 19, (-2.0, 2.45, 5.3), (0, -0.12), 1.0, 150, 5.6, 0, clear=1.0),
            K("", 238, 166, 17, 84, (0, 1.5, 2), (0, -0.12), 1.0, 100, 64, 0, clear=0.5),
            K("behind", 248, 195, 12, 116, (0, 0.8, 0), (0, -0.12), 0.92, 45, 64, 0),
            K("", 261, 250, 9, 120, (0, 0.3, 0), (0, -0.13), 0.30, 87, 64, 0, lum=0.6),
            K("shut", 270, 292, 5, 100, (0, 0, 0), (0, -0.16), 0.0, 300, 64, 0, lum=0.35),
            K("front", 282, 345, 3, 94, (0, 0, 0), (0, -0.17), 0.0, 340, 64, 0),
            K("end", 292, 360, 0, 92, (0, 0, 0), (0, -0.17), 0.0, 360, 64, 0),
        ],
    },
}
LIVE_UNTIL = 6  # the first frames and the frames after the phone has closed again are rendered display-off


def pchip(xs, ys, x):
    """Monotone cubic interpolation (Fritsch-Carlson) of one channel."""
    xs = np.asarray(xs, float)
    ys = np.asarray(ys, float)
    h = np.diff(xs)
    d = np.diff(ys) / h
    m = np.zeros_like(ys)
    for i in range(1, len(xs) - 1):
        if d[i - 1] * d[i] > 0:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    i = int(np.clip(np.searchsorted(xs, x) - 1, 0, len(xs) - 2))
    t = (x - xs[i]) / h[i]
    h00, h10 = 2 * t**3 - 3 * t**2 + 1, t**3 - 2 * t**2 + t
    h01, h11 = -2 * t**3 + 3 * t**2, t**3 - t**2
    return h00 * ys[i] + h10 * h[i] * m[i] + h01 * ys[i + 1] + h11 * h[i] * m[i + 1]


def smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def spread_shifts(gap):
    """How far each group of LAYERS travels on top of its exploded place when `spread` is 1 (the frame stays)."""
    sh = [0.0] * len(LAYERS)
    for g in (2, 1, 0):
        sh[g] = sh[g + 1] + gap - (GROUP_SPAN[g][0] - GROUP_SPAN[g + 1][1])
    for g in (4, 5, 6):
        sh[g] = sh[g - 1] - gap + (GROUP_SPAN[g - 1][0] - GROUP_SPAN[g][1])
    return sh


def state(cut, f):
    keys = np.array([k[1] for k in CUTS[cut]["keys"]], float)
    s = {c: float(pchip(keys[:, 0], keys[:, i], f)) for i, c in enumerate(CH)}
    s["explode"] = 0.0 if s["explode"] < 0.002 else min(1.0, s["explode"])
    s["spread"] = 0.0 if s["spread"] < 0.002 else min(1.0, s["spread"])
    return s


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cut", default="desktop")
    ap.add_argument("--out", required=True)
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--samples", type=int, default=40)
    ap.add_argument("--frames", default=None, help="A-B (inclusive)")
    ap.add_argument("--step", type=int, default=1)
    ap.add_argument("--list", default=None, help="comma separated frames instead of a range")
    ap.add_argument("--layers", action="store_true", help="render the groups of LAYERS 1.. on their own (l####_K.png)")
    ap.add_argument(
        "--looks", default=None, help="test: JSON file {name: LOOK overrides}; renders every frame per look"
    )
    ap.add_argument("--track-only", action="store_true")
    ap.add_argument("--force", action="store_true", help="render frames that already exist again")
    ap.add_argument("--prefix", default=None)
    ap.add_argument("--screen-on", action="store_true", help="test: display lit in every frame")
    ap.add_argument("--rim", type=float, default=RIM_WATTS)
    ap.add_argument("--max-seconds", type=float, default=520, help="stop cleanly before the GPU hold gets too long")
    a = ap.parse_args(argv)
    cut = CUTS[a.cut]
    LOOK.update(cut.get("look", {}))
    if os.environ.get("FILM_LOOK"):
        LOOK.update(json.loads(os.environ["FILM_LOOK"]))
    names = {k[0]: int(k[1][0]) for k in cut["keys"] if k[0]}
    last = int(cut["keys"][-1][1][0])
    os.makedirs(a.out, exist_ok=True)
    if a.list:
        frames = [int(v) for v in a.list.split(",")]
    else:
        f0, f1 = (int(v) for v in a.frames.split("-")) if a.frames else (0, last)
        frames = list(range(f0, f1 + 1, a.step))

    bpy.ops.wm.open_mainfile(filepath=os.path.join(STUDIO, "phone.blend"))
    sc = bpy.context.scene
    root = bpy.data.objects["Phone"]
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = d.type == "METAL"
    sc.cycles.device = "GPU"
    sc.cycles.samples = a.samples
    sc.cycles.adaptive_threshold = 0.03
    sc.render.use_persistent_data = True
    w, h = cut["res"]
    sc.render.resolution_x, sc.render.resolution_y = int(round(w * a.scale)), int(round(h * a.scale))
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = True
    # The lone cover glass is rendered as a pane over black, not over nothing: a reflection brighter than the
    # pane is opaque cannot be stored in a picture with plain alpha, it would come out grey and grainy.
    sc.cycles.film_transparent_glass = False
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.render.image_settings.compression = 15

    import scene_setup

    scene_setup.use_light(sc, "dark", rig=True)
    rig = bpy.data.objects["Rig_dark"]
    world = sc.world.node_tree
    emission = bpy.data.materials["Screen"].node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
    glass_bsdf = bpy.data.materials["GlassClear"].node_tree.nodes["Principled BSDF"]
    glass_bsdf.inputs["IOR"].default_value = GLASS_IOR
    # the inner face of the pane must bend light back by the same index, or the pane turns black at flat angles
    bpy.data.materials["GlassBond"].node_tree.nodes["Refraction BSDF"].inputs["IOR"].default_value = GLASS_IOR
    sc.world.cycles_visibility.transmission = False  # through the pane the studio is black
    env = world.nodes["Env"].inputs["Strength"]
    env_base = env.default_value
    boxes = {lo.name.split("_")[-1]: (lo, lo.data.energy) for lo in rig.children}
    mats_base = {}

    def set_look():
        t = LOOK["glass_tint"]
        glass_bsdf.inputs["Base Color"].default_value = (t, t, t, 1)
        for (m, k), v in mats_base.items():
            bpy.data.materials[m].node_tree.nodes["Principled BSDF"].inputs[k].default_value = v
        for m, vals in LOOK["mats"].items():
            b = bpy.data.materials[m].node_tree.nodes["Principled BSDF"]
            for k, v in vals.items():
                if (m, k) not in mats_base:
                    old = b.inputs[k].default_value
                    mats_base[(m, k)] = tuple(old) if hasattr(old, "__len__") else old
                b.inputs[k].default_value = v
        # which soft boxes may mirror in the cover glass
        for name, (lo, _e) in boxes.items():
            allowed = LOOK["glass_lights"] is None or name in LOOK["glass_lights"]
            lo.light_linking.receiver_collection = None if allowed else no_glass

    cam = bpy.data.objects["Cam_Front34"].copy()
    cam.data = cam.data.copy()
    cam.name = "Cam_Film"
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.lens = 100
    cam.data.sensor_width = 36
    cam.data.sensor_fit = "HORIZONTAL"
    if h > w:  # portrait: keep the same 36 mm along the long side
        cam.data.sensor_fit = "VERTICAL"
        cam.data.sensor_height = 36
    # light linking: a collection that shuts the cover glass out of a light, and one that lets only it in
    glass_obs = [c for c in [bpy.data.objects["CoverGlass"], *bpy.data.objects["CoverGlass"].children_recursive]]
    no_glass = bpy.data.collections.new("NoGlass")
    only_glass = bpy.data.collections.new("OnlyGlass")
    for c in glass_obs:
        no_glass.objects.link(c)
        only_glass.objects.link(c)
    for co in no_glass.collection_objects:
        co.light_linking.link_state = "EXCLUDE"
    # rim rig: an empty that turns with the camera's orbit, with a strip light behind the phone on either side
    rim = bpy.data.objects.new("RimRig", None)
    sc.collection.objects.link(rim)
    for side in (-1, 1):
        ld = bpy.data.lights.new("Rim%d" % side, "AREA")
        ld.shape = "RECTANGLE"
        ld.size, ld.size_y = 3.0, 46.0
        ld.energy = a.rim
        ld.color = (1.0, 0.97, 0.92)
        lo = bpy.data.objects.new("Rim%d" % side, ld)
        sc.collection.objects.link(lo)
        lo.parent = rim
        lo.location = (side * 17.0, 24.0, 2.0)  # rig space: the camera looks along +Y
        lo.rotation_euler = (Vector((0, 0, 0)) - Vector(lo.location)).to_track_quat("-Z", "Z").to_euler()
        lo.visible_camera = False
        lo.light_linking.receiver_collection = no_glass
    oled = bpy.data.objects["OLEDPanel"]
    parts = sorted([o for o in root.children], key=lambda o: o.name)
    sd = bpy.data.lights["L_dark_Sheen"].copy()  # brings the soft edge of the studio's soft boxes
    sd.color = (1.0, 1.0, 1.0)
    sd.energy = 0.0
    sheen = bpy.data.objects.new("GlassSheen", sd)
    sc.collection.objects.link(sheen)
    sheen.visible_camera = False
    sheen.light_linking.receiver_collection = only_glass
    wcfg = cut["word"]
    if os.environ.get("FILM_WORD"):
        wcfg = dict(wcfg, **json.loads(os.environ["FILM_WORD"]))
    shifts = spread_shifts(wcfg["gap"])
    set_look()

    def live(f, s):
        return s["explode"] == 0.0 and (f <= LIVE_UNTIL or f >= names["front"])

    def apply(f):
        s = state(a.cut, f)
        az, el = math.radians(s["az"]), math.radians(s["el"])
        # targets are given in the phone's own axes, so they follow its tilt
        tgt = Matrix.Rotation(math.radians(s["tilt"]), 3, "X") @ Vector((s["tx"], s["ty"], s["tz"]))
        d = Vector((-math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)))
        cam.location = tgt + d * s["dist"]
        cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        cam.data.shift_x, cam.data.shift_y = s["sx"], s["sy"]
        cam.data.dof.use_dof = s["fstop"] < 40
        cam.data.dof.focus_object = None
        cam.data.dof.focus_distance = s["dist"]
        cam.data.dof.aperture_fstop = max(1.0, s["fstop"])
        root["explode"] = s["explode"]
        root.rotation_euler = (math.radians(s["tilt"]), 0, 0)
        for o in parts:
            o.delta_location = (0, 0, 0)
        for name in CLEAR_PARTS:  # delta transforms add to the studio's explode drivers
            bpy.data.objects[name].delta_location = (0, CLEAR_TRAVEL * max(0.0, s["clear"]), 0)
        if s["spread"] > 0:
            for g, group in enumerate(LAYERS):
                for name in group:
                    bpy.data.objects[name].delta_location.y += shifts[g] * smooth(s["spread"])
        bpy.data.objects["USBCPort"].delta_location.z = PORT_DROP * max(0.0, s["port"])
        bpy.data.objects["Battery"].delta_location.z = BATT_RISE * max(0.0, s["batt"])
        root.update_tag()
        rim.location = tgt if s["dist"] > 40 else Vector((0, 0, 0))
        rim.rotation_euler = (0, 0, -az)
        o = smooth(s["explode"])  # how open the stack is: blends in its own light (LOOK)
        for side in (-1, 1):  # the open stack needs far less: its parts catch the strips full on
            bpy.data.lights["Rim%d" % side].energy = a.rim * (1.0 + (LOOK["rim_open"] - 1.0) * o) * s["lum"]
        for name, (lo, e) in boxes.items():
            lo.data.energy = e * (1.0 + (LOOK["lights_open"].get(name, 1.0) - 1.0) * o) * s["lum"]
        env.default_value = env_base * (1.0 + (LOOK["env_open"] - 1.0) * o)
        sc.view_settings.exposure = LOOK["exposure_open"] * o
        turn = math.radians(s["light"] + LOOK.get("light_add", 0.0))
        rig.rotation_euler = (0, 0, turn)
        world.nodes["EnvRotation"].inputs["Rotation"].default_value = (0, 0, math.pi + turn)
        emission.default_value = 0.0 if (live(f, s) and not a.screen_on) else 1.6
        sc.frame_set(1)  # evaluates the explode drivers
        bpy.context.view_layer.update()
        # the pane's one reflection: the strip stands where the pane mirrors it into the camera
        rw = root.matrix_world
        n = (rw.to_3x3() @ Vector((0, -1, 0))).normalized()
        cr = cam.matrix_world.to_3x3()
        p = glass_obs[0].matrix_world.translation + cr @ Vector((LOOK["sheen_at"][0], LOOK["sheen_at"][1], 0))
        v = (cam.location - p).normalized()
        facing = n.dot(v)
        sx, sy = LOOK["sheen_size"]
        sd.size, sd.size_y = sx, sy
        # seen flat, glass mirrors several times more: the strip is turned down by as much
        sd.energy = LOOK["sheen"] * math.pi * sx * sy * o * min(1.0, (max(facing, 0.0) / 0.6) ** 3) * s["lum"]
        r = 2 * facing * n - v
        sheen.location = p + r * LOOK["sheen_dist"]
        q = (-r).to_track_quat("-Z", "Y")
        sheen.rotation_euler = (q @ Quaternion((0, 0, 1), math.radians(LOOK["sheen_roll"]))).to_euler()
        bpy.context.view_layer.update()
        return s

    def project(p):
        v = world_to_camera_view(sc, cam, p)
        return [round(v.x, 5), round(1 - v.y, 5)]

    def track(f):
        s = apply(f)
        mw = oled.matrix_world
        sx, sz = SCREEN_HALF
        scr = [project(mw @ Vector((x, SCREEN_Y, z))) for x, z in ((-sx, sz), (sx, sz), (sx, -sz), (-sx, -sz))]
        bx, bz = BODY_HALF
        rw = root.matrix_world
        body = [project(rw @ Vector((x, 0, z))) for x, z in ((-bx, bz), (bx, bz), (bx, -bz), (-bx, -bz))]
        front = rw.to_3x3() @ Vector((0, -1, 0))
        facing = front.normalized().dot((cam.location - rw.translation).normalized())
        pts = {o.name: project(o.matrix_world.translation) for o in parts}
        word = None
        if s["spread"] > 0.999:  # one letter per gap
            az = math.radians(s["az"])
            h, away = Vector((math.cos(az), -math.sin(az), 0)), Vector((math.sin(az), math.cos(az), 0))
            word = []
            for k in range(len(LAYERS) - 1):
                if "lie" in wcfg:  # lying on the layer below, its head away from the camera
                    c = rw @ Vector((0, GROUP_SPAN[k][0] + shifts[k] - wcfg["lift"], 0)) + away * wcfg["back"]
                    u, v = h * wcfg["lie"][0] / 2, away * wcfg["lie"][1] / 2
                else:  # upright in the middle of the gap, facing the camera
                    y = (GROUP_SPAN[k][0] + shifts[k] + GROUP_SPAN[k + 1][1] + shifts[k + 1]) / 2
                    c = rw @ Vector((0, y, 0)) + h * wcfg["side"]
                    u, v = h * wcfg["size"] / 2, Vector((0, 0, 1)) * wcfg["size"] / 2
                word.append([project(c + u * x + v * z) for x, z in ((-1, 1), (1, 1), (1, -1), (-1, -1))])
        return dict(
            word=word,
            explode=round(s["explode"], 4),
            live=bool(live(f, s)),
            screen=scr,
            body=body,
            facing=round(facing, 3),
            parts=pts,
            port=round(max(0, s["port"]), 3),
            batt=round(max(0, s["batt"]), 3),
            clear=round(max(0, s["clear"]), 3),
        )

    if a.track_only or not (a.list or a.frames or a.layers):
        data = dict(
            cut=a.cut,
            size=list(cut["res"]),
            total=last + 1,
            keys=names,
            glyphs=wcfg["glyphs"],
            frames=[track(f) for f in range(last + 1)],
        )
        with open(os.path.join(a.out, "track.json"), "w") as fh:
            json.dump(data, fh, separators=(",", ":"))
        print("track written, frames", last + 1, flush=True)
    if a.track_only:
        print("DONE", flush=True)
        return

    def only(group):
        """Show the camera one group of parts; the others still cast their shadows and reflections."""
        for o in parts:
            for c in [o, *o.children_recursive]:
                c.visible_camera = group is None or o.name in group

    prefix = a.prefix or "f"
    looks = json.load(open(a.looks)) if a.looks else {"": {}}
    base_look = json.loads(json.dumps(LOOK))
    t0 = time.time()
    for f in frames:
        for look, over in looks.items():
            jobs = [(None, "%s%s%04d.png" % (look and look + "_", prefix, f))]
            if a.layers:
                jobs = [(LAYERS[k], "%s%04d_%d.png" % (a.prefix or "l", f, k)) for k in range(1, len(LAYERS))]
            for group, name in jobs:
                path = os.path.join(a.out, name)
                if os.path.exists(path) and not a.force:
                    continue
                if time.time() - t0 > a.max_seconds:
                    print("STOPPED at frame %d (time budget)" % f, flush=True)
                    return
                if a.looks:
                    LOOK.clear()
                    LOOK.update(json.loads(json.dumps(base_look)))
                    LOOK.update(over)
                    set_look()
                apply(f)
                only(group)
                sc.render.filepath = path
                t = time.time()
                bpy.ops.render.render(write_still=True)
                print("RENDERED %s %.1fs" % (name, time.time() - t), flush=True)
    print("DONE", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
