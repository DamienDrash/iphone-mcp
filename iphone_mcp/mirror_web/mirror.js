// SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// The floating iPhone: device frame, agent capsule and tool dock around pymobiledevice3's viewer, whose script
// decodes the picture and sends the input. It runs before this one; its page elements stay in the document and
// are operated from here. mirror.py puts VIEW_ONLY, TEXT and FRAMES in front of this file.
(() => {
    const IN_WINDOW = navigator.userAgent.includes('iphone-mcp-window');
    const POLL_MS = 300;
    const QUIET_MS = 2500;
    const MARGIN = {top: 58, right: 66, bottom: 26, left: 22};
    const EDGES = ['top', 'right', 'bottom', 'left'];
    const CORNERS = ['TopLeft', 'TopRight', 'BottomRight', 'BottomLeft'];
    const ICONS = {
        home: '<rect x="4" y="4" width="16" height="16" rx="5"/>',
        rotate: '<path d="M19 8a8 8 0 1 0 1 6"/><path d="M20 3v5h-5"/>',
        screenshot: '<path d="M4 9V6a2 2 0 0 1 2-2h3M15 4h3a2 2 0 0 1 2 2v3M20 15v3a2 2 0 0 1-2 2h-3M9 20H6a2 2 0 0 1-2-2v-3"/>',
        record: '<circle cx="12" cy="12" r="8"/><circle class="fill" cx="12" cy="12" r="3.5"/>',
        sound: '<path d="M4 10v4h4l5 4V6L8 10z"/><path d="M16.5 9a4 4 0 0 1 0 6M19 6.5a8 8 0 0 1 0 11"/>',
        clipboard: '<rect x="5" y="5" width="14" height="16" rx="3"/><path d="M9 5a3 3 0 0 1 6 0"/><path d="M9 11h6M9 15h4"/>',
        awake: '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4"/>',
        more: '<circle class="fill" cx="5.5" cy="12" r="1.6"/><circle class="fill" cx="12" cy="12" r="1.6"/><circle class="fill" cx="18.5" cy="12" r="1.6"/>',
    };
    const $ = (id) => document.getElementById(id);
    const make = (tag, props = {}, ...children) => {
        const element = Object.assign(document.createElement(tag), props);
        element.append(...children);
        return element;
    };
    const press = (id) => $(id).click();
    const screen = $('c');
    const device = $('device-frame');
    document.body.className = [IN_WINDOW ? 'in-window' : 'in-tab', VIEW_ONLY ? 'view-only' : ''].join(' ');

    // ---------- device frame ----------
    const cutout = make('div', {id: 'cutout'});
    const homeButton = make('div', {id: 'home-button'});
    device.append(cutout, homeButton);
    let shown = '';  // model screen and turn of the last layout; when it changes, the window follows

    function frameFor(width, height) {
        const off = (f) => Math.abs(f.width - width) + Math.abs(f.height - height);
        const best = [...FRAMES].sort((a, b) => off(a) - off(b))[0];
        if (best && off(best) < 0.03 * (width + height)) return best;
        const scale = Math.max(width, height) > 1800 ? 3 : 2;
        const tablet = width / height > 0.62;
        const corner = tablet ? 20 : 50;
        const edge = tablet ? 26 : 20;
        return {width, height, scale, corners: Array(4).fill(corner), border: Array(4).fill(edge),
                cutout: '', cutout_size: [0, 0], buttons: []};
    }

    function layout() {
        if (!screen.width || !screen.height) return;
        let turn = Math.round(visualRotation / 90);
        let [width, height] = turn % 2 ? [screen.height, screen.width] : [screen.width, screen.height];
        if (width > height) {  // iOS drew the picture sideways itself
            [width, height] = [height, width];
            turn -= 1;
        }
        turn = ((turn % 4) + 4) % 4;
        const f = frameFor(width, height);
        const turned = (list) => list.map((_, i) => list[(i - turn + 4) % 4]);
        const border = turned(f.border);
        const corners = turned(f.corners);
        const screenSize = [width / f.scale, height / f.scale];
        const outer = [screenSize[0] + f.border[1] + f.border[3], screenSize[1] + f.border[0] + f.border[2]];
        const [w, h] = turn % 2 ? [outer[1], outer[0]] : outer;
        const room = [innerWidth - MARGIN.left - MARGIN.right, innerHeight - MARGIN.top - MARGIN.bottom];
        const s = Math.max(0.1, Math.min(room[0] / w, room[1] / h, 1.6) * (IN_WINDOW ? 1 : zoom));
        const px = (points) => `${points * s}px`;

        const [sw, sh] = turn % 2 ? [screenSize[1], screenSize[0]] : screenSize;
        screen.style.width = px(sw);
        screen.style.height = px(sh);
        device.style.padding = border.map(px).join(' ');
        const thin = Math.min(...f.border);
        CORNERS.forEach((name, i) => {
            screen.style[`border${name}Radius`] = px(corners[i]);
            device.style[`border${name}Radius`] = px(Math.max(corners[i], f.cutout ? 0 : 33) + thin);
        });
        device.style.setProperty('--s', s);

        document.querySelectorAll('.hw').forEach((button) => { button.hidden = true; });
        for (const [name, edge, start, length] of f.buttons) {
            const button = device.querySelector(`.hw[data-btn="${name}"]`);
            if (!button) continue;
            // Distances run clockwise around the device, so turning it only changes the edge
            const side = EDGES.indexOf(edge);
            const along = (i) => (i % 2 ? outer[1] : outer[0]);
            const clockwise = side < 2 ? start : along(side) - start - length;
            const now = (side + turn) % 4;
            const from = now < 2 ? clockwise : along(side) - clockwise - length;
            button.hidden = false;
            button.style.cssText = now % 2
                ? `${EDGES[now]}:${px(-4)};top:${px(from)};height:${px(length)};width:${px(4)}`
                : `${EDGES[now]}:${px(-4)};left:${px(from)};width:${px(length)};height:${px(4)}`;
        }

        const drawCutout = f.cutout && !turn;  // sideways iOS leaves no room for it in the mirrored picture
        cutout.hidden = !drawCutout;
        cutout.className = f.cutout;
        if (drawCutout) {
            const [cw, ch] = f.cutout_size;
            const top = f.cutout === 'notch' ? -1 : f.corners[1] > 60 ? 14 : 11;
            cutout.style.cssText = `width:${px(cw)};height:${px(ch)};left:${px(f.border[3] + (screenSize[0] - cw) / 2)};top:${px(f.border[0] + top)}`;
        }
        homeButton.hidden = !!f.cutout || f.border[2] < 60;
        homeButton.style.cssText = EDGES[(2 + turn) % 4] + `:${px(f.border[2] / 2 - 29)};width:${px(58)};height:${px(58)};`
            + (turn % 2 ? `top:calc(50% - ${px(29)})` : `left:calc(50% - ${px(29)})`);

        const key = `${f.width}x${f.height}/${turn % 2}`;
        if (IN_WINDOW && key !== shown && screen.width !== 300) {  // 300: no picture yet
            const long = shown ? Math.max(...room) : room[1];
            shown = key;
            const fit = long / Math.max(w, h);
            ask({size: [w * fit + MARGIN.left + MARGIN.right, h * fit + MARGIN.top + MARGIN.bottom]});
        }
    }
    window.removeEventListener('resize', fitCanvasToViewport);
    window.fitCanvasToViewport = layout;  // the viewer calls it whenever the picture changes its size
    window.addEventListener('resize', layout);

    // ---------- window ----------
    function ask(command) {
        fetch('/window', {method: 'POST', body: JSON.stringify(command)}).catch(lost);
    }
    function resizeBy(factor) {
        if (!IN_WINDOW) return setZoom(zoom * factor);
        ask({size: [(innerWidth - MARGIN.left - MARGIN.right) * factor + MARGIN.left + MARGIN.right,
            (innerHeight - MARGIN.top - MARGIN.bottom) * factor + MARGIN.top + MARGIN.bottom]});
    }

    if (IN_WINDOW) {  // a window has no downloads of its own
        window.downloadBlob = async (blob, name) => {
            const answer = await fetch(`/save?${name.split('.').pop()}`, {method: 'POST', body: blob});
            if (answer.ok) notice = Date.now() + 2500;
        };
    }

    // ---------- agent capsule ----------
    const line = make('span', {id: 'agent-line', textContent: TEXT.idle});
    const toggle = make('button', {id: 'agent-toggle', type: 'button', disabled: true, textContent: TEXT.pause});
    const capsule = make('div', {id: 'capsule', className: 'glass'}, make('i', {id: 'agent-dot'}), line, toggle);
    const marks = make('div', {id: 'agent-marks'});
    $('stage').append(capsule);
    document.body.append(marks);
    if (IN_WINDOW) {
        for (const handle of [capsule, device]) {
            if (!navigator.userAgent.includes('macos')) handle.classList.add('pywebview-drag-region');
            else handle.addEventListener('mousedown', (e) => { if (e.target === handle) ask({drag: true}); });
        }
    }

    let awakeOn = false;
    let notice = 0;  // until when the capsule shows a message instead
    let paused = false;
    let seen = null;  // number of the last activity shown

    function mark(touch) {
        const box = screen.getBoundingClientRect();
        touch.forEach(([x, y], i) => {
            const dot = make('div', {className: 'agent-mark'});
            dot.style.left = `${box.left + x * box.width}px`;
            dot.style.top = `${box.top + y * box.height}px`;
            dot.style.animationDelay = `${i * 120}ms`;
            dot.addEventListener('animationend', () => dot.remove());
            marks.append(dot);
        });
    }

    function show(state) {
        paused = state.paused;
        awakeOn = state.awake;
        const last = state.activity;
        const age = last ? Math.max(0, Date.now() / 1000 - last.time) : Infinity;
        document.body.classList.toggle('paused', paused);
        document.body.classList.toggle('live', !paused && age < 5);
        toggle.textContent = paused ? TEXT.resume : TEXT.pause;
        toggle.disabled = false;
        capsule.title = paused ? TEXT.paused : '';
        if (Date.now() < notice) line.textContent = TEXT.saved;
        else if (paused) line.textContent = TEXT.paused_short;
        else if (!last) line.textContent = `${TEXT.agent} · ${TEXT.idle}`;
        else line.textContent = `${String(last.tool || '').replace(/^iphone_/, '')} · ${Math.round(age)} s`;
        if (last && seen !== null && last.n !== seen && last.touch) mark(last.touch);
        seen = last ? last.n : 0;
    }

    async function request(path, options = {}, silent = false) {
        const answer = await fetch(path, {cache: 'no-store', ...options});
        if (!answer.ok) throw new Error(`HTTP ${answer.status}`);
        if (!silent) show(await answer.json());
    }

    function lost() {  // never claim that the agent is paused when nobody can say so
        document.body.classList.remove('live', 'paused');
        line.textContent = TEXT.lost;
        toggle.disabled = true;
    }

    toggle.addEventListener('click', () => {
        toggle.disabled = true;
        request(paused ? '/agent/resume' : '/agent/pause', {method: 'POST'}).catch(lost);
    });

    // ---------- recording ----------
    // Of the mirrored picture and, when it is switched on, the sound. Many iPhones refuse the recorder that
    // Apple's developer services offer, so nothing is asked of the iPhone.
    let soundTap = null;  // where the viewer's sound passes through on its way to the speakers
    window.AudioContext = class extends AudioContext {
        #tap = null;
        get destination() {
            if (!this.#tap) {
                this.#tap = this.createGain();
                this.#tap.connect(super.destination);
                soundTap = this.#tap;
            }
            return this.#tap;
        }
    };
    let recorder = null;
    function record() {
        if (recorder) return recorder.stop();
        const stream = screen.captureStream(60);
        if (audioActive && soundTap) {
            const copy = soundTap.context.createMediaStreamDestination();
            soundTap.connect(copy);
            stream.addTrack(copy.stream.getAudioTracks()[0]);
        }
        const mimeType = ['video/mp4', 'video/webm'].find((type) => MediaRecorder.isTypeSupported(type));
        const parts = [];
        recorder = new MediaRecorder(stream, {mimeType, videoBitsPerSecond: 12e6});
        recorder.addEventListener('dataavailable', (e) => parts.push(e.data));
        recorder.addEventListener('stop', () => {
            recorder = null;
            stream.getTracks().forEach((track) => track.stop());
            if (parts.length) downloadBlob(new Blob(parts, {type: mimeType}), `recording-${tsStamp()}.${mimeType.slice(6)}`);
            refresh();
        });
        recorder.start(1000);
        refresh();
    }

    // ---------- dock ----------
    const dock = make('div', {id: 'dock', className: 'glass'});
    const panels = {};
    function tool(name, action) {
        const button = make('button', {type: 'button', id: `tool-${name}`, title: TEXT[name]});
        button.setAttribute('aria-label', TEXT[name]);
        button.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[name]}</svg>`;
        button.addEventListener('click', action);
        dock.append(button);
        return button;
    }
    function open(name) {
        for (const [key, panel] of Object.entries(panels)) {
            const on = key === name && panel.hidden;
            panel.hidden = !on;
            $(`tool-${key}`).setAttribute('aria-expanded', String(on));
        }
    }
    function panel(name, ...content) {
        tool(name, () => open(name)).setAttribute('aria-expanded', 'false');
        panels[name] = make('div', {className: 'panel glass', hidden: true}, make('h2', {textContent: TEXT[name]}), ...content);
        $('stage').append(panels[name]);
    }
    const action = (text, run) => {
        const button = make('button', {type: 'button', className: 'row', textContent: text});
        button.addEventListener('click', run);
        return button;
    };

    if (!VIEW_ONLY) {
        tool('home', () => document.querySelector('#bottom-row [data-btn="home"]').click());
        tool('rotate', () => press('rotate-right'));
    }
    tool('screenshot', () => press('screenshot'));
    const recordTool = tool('record', record);
    const soundTool = tool('sound', () => press('sound-toggle'));
    const awakeTool = tool('awake', () => request(awakeOn ? '/awake/off' : '/awake/on', {method: 'POST'}, true).catch(lost));
    awakeTool.setAttribute('aria-pressed', 'false');
    if (!VIEW_ONLY) {
        $('clipboard-text').placeholder = '';
        $('clipboard-text').setAttribute('aria-label', TEXT.clipboard);
        $('clipboard-send').textContent = TEXT.clipboard_send;
        $('clipboard-get').textContent = TEXT.clipboard_get;
        panel('clipboard', $('clipboard-panel'));
    }
    const size = make('div', {className: 'row'}, make('span', {textContent: TEXT.size}));
    [['−', 1 / 1.15], ['+', 1.15]].forEach(([sign, factor]) => {
        const button = make('button', {type: 'button', textContent: sign});
        button.setAttribute('aria-label', `${TEXT.size} ${sign}`);
        button.addEventListener('click', () => resizeBy(factor));
        size.append(button);
    });
    const facts = make('p', {className: 'facts'});
    const more = [size];
    if (IN_WINDOW) {
        const pin = action(TEXT.on_top, () => {
            const on = pin.getAttribute('aria-pressed') !== 'true';
            pin.setAttribute('aria-pressed', String(on));
            ask({on_top: on});
        });
        pin.setAttribute('aria-pressed', 'false');
        more.push(pin);
    }
    if (!VIEW_ONLY) more.push(action(TEXT.appearance, () => press('style-toggle')));
    more.push(action(TEXT.restart, () => press('restart')));
    if (IN_WINDOW) more.push(action(TEXT.close, () => ask({close: true})));
    panel('more', ...more, facts);
    $('stage').append(dock);

    document.addEventListener('pointerdown', (e) => {
        if (!e.target.closest('.panel, #dock')) open(null);
    });

    // ---------- the page's own state ----------
    let quiet = 0;
    function awake() {
        document.body.classList.remove('quiet');
        clearTimeout(quiet);
        quiet = setTimeout(() => {
            const busy = Object.values(panels).some((p) => !p.hidden) || dock.matches(':hover, :focus-within');
            document.body.classList.toggle('quiet', !busy);
            if (busy) awake();
        }, QUIET_MS);
    }
    ['pointermove', 'pointerdown', 'focusin'].forEach((name) => document.addEventListener(name, awake));
    awake();

    function refresh() {
        recordTool.classList.toggle('on', !!recorder);
        soundTool.classList.toggle('on', audioActive);
        awakeTool.classList.toggle('on', awakeOn);
        awakeTool.setAttribute('aria-pressed', String(awakeOn));
        const heat = $('temperature');
        facts.textContent = [$('fps').textContent, heat.classList.contains('hidden') ? '' : heat.textContent.trim(),
            VIEW_ONLY ? TEXT.view_only : ''].filter(Boolean).join(' · ');
    }

    (async function poll() {
        await request('/agent').catch(lost);
        refresh();
        setTimeout(poll, POLL_MS);
    })();
    (async () => {
        const test = {codec: 'hev1.1.6.L150.B0'};
        const known = window.VideoDecoder && (await VideoDecoder.isConfigSupported(test).catch(() => null))?.supported;
        if (!known) device.append(make('div', {id: 'no-codec', textContent: TEXT.no_codec}));
    })();
    layout();
})();
