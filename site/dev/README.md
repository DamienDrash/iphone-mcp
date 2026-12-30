<!--
SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
SPDX-License-Identifier: GPL-3.0-or-later
-->

# How the website's pictures, film and script are made

Nothing in this folder is needed to build the site: `uv run site/build.py` only copies what is already in
`site/media`, `site/root` and `site/static`. This folder holds the tools that made those files, so they can be
made again.

| What | Made by | Needs |
|---|---|---|
| `site/static/landing.js` | `site/dev/build-js.sh` from `site/src/landing/*.js` | Node.js (esbuild comes through `npx`) |
| `site/static/fonts/recursive-*.woff2` | `site/dev/make-fonts.py` from the Recursive variable font | fontTools (through `uvx`) |
| `site/media/*.mp4`, `*-poster.webp`, `mirror-states.webp`, `screen-*`, `site/root/og.png`, icons | `site/dev/make-assets.sh` from `assets/` | ffmpeg, Google Chrome |
| `site/media/film/d`, `site/media/film/m` (the scroll film) | `site/dev/film/film.py`, then `pack.py` | Blender as a Python module, a GPU |
| `site/media/still-*.webp` (version without motion) | `site/dev/film/stills.py` | the rendered frames |

## The script of the landing page

`site/src/landing/` is the readable source: `main.js` (start), `film.js` (loads and decodes frames),
`stage.js` (scroll position to frame, overlays, copy, the giant word, the mirror chapter), `who.js` (who is
scrolling: the visitor or the page's "agent"), `util.js`. No library is used. After a change:

```bash
site/dev/build-js.sh        # writes site/static/landing.js; commit source and bundle together
uv run site/build.py
```

`site/build.py` gives the bundle and the two stylesheets a name with their hash, as it does for `site.js`.

How a chapter is tied to the film stands in `site/pages/index.html`: `data-film` names the key frames a section
runs through and `data-film-at` where in the section each is reached. A key named twice in a row holds the film on
that frame for that stretch of scrolling; the copy changes there, the labels and the letters of the word arrive,
and the page shows the larger render of the frame. Blocks of copy (`data-at`) are either up or not: one hands over
to the next in a third of a second wherever the scroll stops, so nothing stays half faded.

**What is fetched when.** The first view costs the page, two fonts, `track.json` and the first frame. Only after the
first paint does `film.js` fetch frames, and only the stretch around the scroll position (three tenths of the
film ahead, a seventh behind, two files at a time); the rest follows as the visitor scrolls. The larger renders
and the word's layers are fetched when the scroll comes within a sixth of the film of them.
Measured on the built site (gzip for text, wide cut / upright cut): 230 kB / 245 kB until the load event, 2.4 MB /
1.1 MB once the first stretch is in, 10.5 MB / 4.1 MB for a visit that scrolls through everything.

## The typeface

Recursive (SIL OFL 1.1) is one variable font with five axes, 317 kB as a whole. The site uses three corners of it,
cut out by `make-fonts.py`: `recursive-text.woff2` (74 kB: the text, weights 300 to 1000, proportional to
monospaced), `recursive-casual.woff2` (21 kB: the headings, casual and slanted, one weight) and
`recursive-flex.woff2` (78 kB: the headings on their way from casual to monospaced). Every page loads the first,
pages with a casual heading the second; the landing page fetches the third only when its "agent" is about to take
over the scrolling, and `<html class="morph">` then switches the headings to it.

```bash
uvx --from 'fonttools[woff]' python site/dev/make-fonts.py /path/to/Recursive_VF.woff2    # after uv run site/build.py
```

## The film

The phone is a generic 3D model made for this page: 19 named parts, one `explode` value drives them all. It has
no logo, its chip markings are invented, and it is not a teardown of a real product. The model file
(`phone.blend`, 3.4 MB, with its textures and light set-ups) is not in the repository; `film.py` expects it in the
folder named by the environment variable `STUDIO` and never saves it. The display of the model shows the left
phone of `assets/mirror.png` (crop 106,204 to 794,1696).

`film.py` holds the whole camera script as a table of keys per cut (`CUTS`): orbit, distance, lens shift, explode
value, light rotation, depth of field, brightness, and four part movements (the port sinks, the battery rises, the
rear parts clear the view of the logic board, the layers spread for the word). Channels are interpolated with a
monotone cubic, so scrolling backwards is the same film reversed. There are two cuts of one timeline: `desktop`
(1600 x 1000, 293 frames) and `mobile` (640 x 1280, portrait, every second frame). Frames are rendered with Cycles
(48 samples, denoised) with a transparent film, so the page shows through.

**The light.** The studio's soft boxes are set up for the closed phone. Taken apart, its parts catch the two side
strips full on and wash out to white and grey. `LOOK` in `film.py` therefore holds a second balance for the open
stack (the strips at a tenth, the grazing key and the top light raised) and blends it in with the explode value,
so the light never jumps. The camera travels round the phone, and a soft box that suits one side mirrors in a
bare metal face on the next: the light's rotation is keyed per shot (`light`), and where the phone closes while
the camera passes its side it is turned down (`lum`). Check a new key with a few small frames first:

```bash
python site/dev/film/film.py --cut desktop --out test --list 150,166,204,248,262 --scale 0.4 --samples 24 --force
python site/dev/film/film.py --cut desktop --out test --list 258 --scale 0.4 --looks looks.json   # {"a": {"light_add": 40}, ...}
```

**The cover glass.** Its inner face must bend light by the same index as its outer face (`GLASS_IOR`), or the pane
turns black from the side. The lone pane is rendered over black instead of over nothing: a reflection brighter
than the pane is opaque cannot be stored with plain alpha. Light linking keeps every soft box but the hero's sheen
out of it (each of them turns it into a white sheet somewhere on the orbit), and one strip light that only the
pane sees stands where the pane mirrors it into the camera: its one reflection.

```bash
export STUDIO=/path/to/the/folder/with/phone.blend
KEYS=0,34,82,150,166,192,204,230,248,292                                   # the frames the page rests on
python site/dev/film/film.py --cut desktop --out render/d                 # track.json and f0000.png ...
python site/dev/film/film.py --cut desktop --out render/d --list $KEYS --scale 1.8 --samples 96 --prefix h
python site/dev/film/film.py --cut desktop --out render/d --list 166 --scale 1.8 --samples 96 --layers --prefix hl
python site/dev/film/film.py --cut mobile  --out render/m --step 2
python site/dev/film/film.py --cut mobile  --out render/m --list $KEYS --scale 1.6875 --samples 96 --prefix h
python site/dev/film/film.py --cut mobile  --out render/m --list 166 --scale 1.6875 --samples 96 --layers --prefix hl
python site/dev/film/film.py --cut desktop --out render/stills --screen-on --list 0,34,292 --samples 128
python site/dev/film/pack.py render site/media       # WebP frames, 16 to a file, plus track.json per cut
python site/dev/film/stills.py render site/media
```

`python` is one with `bpy` (Blender 5.3 as a module), `numpy` and `pillow`. On an Apple M1 Max a desktop frame
takes 8 to 14 seconds, a large one (2880 x 1800) about 40 seconds.

What the page needs besides the frames is in `track.json`: per frame, where the four corners of the display and
of the body land in the picture (the page lays the real recording and the glowing edge over the frames with a
CSS `matrix3d`), where the labelled parts are, and which frames were rendered with the display off (`l`): there
the page plays `site/media/screen.mp4`, the real recording.

**The frames the page rests on.** The ten frames listed in `KEYS` are rendered a second time, 1.8 times as large
(2880 x 1800, upright cut 1080 x 2160), and packed one file each (`s###.webp`). `stage.js` lays the large render
over the running frame when the scroll stands still on it.

**The word between the layers.** For one frame (`word`) the layers of the open stack move further apart
(`spread`) until every gap is equally wide, and each gap takes one letter. In the wide cut the letters stand
upright and face the camera; in the upright cut, where the stack lies flat, they lie on the layer below them and
read from top to bottom. That frame is rendered again in six groups of parts (`LAYERS` in `film.py`, `--layers`),
each seen by the camera alone while the others still cast their shadows. `track.json` holds a four-cornered
field per letter (`word.quads`). The page draws the frame, then letter, group, letter, group from the back to the
front, so every letter is covered by exactly the parts in front of it and stays real HTML text. The letters
arrive one after the other while the film holds on that frame.
