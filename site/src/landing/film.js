// SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
// SPDX-License-Identifier: GPL-3.0-or-later
//
// The film: a rendered frame sequence, no library and no WebGL. Frames are WebP pictures with alpha, packed
// 16 to a file. Only the stretch of film around the scroll position is fetched, a little ahead of the visitor;
// frames are kept compressed and decoded off the main thread in a small window around the one that is shown.
// The frames the page rests on exist a second time, rendered larger ("sharp"): one file each, fetched as the
// scroll comes near.
const WINDOW = 7;        // frames decoded either side of the current one
const KEEP = 30;         // decoded frames kept before the far ones are released
const AHEAD = 0.3, BEHIND = 0.14; // the share of the film that is fetched ahead of and behind the scroll position
const NEAR = 0.16;       // a sharp frame is fetched when the scroll is this close

export async function loadFilm(dir) {
  const track = await (await fetch(dir + 'track.json')).json();
  const total = track.total;
  const ahead = total * AHEAD, behind = total * BEHIND, near = total * NEAR;
  const blobs = new Array(total).fill(null);
  const bitmaps = new Map(), pending = new Set();
  let onArrive = () => {};

  const first = await (await fetch(dir + track.first)).blob();
  blobs[0] = first;
  bitmaps.set(0, await createImageBitmap(first));

  // ------------------------------------------------------------- packs: the stretch around the scroll position
  const packState = track.packs.map(() => 0);        // 0 not asked for, 1 on its way, 2 here
  let running = 0, here = () => 0;
  function wanted() {
    const at = here();
    let best = -1, bestD = 1e9;
    track.packs.forEach((p, i) => {
      if (packState[i]) return;
      const a = p.from, b = p.from + p.sizes.length - 1;
      if (b < at - behind || a > at + ahead) return;
      const d = at < a ? a - at : at > b ? at - b : 0;
      if (d < bestD) { bestD = d; best = i; }
    });
    return best;
  }
  async function pump() {
    while (running < 2) {
      const i = wanted();
      if (i < 0) return;
      packState[i] = 1; running++;
      const p = track.packs[i];
      fetch(dir + p.file).then((r) => r.arrayBuffer()).then((buf) => {
        let off = 0;
        p.sizes.forEach((n, k) => { blobs[p.from + k] = new Blob([buf.slice(off, off + n)], { type: 'image/webp' }); off += n; });
        packState[i] = 2; onArrive();
      }, () => { packState[i] = 0; }).then(() => { running--; pump(); });
    }
  }

  // ------------------------------------------------------------- the frames the page rests on, rendered larger
  const sharp = new Map();       // frame -> {state, bitmap}
  for (const k of Object.keys(track.sharp || {})) sharp.set(+k, { state: 0, bitmap: null });
  function loadSharp(f) {
    const s = sharp.get(f);
    if (!s || s.state) return;
    s.state = 1;
    fetch(dir + track.sharp[f][0]).then((r) => r.blob()).then(createImageBitmap).then((bm) => { s.bitmap = bm; s.state = 2; onArrive(); }, () => { s.state = 0; });
  }

  // ------------------------------------------------------------- the word: the groups of parts in front of each letter
  const word = track.word ? { ...track.word, state: 0, bitmaps: null } : null;
  function loadWord() {
    if (!word || word.state) return;
    word.state = 1;
    fetch(dir + word.file).then((r) => r.arrayBuffer()).then((buf) => {
      let off = 0;
      return Promise.all(word.layers.map(([, , , , n]) => {
        const blob = new Blob([buf.slice(off, off + n)], { type: 'image/webp' }); off += n;
        return createImageBitmap(blob);
      }));
    }).then((bms) => { word.bitmaps = bms; word.state = 2; onArrive(); }, () => { word.state = 0; });
  }

  // called on every frame of the page: asks for what the scroll position needs next
  let started = false;
  function need(at) {
    if (!started) return;
    pump();
    for (const f of sharp.keys()) if (Math.abs(f - at) < near) loadSharp(f);
    if (word && Math.abs(word.frame - at) < near) loadWord();
  }

  function decodeAround(i) {
    const lo = Math.max(0, i - WINDOW), hi = Math.min(total - 1, i + WINDOW);
    for (let k = lo; k <= hi; k++) {
      if (bitmaps.has(k) || pending.has(k) || !blobs[k]) continue;
      pending.add(k);
      createImageBitmap(blobs[k]).then((bm) => { bitmaps.set(k, bm); pending.delete(k); onArrive(); }, () => pending.delete(k));
    }
    if (bitmaps.size > KEEP) for (const [k, bm] of bitmaps) if (Math.abs(k - i) > WINDOW + 4) { bm.close(); bitmaps.delete(k); }
  }
  function nearest(i) {
    for (let d = 0; d < total; d++) {
      if (bitmaps.has(i - d)) return i - d;
      if (bitmaps.has(i + d)) return i + d;
    }
    return -1;
  }

  return {
    track, total, decodeAround, nearest, need, word,
    start(fn) { here = fn; started = true; },
    bitmap: (i) => bitmaps.get(i),
    sharp: (i) => { const s = sharp.get(i); return s && s.bitmap; },
    set onArrive(fn) { onArrive = fn; },
  };
}
