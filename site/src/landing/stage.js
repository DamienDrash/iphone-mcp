// SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
// SPDX-License-Identifier: GPL-3.0-or-later
//
// The stage: maps the scroll position to a frame of the film and keeps everything that belongs to the frame
// in step with it: the recording on the display, the glowing edge, the part labels, the giant word between
// the layers, the copy that is up, the field of colour of the mirror chapter and the phone's place on the page.
import { $, $$, clamp, smooth, lerp, quad } from './util.js';

export function createStage({ film, mobile, base }) {
  const { track, total } = film;
  const [fw, fh] = track.size, K = track.keys;
  const canvas = $('#film-canvas'), ctx = canvas.getContext('2d');
  const sharp = $('#film-sharp'), sctx = sharp.getContext('2d');
  const fit = $('#film-fit'), glow = $('#film-glow'), screen = $('#film-screen');
  const video = $('#film-video'), still = $('#film-still');
  const scrim = $('.scrim'), flood = $('#flood'), stateword = $('#stateword'), mcap = $('#mcap');
  const header = $('.top'), leader = $('#leader'), range = $('#apart-range');
  const rail = $('#rail'), railText = $('#rail-text'), railBar = $('#rail-bar');
  const sections = $$('[data-film]'), docs = $$('.doc-sec');
  let paused = false;

  canvas.width = fw; canvas.height = fh;
  fit.style.width = fw + 'px'; fit.style.height = fh + 'px';

  // ---------------------------------------------------------------- layout: where the film's keys lie on the page
  let stops = [], pins = [], vh = innerHeight, vw = innerWidth, topH = 0;
  let mirror = null, refTop = 0, codaTop = 0, heroBottom = 0, wide = false, asides = [], docAt = [];
  const pageY = (el) => el.getBoundingClientRect().top + scrollY;

  function layout() {
    vh = innerHeight; vw = innerWidth; topH = header.offsetHeight; wide = vw >= 1180 && !mobile;
    stops = []; pins = [];
    for (const s of sections) {
      const keys = s.dataset.film.split(':').map((k) => K[k]);
      const top = pageY(s), h = s.offsetHeight;
      if (s.hasAttribute('data-pin')) {
        const at = (s.dataset.filmAt || '0').split(':').map(Number);
        const y0 = top, y1 = top + h - vh;
        keys.forEach((f, i) => stops.push([y0 + at[i] * (y1 - y0), f]));
        pins.push({
          el: s, y0, y1,
          beats: $$('[data-at]', s).map((el) => {
            const [a, b] = el.dataset.at.split(':').map(Number);
            return { el, a, b, o: -1, part: el.dataset.part, head: el.firstElementChild };
          }),
          lights: $$('[data-lights] li', s),
          foot: Math.min(vh, ($('.pin', s) || s).offsetHeight),      // the copy hangs from the pin, which stays short
          copy: Math.max(0, ...$$('[data-at]', s).map((el) => el.offsetHeight)) || ($('.col', s) || s).offsetHeight,
        });
      } else stops.push([top, keys[0]]);
    }
    stops.sort((a, b) => a[0] - b[0]);
    mirror = pins.find((p) => p.el.id === 'live-mirror');
    refTop = pageY($('.ref')); codaTop = pageY($('.coda'));
    heroBottom = pageY($('.hero .col')) + $('.hero .col').offsetHeight;
    asides = $$('.doc-sec[data-aside]').map((el) => { const t = pageY(el); return [t, t + el.offsetHeight]; });
    docAt = docs.map((el) => { const t = pageY(el); return { el, top: t, bottom: t + el.offsetHeight, steps: $$('.steps > li', el) }; });
    if (mobile) {                                   // the last screen leaves the phone its room above the copy
      const b = track.frames[K.end].b, s = Math.max((vh / fh) * 0.92, vw / fw);
      const room = (Math.max(b[5], b[7]) - endTop) * fh * s + topH + 44;
      $('.coda').style.paddingTop = Math.round(room) + 'px';
      codaTop = pageY($('.coda'));
    }
    dirty = true;
  }
  function frameAt(y) {
    if (y <= stops[0][0]) return stops[0][1];
    for (let i = 1; i < stops.length; i++) {
      if (y <= stops[i][0]) {
        const [y0, f0] = stops[i - 1], [y1, f1] = stops[i];
        return f0 + (f1 - f0) * (y - y0) / Math.max(1, y1 - y0);
      }
    }
    return stops[stops.length - 1][1];
  }
  // where the film holds on a frame: how far the scroll is through that hold (below 0 before, above 1 after)
  function hold(frame, y) {
    for (let i = 1; i < stops.length; i++) {
      if (stops[i][1] === frame && stops[i - 1][1] === frame) return (y - stops[i - 1][0]) / Math.max(1, stops[i][0] - stops[i - 1][0]);
    }
    return -1;
  }
  // the page's agent reads slowly where there is text to read and plays the film a little faster
  function speedAt(y) {
    if (y < pins[0].y0 - vh * 0.5) return vh * 0.3;
    return y < refTop - vh ? vh * 0.4 : y < codaTop - vh ? vh * 0.17 : vh * 0.3;
  }

  // ---------------------------------------------------------------- the phone's place on the page
  let fitS = 1, fitX = 0, fitY = 0, dock = 0, aside = 0;
  const rest = track.frames[K.end].b;               // body outline in the last, locked-off frame
  const restX = (rest[0] + rest[2] + rest[4] + rest[6]) / 4, restY = (rest[1] + rest[3] + rest[5] + rest[7]) / 4;
  const heroTop = Math.min(track.frames[0].b[1], track.frames[0].b[3]), endTop = Math.min(rest[1], rest[3]);

  const bodyH = (Math.max(rest[5], rest[7]) - endTop) * fh;     // its height in the film's own pixels
  // 1 where the whole phone is in the picture, 0 in the close-ups, which have to fill the window
  const near = (a, b) => smooth((cur - a) / Math.max(1, b - a));
  const whole = () => 1 - near(0, K.keys * 0.7) + near(K.port, K.apart) * (1 - near(K.lift2, K.board)) + near(K.board, K.behind);
  // narrow screens: the height between the header and the tallest copy of the scene (browser bars make it short,
  // and when they fold away the window grows but the copy stays where it was)
  function room(y) {
    const of = (p) => Math.max(130, p.foot - p.copy - 30 - topH - 34);
    let k = 0;
    while (k < pins.length - 1 && y > pins[k].y1) k++;
    if (!k || y >= pins[k].y0) return of(pins[k]);
    return lerp(of(pins[k - 1]), of(pins[k]), clamp((y - pins[k - 1].y1) / (pins[k].y0 - pins[k - 1].y1)));
  }

  function fitFilm(y) {
    // beside the reference half the phone is the floating mirror (wide screens) or steps off (others)
    dock = smooth((y - (refTop - vh * 0.75)) / (vh * 0.55)) * (1 - smooth((y - (codaTop - vh * 0.5)) / (vh * 0.42)));
    aside = 0;                                      // it steps aside where a table needs the whole width
    for (const [t, b] of asides) aside = Math.max(aside, smooth((y - (t - vh * 0.85)) / (vh * 0.3)) * (1 - smooth((y - (b - vh * 0.55)) / (vh * 0.3))));
    if (mobile) {
      fitS = Math.max((vh / fh) * 0.92, vw / fw);
      if (y <= refTop) {                            // the open stack is about a quarter taller than the closed phone
        const open = near(K.port, K.apart) * (1 - near(K.lift2, K.board));
        fitS = lerp(fitS, Math.min(fitS, room(y) / (bodyH * (1 + 0.24 * open))), clamp(whole()));
      }
      fitX = (vw - fw * fitS) / 2;
      fitY = topH + 34 - heroTop * fh * fitS;
      fitY += Math.max(0, heroBottom + 20 - (topH + 34) - y);      // in the hero the phone waits below the copy
      // after the reference half it waits at the top of the last screen and scrolls with it
      if (y > refTop) fitY = codaTop + topH + 22 - y - endTop * fh * fitS;
    } else {
      // cover, anchored right: the empty third of the frame is cropped first. In a flat window the frame only
      // has to fill the height: its left edge is empty, and wider it would lose too much at the top and bottom
      const cover = Math.max(vh / fh, Math.min(vw / fw, (vh / fh) * 1.12));
      // the word fills the whole frame: there the film is fitted to the window's width instead
      const w = cur <= K.word ? smooth((cur - K.apart) / (K.word - K.apart)) : 1 - smooth((cur - K.word) / (K.hands - K.word));
      fitS = lerp(cover, Math.min(cover, vw / fw), clamp(w));
      fitX = vw - fw * fitS;
      // in a flat window the frame is wider than high: there the whole phone is fitted to the height, where it stands
      const s2 = lerp(fitS, Math.min(fitS, (vh - topH - 90) / bodyH), clamp(whole()));
      fitX += (fitS - s2) * fw * lerp(restX, 0.55, clamp(w)); fitS = s2;
      fitY = (vh - fh * fitS) / 2 + topH * 0.35;
      if (dock > 0 && wide) {
        const s1 = fitS * lerp(1, 0.72, dock);
        const px = lerp(fitX + restX * fw * fitS, vw * (0.845 + 0.3 * aside), dock), py = lerp(fitY + restY * fh * fitS, vh * 0.53, dock);
        fitS = s1; fitX = px - restX * fw * s1; fitY = py - restY * fh * s1;
      }
    }
    fit.style.transform = `translate(${fitX}px,${fitY}px) scale(${fitS})`;
    fit.style.opacity = wide ? 1 - aside * dock : mobile && y > refTop + vh ? 1 : 1 - dock;
  }

  // ---------------------------------------------------------------- overlays: recording on the display, glowing edge
  let playing = false;
  function overlays(i) {
    const f = track.frames[i];
    const head = cur <= K.keys;                     // the first shot; otherwise the phone has just closed again
    const so = f.l ? 1 : 0;
    screen.style.opacity = so;
    // the recording gives way to the still that the neighbouring frames carry on their display
    const stillO = head ? smooth((cur - 2) / 3.5) : 1 - smooth((cur - (K.end - 7)) / 6);
    let glowO = 0;
    if (so) {
      quad(screen, 366, 793, f.s, fw, fh);
      still.style.opacity = stillO;
      glowO = 1 - stillO;
      quad(glow, 776, 1630, f.b, fw, fh);
    }
    glow.style.opacity = glowO * 0.9;
    const want = so > 0 && stillO < 0.98 && !paused && !!video.src;
    if (want !== playing) { playing = want; if (want) video.play().catch(() => {}); else video.pause(); }
  }

  // ---------------------------------------------------------------- part labels in the open phone (wide layouts)
  const labels = $$('#parts li').map((li, n) => {
    const span = document.createElement('span'); span.textContent = li.textContent;
    const line = document.createElement('i');
    li.textContent = ''; li.append(line, span);
    return { li, span, line, part: li.dataset.part, n, w: 0, h: 0, o: -1 };
  });
  const point = (p) => [fitX + p[0] * fw * fitS, fitY + p[1] * fh * fitS];
  function drawLabels(i, y) {
    if (mobile) return;
    const f = track.frames[i];
    // they come one after the other while the film holds on the open stack and leave when it moves on
    const u = hold(K.apart, y);
    const t = f.p && Math.abs(cur - K.apart) < 1.5 ? clamp(u * 2.4 + 0.25) * (1 - smooth((u - 0.9) / 0.1)) : 0;
    const rows = [[], []];
    for (const L of labels) {
      const o = t <= 0 ? 0 : smooth((t * 1.6 - L.n * 0.07) / 0.3);
      if (o !== L.o) { L.o = o; L.li.style.opacity = o; }
      if (!o) continue;
      if (!L.w) { L.w = L.span.offsetWidth; L.h = L.span.offsetHeight; }
      [L.px, L.py] = point(f.p[L.part]);
      L.lx = L.px - L.w / 2;
      rows[L.n % 2].push(L);
    }
    rows.forEach((row, r) => {                      // one row above the stack, one below; labels never overlap
      row.sort((a, b) => a.lx - b.lx);
      for (let k = 1; k < row.length; k++) row[k].lx = Math.max(row[k].lx, row[k - 1].lx + row[k - 1].w + 14);
      for (let k = row.length - 1; k >= 0; k--) {
        const limit = k === row.length - 1 ? vw - 12 : row[k + 1].lx - 14;
        row[k].lx = Math.min(row[k].lx, limit - row[k].w);
      }
      for (const L of row) {
        const ly = r === 0 ? Math.max(topH + 14, fitY + fh * fitS * 0.1) : Math.min(vh - L.h - 14, fitY + fh * fitS * 0.9);
        const ax = L.lx + L.w / 2, ay = r === 0 ? ly + L.h : ly;
        L.span.style.transform = `translate(${L.lx}px,${ly}px)`;
        L.line.style.width = Math.hypot(ax - L.px, ay - L.py) + 'px';
        L.line.style.transform = `translate(${L.px}px,${L.py}px) rotate(${Math.atan2(ay - L.py, ax - L.px)}rad)`;
      }
    });
  }

  // ---------------------------------------------------------------- the frames the page rests on, rendered larger
  let sharpDrawn = -1, sharpOn = false;
  function drawSharp(i) {
    const bm = Math.abs(cur - i) < 0.02 ? film.sharp(i) : null;
    if (bm && sharpDrawn !== i) {
      sharp.width = bm.width; sharp.height = bm.height;
      sctx.drawImage(bm, 0, 0);
      sharpDrawn = i;
    }
    if (!!bm !== sharpOn) { sharpOn = !!bm; sharp.style.opacity = sharpOn ? 1 : 0; }
  }

  // ---------------------------------------------------------------- the giant word between the layers of the open stack
  // For the word the layers move further apart and each gap takes one letter. The groups of parts in front of
  // each letter are drawn again above it from their own renders, so every letter is covered by exactly the
  // parts in front of it, and stays real text.
  const word = { el: $('#film-word'), letters: [], canvases: [], drawn: false, on: false };
  if (film.word) {
    // one letter per gap, from the back of the stack to the front: in the wide cut that reads from the left, in
    // the upright cut (where the stack lies flat and the track names the letters in reverse) from the top
    for (let k = 0; k < 6; k++) {
      const b = document.createElement('b'); b.textContent = film.word.glyphs[k];
      const c = document.createElement('canvas');
      word.el.append(b, c); word.letters.push(b); word.canvases.push(c);
    }
  }
  function drawWord(i, y) {
    const W = film.word;
    const on = !!W && i === W.frame && W.state === 2 && Math.abs(cur - W.frame) < 0.6;
    if (on !== word.on) { word.on = on; word.el.classList.toggle('on', on); }
    if (!on) return;
    if (!word.drawn) {
      word.drawn = true;
      W.layers.forEach(([lx, ly, lw, lh], k) => {
        const c = word.canvases[k];
        c.width = lw; c.height = lh;
        c.style.left = lx / W.scale + 'px'; c.style.top = ly / W.scale + 'px';
        c.style.width = lw / W.scale + 'px'; c.style.height = lh / W.scale + 'px';
        c.getContext('2d').drawImage(W.bitmaps[k], 0, 0);
        quad(word.letters[k], 800, 800, W.quads[k], fw, fh);
      });
    }
    const u = hold(W.frame, y), out = 1 - smooth((u - 0.86) / 0.12);
    word.letters.forEach((b, k) => {                 // the letters arrive in reading order
      b.style.opacity = smooth((u - 0.04 - 'HANDS?'.indexOf(W.glyphs[k]) * 0.075) / 0.11) * out;
    });
  }

  // ---------------------------------------------------------------- pinned scenes: the copy that is up
  function beats(y) {
    let lead = null;
    for (const p of pins) {
      if (y < p.y0 - vh * 1.2 || y > p.y1 + vh * 1.2) continue;
      const len = Math.max(1, p.y1 - p.y0), t = (y - p.y0) / len;
      for (const B of p.beats) {
        // Copy is either up or not: one block hands over to the next in a third of a second, wherever the scroll
        // stops, so nothing is ever left half faded and no screen is without its copy. The first and the last
        // block of a scene stay up while the scene scrolls in and out, like any text on a page.
        // On narrow screens the copy would travel up across the phone on its way out: there it leaves at once.
        const u = t * len / vh;                       // screens before (negative) or after the scene is pinned
        const here = !mobile || (u > -0.86 && u < len / vh + 0.1);
        const on = here && (t >= B.a || B.a <= 0) && (t < B.b || B.b >= 1);
        const o = on ? 1 : 0;
        const key = on ? 2 : t < B.a ? 3 : 4;
        if (key !== B.o) {
          B.o = key;
          B.el.classList.toggle('on', on);
          B.el.classList.toggle('past', !on && t >= B.b);
        }
        B.up = o;
        if (B.part && o > 0.02) lead = B;
      }
      const tt = clamp(t);
      p.lights.forEach((li, n) => li.classList.toggle('on', tt > 0.02 + n * 0.05));
    }
    return lead;
  }
  // a dotted line from the sentence to the part it is about
  function drawLeader(B, i) {
    const f = track.frames[i];
    if (!B || mobile || !f.p || !f.p[B.part]) { leader.style.opacity = 0; return; }
    const r = B.head.getBoundingClientRect();
    const [px, py] = point(f.p[B.part]);
    const ax = r.left + Math.min(r.width, 330) + 14, ay = r.top + r.height * 0.5;
    leader.style.width = Math.max(0, Math.hypot(px - ax, py - ay) - 10) + 'px';
    leader.style.transform = `translate(${ax}px,${ay}px) rotate(${Math.atan2(py - ay, px - ax)}rad)`;
    leader.style.opacity = B.up * (B.part === 'USBCPort' ? f.lp : f.lb);
  }

  // ---------------------------------------------------------------- the mirror chapter: a field of the state's colour
  let floodOn = false;
  function drawMirror(y, i) {
    const top = mirror.y0 - y, bottom = mirror.y1 + vh - y;
    const on = top < vh && bottom > 0;
    if (on || floodOn) {
      flood.style.clipPath = on ? `inset(${Math.max(0, top)}px 0 ${Math.max(0, vh - bottom)}px 0)` : 'inset(100% 0 0 0)';
      floodOn = on;
    }
    const t = (y - mirror.y0) / (mirror.y1 - mirror.y0);
    const o = smooth((t + 0.12) / 0.1) * (1 - smooth((t - 1.02) / 0.08));
    mcap.style.opacity = o; mcap.style.visibility = o > 0.01 ? 'visible' : 'hidden';
    if (!on) return;
    stateword.style.transform = `translateX(${lerp(mobile ? 30 : 16, mobile ? -70 : -34, clamp(t * 0.9 + 0.1))}vw)`;
    const [cx, cy] = capAt(i);
    mcap.style.transform = `translate(${cx}px,${Math.max(topH + 6, cy - (mobile ? 42 : 52))}px) translateX(-50%)`;
  }
  function capAt(i) {                               // above the phone's top edge, centred
    const b = track.frames[i].b;
    return [fitX + ((b[0] + b[2]) / 2) * fw * fitS, fitY + Math.min(b[1], b[3]) * fh * fitS];
  }

  // ---------------------------------------------------------------- the reference half: the phone keeps the place
  // Its capsule says which chapter of the reference the visitor is in, and how far through it.
  let railKey = '';
  function drawRail(y, i) {
    const o = wide ? smooth((dock - 0.9) / 0.1) * (1 - aside) : 0;
    rail.style.opacity = o; rail.style.visibility = o > 0.01 ? 'visible' : 'hidden';
    if (!o) return;
    const mid = y + vh * 0.5;
    let n = docAt.findIndex((d) => mid < d.bottom);
    if (n < 0) n = docAt.length - 1;
    const d = docAt[n];
    let text = `${n + 1}/${docAt.length} · ${d.el.dataset.rail}`;
    if (d.steps.length) {
      let s = 0;
      d.steps.forEach((li, k) => { if (li.getBoundingClientRect().top < vh * 0.6) s = k + 1; });
      if (s) text += ` · step ${s} of ${d.steps.length}`;
    }
    if (text !== railKey) { railKey = text; railText.textContent = text; }
    railBar.style.transform = `scaleX(${clamp((mid - d.top) / (d.bottom - d.top))})`;
    const [cx, cy] = capAt(i);
    rail.style.transform = `translate(${cx}px,${Math.max(topH + 6, cy - 50)}px) translateX(-50%)`;
  }

  // ---------------------------------------------------------------- one loop
  let cur = 0, dirty = true, last = performance.now(), drawn = -1, scrimOn = null;
  function tick(now, step) {
    const dt = Math.min(0.05, (now - last) / 1000); last = now;
    step(dt);
    const y = scrollY;
    // the last screen lets the visitor take the phone apart by hand: the slider runs the reassembly backwards
    const self = +range.value;
    if (self > 0 && y < codaTop - vh) { range.value = 0; }
    const target = self > 0 && y >= codaTop - vh ? lerp(K.end, K.behind, Math.pow(self / 100, 0.6)) : frameAt(y);
    const before = cur;
    cur += (target - cur) * (1 - Math.exp(-dt * 26));       // a short ease hides the steps of a mouse wheel
    if (Math.abs(target - cur) < 0.02) cur = target;
    film.need(cur);
    if (!dirty && before === cur && y === lastY) return;
    dirty = false; lastY = y;
    fitFilm(y);
    const want = clamp(Math.round(cur), 0, total - 1);
    film.decodeAround(want);
    const i = film.nearest(want);
    if (i >= 0) {
      if (i !== drawn) { ctx.clearRect(0, 0, fw, fh); ctx.drawImage(film.bitmap(i), 0, 0); drawn = i; }
      drawSharp(i);
      drawWord(i, y);
      overlays(i);
      drawLabels(i, y);
      const starts = track.starts, e = track.frames[i].e;
      partCount.textContent = e >= 1 ? starts.length : e <= 0 ? 0 : starts.filter((s) => s < e).length;
      drawLeader(beats(y), i);
      drawMirror(y, i);
      drawRail(y, i);
    }
    if (mobile) {
      const s = y > pins[0].y0 - vh * 0.6 && y < mirror.y0 - vh * 0.5;
      if (s !== scrimOn) { scrimOn = s; scrim.style.opacity = s ? 1 : 0; }
      scrim.classList.toggle('low', Math.abs(cur - K.word) < 9);      // the spread stack is taller: the veil steps down
    }
  }
  let lastY = -1;
  const partCount = $('#part-count');

  // a link or button in copy that is not up: bring its moment of the film on screen
  addEventListener('focusin', (e) => {
    const el = e.target.closest && e.target.closest('[data-at]');
    if (!el || el.classList.contains('on')) return;
    for (const p of pins) for (const B of p.beats) if (B.el === el) scrollTo(0, p.y0 + ((B.a + B.b) / 2) * (p.y1 - p.y0));
  });
  range.addEventListener('input', () => { dirty = true; });
  addEventListener('scroll', () => { dirty = true; }, { passive: true });
  addEventListener('resize', layout);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(layout);
  addEventListener('load', layout);
  for (const d of $$('.ref details')) d.addEventListener('toggle', layout);
  film.onArrive = () => { dirty = true; };

  // the chapters of the reference half arrive as they come on screen
  if ('IntersectionObserver' in window) {
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); }
    }, { rootMargin: '0px 0px -12% 0px' });
    for (const el of $$('.ref [data-in]')) io.observe(el);
  } else for (const el of $$('.ref [data-in]')) el.classList.add('in');

  layout();
  cur = frameAt(scrollY);
  return {
    tick, layout, speedAt,
    here: () => Math.round(cur),
    startVideo() { video.src = base + 'media/screen.mp4'; video.load(); dirty = true; },
    setState(s) {
      paused = s.paused; dirty = true;
      stateword.textContent = s.paused ? 'paused' : 'watching';
    },
  };
}
