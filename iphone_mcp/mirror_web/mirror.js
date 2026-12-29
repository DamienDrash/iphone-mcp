// SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// The agent bar on top of pymobiledevice3's viewer. mirror.py puts VIEW_ONLY and TEXT in front of this file.
(() => {
    const POLL_MS = 300;
    const make = (tag, id, text = '') => Object.assign(document.createElement(tag), {id, textContent: text});
    const bar = make('div', 'agent-bar');
    const line = make('span', 'agent-line');
    const toggle = Object.assign(make('button', 'agent-toggle'), {type: 'button', className: 'btn'});
    const marks = make('div', 'agent-marks');
    bar.append(make('b', '', TEXT.agent), line, toggle);
    const brand = document.getElementById('brand');
    if (brand) {
        brand.textContent = VIEW_ONLY ? `iphone-mcp · ${TEXT.view_only}` : 'iphone-mcp';
        brand.title = 'Viewer: pymobiledevice3 (GPL-3.0)';
        brand.after(bar);
    } else {
        document.body.prepend(bar);
    }
    document.body.append(marks);
    document.body.classList.toggle('view-only', VIEW_ONLY);

    let paused = false;
    let seen = null;  // number of the last activity shown

    function mark(touch) {
        const canvas = document.getElementById('c');
        if (!canvas) return;
        const box = canvas.getBoundingClientRect();
        touch.forEach(([x, y], i) => {
            const dot = document.createElement('div');
            dot.className = 'agent-mark';
            dot.style.left = `${box.left + x * box.width}px`;
            dot.style.top = `${box.top + y * box.height}px`;
            dot.style.animationDelay = `${i * 120}ms`;
            dot.addEventListener('animationend', () => dot.remove());
            marks.append(dot);
        });
    }

    function show(state) {
        paused = state.paused;
        const last = state.activity;
        const age = last ? Math.max(0, Date.now() / 1000 - last.time) : Infinity;
        bar.classList.toggle('paused', paused);
        bar.classList.toggle('live', !paused && age < 5);
        toggle.textContent = paused ? TEXT.resume : TEXT.pause;
        toggle.disabled = false;
        if (paused) line.textContent = TEXT.paused;
        else if (!last) line.textContent = TEXT.idle;
        else line.textContent = `${String(last.tool || '').replace(/^iphone_/, '')} · ${Math.round(age)} s`;
        if (last && seen !== null && last.n !== seen && last.touch) mark(last.touch);
        seen = last ? last.n : 0;
    }

    async function request(path, options = {}) {
        const answer = await fetch(path, {cache: 'no-store', ...options});
        if (!answer.ok) throw new Error(`HTTP ${answer.status}`);
        show(await answer.json());
    }

    function lost() {  // never claim that the agent is paused when nobody can say so
        bar.classList.remove('live', 'paused');
        line.textContent = TEXT.lost;
        toggle.disabled = true;
    }

    toggle.addEventListener('click', () => {
        toggle.disabled = true;
        request(paused ? '/agent/resume' : '/agent/pause', {method: 'POST'}).catch(lost);
    });
    (async function poll() {
        await request('/agent').catch(lost);
        setTimeout(poll, POLL_MS);
    })();
})();
