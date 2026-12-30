// SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
// SPDX-License-Identifier: GPL-3.0-or-later
//
// Who is scrolling this page: the visitor or "the agent" (a few lines that scroll for them). The capsule in
// the header says who, any touch pauses the agent, and the last screen shows the measured split.
import { $, $$ } from './util.js';

export function createWho({ speedAt, onChange }) {
  const root = document.documentElement;
  const state = { driver: 'you', paused: false, gesture: 'scroll', you: 0, agent: 0 };
  const text = $('#who-text'), mirrorText = $('#mcap-text');
  const toggles = $$('[data-agent-toggle]');
  const flood = $('#flood');
  let pos = 0, byAgent = false, lastY = scrollY;

  function render() {
    root.dataset.driver = state.driver;
    if (state.paused) root.dataset.paused = ''; else delete root.dataset.paused;
    text.textContent = state.paused ? 'Agent paused' : state.driver === 'agent' ? 'agent · scroll' : 'you · ' + state.gesture;
    mirrorText.textContent = state.paused ? 'Agent paused' : 'agent · working';
    for (const b of toggles) b.textContent = state.paused ? 'Resume agent' : 'Pause agent';
    const total = state.you + state.agent;
    const a = total ? Math.round(100 * state.agent / total) : 0;
    $('#tally-agent').textContent = a;
    $('#tally-you').textContent = 100 - a;
    onChange(state);
  }
  function pause() { state.paused = true; render(); }
  function resume() { state.paused = false; pos = scrollY; render(); }
  for (const b of toggles) {
    b.addEventListener('click', () => {
      const r = b.getBoundingClientRect();       // the colour of the new state floods out from the button
      flood.style.setProperty('--fx', r.left + r.width / 2 + 'px');
      flood.style.setProperty('--fy', r.top + r.height / 2 + 'px');
      if (state.paused) resume(); else pause();
    });
  }

  function start(fromTop) {
    if (fromTop) scrollTo(0, 0);
    pos = scrollY;
    state.driver = 'agent'; state.paused = false; render();
  }
  $$('[data-agent-start]').forEach((b) => b.addEventListener('click', () => start(false)));
  $$('[data-agent-restart]').forEach((b) => b.addEventListener('click', () => start(true)));

  // the agent of this page: it scrolls, nothing more
  function step(dt) {
    if (state.driver !== 'agent' || state.paused) return;
    const end = root.scrollHeight - innerHeight;
    pos = Math.min(end, pos + speedAt(pos) * dt);
    byAgent = true;
    scrollTo(0, pos);
    if (pos >= end - 1) {                          // done: the page is yours again
      state.driver = 'you'; state.gesture = 'scroll'; render();
      $$('[data-agent-restart]').forEach((b) => { b.hidden = false; });
    }
  }

  // a person's input while the agent scrolls pauses it, exactly as the mirror's button would
  function person(gesture) {
    if (state.driver === 'agent' && !state.paused) { pause(); return; }
    if (state.driver === 'you' && state.gesture !== gesture) { state.gesture = gesture; render(); }
  }
  addEventListener('wheel', () => person('scroll'), { passive: true });
  addEventListener('touchmove', () => person('swipe'), { passive: true });
  addEventListener('keydown', (e) => {
    if (['ArrowDown', 'ArrowUp', 'PageDown', 'PageUp', 'Home', 'End', ' '].includes(e.key)) person('key');
  });
  addEventListener('pointerdown', (e) => {         // a dot marks each tap
    if (e.target.closest && e.target.closest('button, input, a, summary')) return;
    if (state.driver === 'agent' && !state.paused) pause();            // a tap or a click is a touch too
    else if (state.driver === 'you' && !state.paused) { state.gesture = 'tap'; render(); }
    const d = document.createElement('span');
    d.className = 'tapdot'; d.style.left = e.clientX + 'px'; d.style.top = e.clientY + 'px';
    document.body.append(d); setTimeout(() => d.remove(), 600);
  }, { passive: true });
  addEventListener('scroll', () => {
    const dy = Math.abs(scrollY - lastY); lastY = scrollY;
    if (byAgent) { state.agent += dy; byAgent = false; } else state.you += dy;
  }, { passive: true });

  for (const id of ['who', 'handover', 'handover-note', 'try-pause', 'tally', 'apart-self', 'mcap']) $('#' + id).hidden = false;
  render();
  return { state, step, render };
}
