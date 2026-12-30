// SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
// SPDX-License-Identifier: GPL-3.0-or-later
//
// The landing page's scroll film and its "who is scrolling" story. Readable source of site/static/landing.js
// (bundled with esbuild, see site/dev/README.md). With "reduce motion", or when the film cannot be played,
// none of this runs and the page stays the still document that the HTML already is.
import { $ } from './util.js';
import { loadFilm } from './film.js';
import { createStage } from './stage.js';
import { createWho } from './who.js';

const root = document.documentElement;
// the bundle lies in <base>static/: everything else is addressed from the site's base path
const base = document.currentScript ? new URL('..', document.currentScript.src).pathname : '/iphone-mcp/';

// The display type changes its voice when the agent takes over (casual to mono). The font that can travel between
// the two is fetched only when that moment comes near; until then two small fonts show the two ends.
let morphing = false;
function morph() {
  if (morphing || !window.FontFace) return;
  morphing = true;
  const face = new FontFace('Recursive Flex', `url(${base}static/fonts/recursive-flex.woff2) format("woff2")`, { weight: '700 900' });
  face.load().then((f) => { document.fonts.add(f); root.classList.add('morph'); }, () => {});
}

// resolves once the page has painted its text and the browser has a quiet moment
function painted() {
  return new Promise((done) => {
    const go = () => (window.requestIdleCallback ? requestIdleCallback(() => done(), { timeout: 1200 }) : setTimeout(done, 300));
    const seen = () => performance.getEntriesByName('first-contentful-paint').length > 0;
    const wait = () => (seen() ? go() : setTimeout(wait, 100));
    if (document.readyState === 'complete') wait(); else addEventListener('load', wait, { once: true });
  });
}

async function start() {
  if (!root.classList.contains('motion')) return;      // set by the inline line in <head>
  const mobile = matchMedia('(max-width: 760px), (max-aspect-ratio: 4/5)').matches;   // same query as landing.css
  const film = await loadFilm(base + 'media/film/' + (mobile ? 'm/' : 'd/'));
  let stage = null;
  const who = createWho({
    speedAt: (y) => stage.speedAt(y),
    onChange: (s) => { if (stage) stage.setState(s); if (s.driver === 'agent') morph(); },
  });
  stage = createStage({ film, mobile, base });
  stage.setState(who.state);
  root.classList.add('film-ready');
  const loop = (now) => { stage.tick(now, who.step); requestAnimationFrame(loop); };
  requestAnimationFrame(loop);
  // Everything heavy after the first paint: the film is fetched in stretches around the scroll position, so
  // the first view costs the hero alone.
  painted().then(() => { film.start(stage.here); stage.startVideo(); });
  addEventListener('scroll', function near() {
    if (scrollY > innerHeight * 6) { morph(); removeEventListener('scroll', near); }
  }, { passive: true });
}

// a table wider than its box says so: its right edge fades until it is scrolled to the end
for (const box of document.querySelectorAll('.table-wrap')) {
  const mark = () => box.classList.toggle('more', box.scrollLeft + box.clientWidth < box.scrollWidth - 4);
  box.addEventListener('scroll', mark, { passive: true });
  addEventListener('resize', mark);
  mark();
}

start().catch(() => {
  root.classList.remove('motion', 'film-ready');       // no film: fall back to the still page
  const who = $('#who'); if (who) who.hidden = true;
});
