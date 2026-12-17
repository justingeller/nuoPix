// nouPix · js/paint.js
// Paint: interactive content painted with light. A painting per zone, kept in memory and never saved: strokes from
// the Remote page's Interact on a phone, or from the Interact window on this computer, laid with a brush (Glow, Neon,
// Smoke, or the eraser) in a colour from a wheel or the palette. Loaded by index.html and by remote.html: the painting
// and the pad (paintPad) need nothing else, so the phone paints the same strokes on its own copy as it sends them; the
// parts that tie it to zones and layers (paintOfZone, paintInput, drawPaint) run in the main window only.

const PAINT_BRUSHES = [['glow', 'Glow'], ['neon', 'Neon'], ['smoke', 'Smoke']];
const PAINT_W = 320;   // a painting's width in its own pixels: the LEDs need no more (its height follows the zone)
const PAINT_SIZES = [3, 5, 8, 12, 17];   // a brush's radius at each of its five sizes, at that width
const PAINT_HEX = /^#[0-9a-f]{6}$/i;
// The palette: colours LEDs show well, at full light (the zone's level dims them)
const PAINT_COLORS = [['#ffffff', 'White'], ['#ffc88c', 'Warm white'], ['rainbow', 'Rainbow'], ['#ff0000', 'Red'], ['#ff5000', 'Orange'],
  ['#ff9600', 'Amber'], ['#ffe600', 'Yellow'], ['#a0ff00', 'Lime'], ['#00ff3c', 'Green'], ['#00ffa0', 'Mint'], ['#00e1ff', 'Cyan'],
  ['#0096ff', 'Sky'], ['#0032ff', 'Blue'], ['#3c00ff', 'Indigo'], ['#8c00ff', 'Violet'], ['#c800ff', 'Purple'], ['#ff00c8', 'Magenta'],
  ['#ff3c8c', 'Pink']];
const paintC = (v, a, b) => (v < a ? a : v > b ? b : v);

// ---------- a painting: a transparent canvas (layers below show where nothing is painted), its fingers, its smoke
function newPainting(aspect) {
  aspect = paintC(+aspect || 1.6, 0.05, 20);
  const w = PAINT_W, h = Math.round(paintC(PAINT_W / aspect, 8, 1024));
  const cv = document.createElement('canvas');
  cv.width = w; cv.height = h;
  return { cv, x: cv.getContext('2d', { willReadFrequently: true }), w, h, aspect, parts: [], hue: 200, fingers: new Map(), at: 0 };
}
// A brush as it travels in a message: colour (a hex or 'rainbow'), kind, size 1–5, eraser; anything else made safe
function paintBrush(b) {
  b = b && typeof b === 'object' ? b : {};
  return { c: b.c === 'rainbow' || PAINT_HEX.test(b.c) ? b.c : '#ffffff', k: PAINT_BRUSHES.some(x => x[0] === b.k) ? b.k : 'glow',
    s: paintC(Math.round(+b.s) || 3, 1, 5), e: !!b.e };
}
// The same colour see-through: a soft edge fades to it, not to black, so it leaves no dark ring over what is under it
const paintClear = c => (c[0] === '#' ? c + '00' : c.replace(')', ' / 0)'));
function paintGlow(P, x, y, r, c, a) {
  const g = P.x.createRadialGradient(x, y, 0, x, y, r * 2.2);
  g.addColorStop(0, c); g.addColorStop(0.4, c); g.addColorStop(1, paintClear(c));
  P.x.globalAlpha = a; P.x.fillStyle = g; P.x.beginPath(); P.x.arc(x, y, r * 2.2, 0, Math.PI * 2); P.x.fill(); P.x.globalAlpha = 1;
}
// One piece of a stroke, from a to b in the painting's pixels, laid over what is there as paint is: the newest
// stroke on top, its soft edges letting what is under show through, so colours over each other never add up to white
function paintSeg(P, ax, ay, bx, by, b) {
  const x = P.x, r = PAINT_SIZES[b.s - 1] * P.w / PAINT_W;
  const c = b.c === 'rainbow' ? `hsl(${Math.round(P.hue) % 360} 100% 50%)` : b.c;
  x.lineCap = 'round';
  if (b.e) {
    x.globalCompositeOperation = 'destination-out'; x.strokeStyle = '#000'; x.lineWidth = r * 3;
    x.beginPath(); x.moveTo(ax, ay); x.lineTo(bx, by); x.stroke();
  } else {
    x.globalCompositeOperation = 'source-over';
    if (b.k === 'glow') {
      const n = Math.max(1, Math.ceil(Math.hypot(bx - ax, by - ay) / (r * 0.6)));
      for (let i = 1; i <= n; i++) paintGlow(P, ax + (bx - ax) * i / n, ay + (by - ay) * i / n, r, c, 1);
    } else if (b.k === 'neon') {
      x.strokeStyle = c;
      x.globalAlpha = 0.35; x.lineWidth = r * 3.2; x.beginPath(); x.moveTo(ax, ay); x.lineTo(bx, by); x.stroke();
      x.globalAlpha = 1; x.lineWidth = Math.max(1.2, r * 0.55); x.beginPath(); x.moveTo(ax, ay); x.lineTo(bx, by); x.stroke();
    } else if (P.parts.length < 600) {
      // smoke: soft puffs that rise, grow and thin out (drawn by paintStep)
      for (let i = 0; i < 2; i++) P.parts.push({ x: bx + (Math.random() - 0.5) * r, y: by + (Math.random() - 0.5) * r, vx: (Math.random() - 0.5) * 14, vy: -6 - Math.random() * 10, life: 1.6 + Math.random(), t: 0, c, r: r * 0.8 });
    }
  }
  x.globalCompositeOperation = 'source-over'; x.globalAlpha = 1;
}
// A finger's points (x, y, x, y… from 0 to 1 across and down the zone): a new stroke starts with a dot, the rest go on
// from where that finger was
function paintPoints(P, key, fresh, pts, b) {
  let last = fresh ? null : P.fingers.get(key) || null;
  for (let i = 0; i + 1 < pts.length; i += 2) {
    const px = +pts[i], py = +pts[i + 1];
    if (!isFinite(px) || !isFinite(py)) continue;
    const x = paintC(px, -0.5, 1.5) * P.w, y = paintC(py, -0.5, 1.5) * P.h;
    if (last) { P.hue += Math.hypot(x - last[0], y - last[1]) * 300 / P.w; paintSeg(P, last[0], last[1], x, y, b); }
    else paintSeg(P, x, y, x, y, b);
    last = [x, y];
  }
  if (last) P.fingers.set(key, last);
}
function paintWipe(P) { P.x.clearRect(0, 0, P.w, P.h); P.parts = []; }
// Over time (now: ms): the smoke's puffs rise, grow and thin out; the rest stays as painted
function paintStep(P, now) {
  const dt = P.at ? Math.min(0.1, (now - P.at) / 1000) : 0;
  P.at = now;
  if (!(dt > 0) || !P.parts.length) return;
  const x = P.x;
  x.globalCompositeOperation = 'source-over';
  P.parts = P.parts.filter(p => (p.t += dt) < p.life);
  for (const p of P.parts) { p.x += p.vx * dt; p.y += p.vy * dt; p.r += dt * 6; paintGlow(P, p.x, p.y, p.r, p.c, 0.35 * (1 - p.t / p.life)); }
  x.globalCompositeOperation = 'source-over';
}

// ---------- the pad: a black area where the zone is, its fixtures faint on it; Done and a Clear held half a second.
// Its tools (Color, Brush, Size, Erase) are a dock in the thumb's reach on a phone, each opening a sheet over the pad
// (along the right edge when the phone is turned), and all at once in a panel beside the pad on a wide screen.
// o: { name, aspect, map (0..1 pairs, or a function giving them), painting (the one to show, or a function giving it;
// none on a phone: the pad keeps its own copy), send(m) with m: { b, f: [[finger, fresh, [x, y…]]], up: [fingers] } or
// { clear: 1 }, done() }. Returns { el, destroy }.
function paintPad(doc, o) {
  const win = doc.defaultView;
  const mk = (tag, attrs, ...kids) => {
    const e = doc.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) if (v != null && v !== false) { if (k === 'html') e.innerHTML = v; else e.setAttribute(k, v === true ? '' : v); }
    for (const k of kids) if (k != null) e.append(k);
    return e;
  };
  const ICON = {
    glow: '<circle cx="12" cy="12" r="3"/><circle cx="12" cy="12" r="7" opacity=".45"/><circle cx="12" cy="12" r="10" opacity=".2"/>',
    neon: '<path d="M3 17c4-9 7 2 11-6s5-3 7-5"/>',
    smoke: '<path d="M7 18c-3 0-4-3-2-5-1-3 2-5 4-4 1-3 6-3 7 0 3 0 4 3 3 5 2 2 0 5-3 4"/>',
    erase: '<path d="M4 16l8-9 7 6-6 7H8z"/><path d="M10 20h10"/>',
  };
  const svg = k => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICON[k]}</svg>`;
  const RAINBOW = 'conic-gradient(#ff0000,#ffe600,#00ff3c,#00e1ff,#0032ff,#c000ff,#ff0000)';
  const fillOf = c => (c === 'rainbow' ? RAINBOW : c);
  const nameOf = c => (PAINT_COLORS.find(x => x[0] === c) || [0, ''])[1];
  // this pad's own choices; the last colours picked are kept on this device
  const S = { c: '#00e1ff', k: 'glow', s: 3, e: false, open: null };
  let recent = [];
  try { recent = JSON.parse(win.localStorage.getItem('noupix.paintRecent') || '[]').filter(c => PAINT_HEX.test(c)).slice(0, 6); } catch (e) { recent = []; }
  const brush = () => ({ c: S.c, k: S.k, s: S.s, e: S.e });
  const mine = o.painting ? null : newPainting(o.aspect);
  const shown = () => (typeof o.painting === 'function' ? o.painting() : o.painting) || mine;

  // every part that shows a choice registers how to show it again; sync() runs those still on the page
  const syncers = new Set();
  const live = (node, f) => { syncers.add([node, f]); f(); return node; };
  const sync = () => { for (const it of syncers) if (it[0].isConnected) it[1](); else syncers.delete(it); };

  const cv = mk('canvas'), sheet = mk('div', { class: 'pp-sheet', role: 'dialog' }), hint = mk('div', { class: 'pp-hint' });
  const holdBar = mk('span', { class: 'pp-hold' });
  const clearBtn = mk('button', { class: 'pp-tb pp-clear', type: 'button', 'aria-label': 'Clear: hold to wipe the painting' }, 'Clear', holdBar);
  const doneBtn = mk('button', { class: 'pp-tb', type: 'button' }, 'Done');
  const area = mk('div', { class: 'pp-area' }, cv, hint, sheet);
  const dockBtn = (k, label, inner) => mk('button', { class: 'pp-db', type: 'button', 'data-k': k, 'aria-label': label, html: inner + `<span>${label}</span>` });
  const dock = mk('nav', { class: 'pp-dock', 'aria-label': 'Paint tools' },
    dockBtn('color', 'Color', '<i class="pp-cdot"></i>'), dockBtn('brush', 'Brush', svg(S.k)),
    dockBtn('size', 'Size', '<svg viewBox="0 0 24 24" aria-hidden="true"><circle class="pp-sz" cx="12" cy="12" r="7"/></svg>'),
    dockBtn('erase', 'Erase', svg('erase')));
  live(dock, () => {
    dock.querySelector('.pp-cdot').style.background = fillOf(S.c);
    dock.querySelector('[data-k=brush] svg').innerHTML = ICON[S.k];
    dock.querySelector('.pp-sz').setAttribute('r', 2 + S.s * 1.6);
    for (const b of dock.querySelectorAll('.pp-db')) b.classList.toggle('on', b.dataset.k === 'erase' ? S.e : b.dataset.k === S.open);
    dock.querySelector('[data-k=erase]').setAttribute('aria-pressed', String(S.e));
  });
  const side = mk('aside', { class: 'pp-side', 'aria-label': 'Paint tools' });
  const el = mk('div', { class: 'ppad' },
    mk('div', { class: 'pp-top' }, doneBtn, mk('span', { class: 'pp-name' }, mk('b', null, o.name || 'Zone'), ' · Paint'), clearBtn),
    area, dock, side);
  const say = (t, ms = 1300) => { hint.textContent = t; hint.classList.add('on'); clearTimeout(say.t); say.t = setTimeout(() => hint.classList.remove('on'), ms); };

  // ---------- the choices, each a block used by a sheet (phone) and by the side panel (wide screen)
  const lbl = (a, val) => mk('div', { class: 'pp-lbl' }, mk('span', null, a), val || null);
  const setColor = (c, keep) => {
    S.c = c; S.e = false;
    if (keep && c !== 'rainbow') {
      recent = [c, ...recent.filter(x => x !== c)].slice(0, 6);
      try { win.localStorage.setItem('noupix.paintRecent', JSON.stringify(recent)); } catch (e) { /* not kept: fine */ }
    }
    sync();
  };
  const swatch = (c, name) => {
    const b = mk('button', { class: 'pp-sw' + (c === 'rainbow' ? ' rainbow' : ''), type: 'button', 'data-c': c, title: name || c, 'aria-label': name || c });
    b.style.background = fillOf(c);
    b.addEventListener('click', () => { setColor(c, !PAINT_COLORS.some(x => x[0] === c)); if (S.open === 'color') say(name || c, 700); });
    return live(b, () => b.classList.toggle('on', S.c === c));
  };
  // the colour wheel: hue round it, from white in the middle to the full colour at its edge (always at full light),
  // drawn once per pad
  const hsv2hex = (h, s) => { const f = n => { const k = (n + h / 60) % 6; return Math.round(255 * (1 - s * Math.max(0, Math.min(k, 4 - k, 1)))); }; return '#' + [f(5), f(3), f(1)].map(v => v.toString(16).padStart(2, '0')).join(''); };
  const hex2hs = hex => {
    const n = parseInt(hex.slice(1), 16), r = (n >> 16) / 255, g = (n >> 8 & 255) / 255, bl = (n & 255) / 255, mx = Math.max(r, g, bl), d = mx - Math.min(r, g, bl);
    let hh = 0; if (d) hh = mx === r ? ((g - bl) / d) % 6 : mx === g ? (bl - r) / d + 2 : (r - g) / d + 4;
    return [(hh * 60 + 360) % 360, mx ? d / mx : 0];
  };
  let wheelImg = null;
  const wheelImage = () => {
    if (wheelImg) return wheelImg;
    const N = 320, R = N / 2, c = doc.createElement('canvas'); c.width = c.height = N;
    const g = c.getContext('2d'), img = g.createImageData(N, N);
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      const dx = i - R + 0.5, dy = j - R + 0.5, r = Math.hypot(dx, dy) / R, at = (j * N + i) * 4;
      if (r > 1) continue;
      const n = parseInt(hsv2hex((Math.atan2(dy, dx) * 180 / Math.PI + 360) % 360, r).slice(1), 16);
      img.data[at] = n >> 16; img.data[at + 1] = n >> 8 & 255; img.data[at + 2] = n & 255; img.data[at + 3] = r > 0.992 ? Math.round((1 - r) * 255 / 0.008) : 255;
    }
    g.putImageData(img, 0, 0);
    return (wheelImg = c);
  };
  function colorBlock() {
    // what is picked: a large swatch, its name, its hex (typed too)
    const now = mk('span', { class: 'pp-now' }), name = mk('span', { class: 'pp-cname' });
    const hex = mk('input', { class: 'pp-hexin', type: 'text', maxlength: 7, spellcheck: 'false', autocomplete: 'off', 'aria-label': 'Hex colour' });
    hex.addEventListener('change', () => { const v = hex.value.trim().replace(/^#?/, '#').toLowerCase(); if (PAINT_HEX.test(v)) setColor(v, true); else sync(); });
    hex.addEventListener('keydown', e => { e.stopPropagation(); if (e.key === 'Enter') hex.blur(); });
    const headRow = live(mk('div', { class: 'pp-chead' }, now, mk('span', { class: 'pp-cinfo' }, name, hex)), () => {
      now.style.background = fillOf(S.c);
      name.textContent = S.c === 'rainbow' ? 'Rainbow' : nameOf(S.c) || 'Custom';
      if (doc.activeElement !== hex) hex.value = S.c === 'rainbow' ? '' : S.c.toUpperCase();
      hex.placeholder = S.c === 'rainbow' ? 'Along the stroke' : '';
    });
    const wc = mk('canvas', { width: 320, height: 320 }), thumb = mk('span', { class: 'pp-thumb' }), box = mk('div', { class: 'pp-wheel' }, wc, thumb);
    wc.getContext('2d').drawImage(wheelImage(), 0, 0);
    live(box, () => {
      thumb.hidden = S.c === 'rainbow';
      if (S.c === 'rainbow') return;
      const [hh, s] = hex2hs(S.c), a = hh * Math.PI / 180;
      thumb.style.left = 50 + 50 * s * Math.cos(a) + '%'; thumb.style.top = 50 + 50 * s * Math.sin(a) + '%'; thumb.style.background = S.c;
    });
    const pick = e => {
      const r = box.getBoundingClientRect(), dx = e.clientX - r.left - r.width / 2, dy = e.clientY - r.top - r.height / 2;
      setColor(hsv2hex((Math.atan2(dy, dx) * 180 / Math.PI + 360) % 360, Math.min(1, Math.hypot(dx, dy) / (r.width / 2))), false);
    };
    let down = false;
    box.addEventListener('pointerdown', e => { down = true; box.setPointerCapture(e.pointerId); pick(e); });
    box.addEventListener('pointermove', e => { if (down) pick(e); });
    const up = () => { if (!down) return; down = false; setColor(S.c, true); };
    box.addEventListener('pointerup', up); box.addEventListener('pointercancel', up);
    const pal = mk('div', { class: 'pp-pal' }, ...PAINT_COLORS.map(([c, n]) => swatch(c, n)));
    const rec = mk('div', { class: 'pp-pal pp-rec' });
    live(rec, () => {
      const key = recent.join();
      if (rec._key !== key) { rec._key = key; rec.replaceChildren(...(recent.length ? recent.map(c => swatch(c)) : [mk('span', { class: 'pp-empty' }, 'Colours you pick on the wheel show here')])); }
    });
    return mk('section', { class: 'pp-blk pp-color' }, lbl('Color'), headRow,
      mk('div', { class: 'pp-cpick' }, box, mk('div', { class: 'pp-sws' }, lbl('Palette'), pal, lbl('Recent'), rec)));
  }
  // (the side panel's has Erase as a fourth: the phone has it on the dock)
  function brushBlock(withErase) {
    const val = mk('span', { class: 'pp-val' });
    const tiles = mk('div', { class: 'pp-tiles' }, ...PAINT_BRUSHES.map(([v, n]) => {
      const b = mk('button', { class: 'pp-tile', type: 'button', 'data-k': v, html: svg(v) + `<span>${n}</span>` });
      b.addEventListener('click', () => { S.k = v; S.e = false; sync(); });
      return live(b, () => b.classList.toggle('on', S.k === v && !S.e));
    }), withErase ? eraseTile() : null);
    live(val, () => { val.textContent = S.e ? 'Erasing' : PAINT_BRUSHES.find(b => b[0] === S.k)[1]; });
    return mk('section', { class: 'pp-blk' }, lbl('Brush', val), tiles);
  }
  function sizeBlock() {
    const names = ['XS', 'S', 'M', 'L', 'XL'], val = mk('span', { class: 'pp-val' }), dot = mk('i');
    const inp = mk('input', { type: 'range', min: 1, max: 5, step: 1, value: S.s, 'aria-label': 'Brush size' });
    inp.addEventListener('input', () => { S.s = +inp.value; sync(); });
    live(val, () => {
      val.textContent = names[S.s - 1]; dot.style.width = dot.style.height = 4 + S.s * 7 + 'px';
      dot.style.background = S.e ? 'transparent' : fillOf(S.c); dot.classList.toggle('erase', S.e);
      if (doc.activeElement !== inp) inp.value = S.s;
    });
    return mk('section', { class: 'pp-blk' }, lbl('Size', val), mk('div', { class: 'pp-size' }, inp, mk('span', { class: 'pp-dot' }, dot)));
  }
  const toggleErase = () => { S.e = !S.e; sync(); say(S.e ? 'Erasing: your finger wipes' : 'Painting'); };
  function eraseTile() {
    const b = mk('button', { class: 'pp-tile pp-erase', type: 'button', html: svg('erase') + '<span>Erase</span>' });
    b.addEventListener('click', toggleErase);
    return live(b, () => { b.classList.toggle('on', S.e); b.setAttribute('aria-pressed', String(S.e)); });
  }
  side.append(colorBlock(), brushBlock(true), sizeBlock(),
    mk('p', { class: 'pp-keys' }, mk('b', null, '1–3'), ' brush ', mk('b', null, 'E'), ' erase ', mk('b', null, '[ ]'), ' size', mk('br'), 'Hold Clear to wipe the painting.'));

  // ---------- the sheets over the pad (phone)
  function openSheet(k) {
    S.open = S.open === k ? null : k;
    sheet.replaceChildren();
    sheet.classList.toggle('on', !!S.open);
    if (S.open) sheet.append(k === 'color' ? colorBlock() : k === 'brush' ? brushBlock() : sizeBlock());
    sync();
  }
  dock.addEventListener('click', e => {
    const b = e.target.closest('.pp-db');
    if (!b) return;
    // Erase is a switch, not a sheet: on, the finger wipes
    if (b.dataset.k === 'erase') { toggleErase(); return; }
    openSheet(b.dataset.k);
  });
  // a brush picked in its sheet: back to the pad
  sheet.addEventListener('click', e => { if (e.target.closest('.pp-tile') && S.open === 'brush') setTimeout(() => { if (S.open === 'brush') openSheet('brush'); }, 220); });

  // keys, on a computer: E erase, [ ] size, 1–3 brush
  const onKey = e => {
    if (e.target && e.target.tagName === 'INPUT' && e.target.type === 'text') return;
    if (e.key === 'e' || e.key === 'E') toggleErase();
    else if (e.key === '[' || e.key === ']') { S.s = paintC(S.s + (e.key === ']' ? 1 : -1), 1, 5); sync(); }
    else if (/^[1-3]$/.test(e.key)) { S.k = PAINT_BRUSHES[+e.key - 1][0]; S.e = false; sync(); }
    else return;
    e.preventDefault();
  };
  doc.addEventListener('keydown', onKey);

  // ---------- fingers: each its own stroke, sent about 30 times a second with every point since the last time
  let box = { x: 0, y: 0, w: 1, h: 1 }, dpr = 1, hover = null;
  const fit = () => {
    dpr = Math.min(2, win.devicePixelRatio || 1);
    const r = area.getBoundingClientRect(), a = o.aspect || 1.6;
    if (!r.width || !r.height) return;
    cv.width = Math.round(r.width * dpr); cv.height = Math.round(r.height * dpr);
    // room round the zone on a large screen, none to spare on a phone
    const m = Math.min(r.width, r.height) > 420 ? 28 : 4;
    const w = Math.min(r.width - 2 * m, (r.height - 2 * m) * a), hh = w / a;
    box = { x: (r.width - w) / 2, y: (r.height - hh) / 2, w, h: hh };
  };
  const ro = new win.ResizeObserver(fit); ro.observe(area);
  const fingers = new Map(), ups = [];
  let lastSend = 0, pending = 0;
  const flush = () => {
    pending = 0; lastSend = win.performance.now();
    const f = [];
    for (const [id, F] of fingers) if (F.pts.length) { f.push([id, F.fresh ? 1 : 0, F.pts]); F.pts = []; F.fresh = false; }
    if (!f.length && !ups.length) return;
    o.send({ b: brush(), f, up: ups.splice(0) });
  };
  const soon = () => { if (win.performance.now() - lastSend > 33) flush(); else if (!pending) pending = win.setTimeout(flush, 33); };
  const at = e => { const r = area.getBoundingClientRect(); return [(e.clientX - r.left - box.x) / box.w, (e.clientY - r.top - box.y) / box.h]; };
  const add = (id, p, fresh) => {
    const F = fingers.get(id);
    F.pts.push(Math.round(p[0] * 1e4) / 1e4, Math.round(p[1] * 1e4) / 1e4);
    if (mine) paintPoints(mine, id, fresh, p, brush());
  };
  area.addEventListener('pointerdown', e => {
    if (e.target.closest('.pp-sheet')) return;
    if (S.open) { openSheet(S.open); return; }   // a tap outside a sheet closes it first
    area.setPointerCapture(e.pointerId);
    fingers.set(e.pointerId, { pts: [], fresh: true });
    add(e.pointerId, at(e), true); soon();
  });
  area.addEventListener('pointermove', e => {
    // the mouse shows the brush's size where it would paint
    hover = e.pointerType === 'mouse' && !e.target.closest('.pp-sheet') ? at(e) : null;
    if (!fingers.has(e.pointerId)) return;
    for (const ev of (e.getCoalescedEvents ? e.getCoalescedEvents() : [e])) add(e.pointerId, at(ev), false);
    soon();
  });
  area.addEventListener('pointerleave', () => { hover = null; });
  const lift = e => { if (!fingers.has(e.pointerId)) return; ups.push(e.pointerId); flush(); fingers.delete(e.pointerId); if (mine) mine.fingers.delete(e.pointerId); };
  area.addEventListener('pointerup', lift); area.addEventListener('pointercancel', lift);

  // ---------- Clear: held half a second, so a stray tap never wipes the picture
  let hold = 0;
  const wipe = () => { if (mine) paintWipe(mine); o.send({ clear: 1 }); say('Cleared'); };
  clearBtn.addEventListener('pointerdown', () => {
    const start = win.performance.now();
    const step = () => {
      const k = (win.performance.now() - start) / 550;
      holdBar.style.transform = `scaleX(${Math.min(1, k)})`;
      if (k >= 1) { hold = 0; holdBar.style.transform = 'scaleX(0)'; wipe(); return; }
      hold = win.requestAnimationFrame(step);
    };
    hold = win.requestAnimationFrame(step);
  });
  const letGo = () => { if (!hold) return; win.cancelAnimationFrame(hold); hold = 0; holdBar.style.transform = 'scaleX(0)'; say('Hold to clear'); };
  clearBtn.addEventListener('pointerup', letGo); clearBtn.addEventListener('pointerleave', letGo);
  clearBtn.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); wipe(); } });
  doneBtn.addEventListener('click', () => o.done && o.done());

  // ---------- drawn every frame while it shows: the painting where the zone is, the fixtures faint over it
  const g = cv.getContext('2d');
  let alive = true;
  const frame = () => {
    if (!alive || !el.isConnected) return;
    const P = shown(), now = win.performance.now();
    if (mine) paintStep(mine, now);
    g.setTransform(1, 0, 0, 1, 0, 0); g.fillStyle = '#000'; g.fillRect(0, 0, cv.width, cv.height);
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (P) g.drawImage(P.cv, box.x, box.y, box.w, box.h);
    g.strokeStyle = 'rgba(255,255,255,0.12)'; g.lineWidth = 1; g.strokeRect(box.x - 0.5, box.y - 0.5, box.w + 1, box.h + 1);
    const M = typeof o.map === 'function' ? o.map() : o.map || [];
    g.fillStyle = 'rgba(255,255,255,0.22)';
    const d = Math.max(1.2, Math.min(2.6, Math.sqrt(box.w * box.h / Math.max(1, M.length / 2)) * 0.22));
    for (let i = 0; i + 1 < M.length; i += 2) g.fillRect(box.x + M[i] * box.w - d / 2, box.y + M[i + 1] * box.h - d / 2, d, d);
    if (hover && !fingers.size) {
      const r = PAINT_SIZES[S.s - 1] * box.w / PAINT_W * (S.e ? 1.5 : 1);
      g.lineWidth = 1; g.strokeStyle = S.e ? 'rgba(255,255,255,0.7)' : 'rgba(255,255,255,0.45)';
      if (S.e) g.setLineDash([3, 3]);
      g.beginPath(); g.arc(box.x + hover[0] * box.w, box.y + hover[1] * box.h, Math.max(2, r), 0, Math.PI * 2); g.stroke(); g.setLineDash([]);
    }
    win.requestAnimationFrame(frame);
  };
  win.requestAnimationFrame(() => { fit(); frame(); });
  return {
    el,
    destroy() { alive = false; ro.disconnect(); doc.removeEventListener('keydown', onKey); if (fingers.size) { ups.push(...fingers.keys()); fingers.clear(); flush(); } el.remove(); },
  };
}

// ---------- in the main window: a painting per zone, what reaches it, and the layer that shows it
const paints = new Map();
const zonePaints = z => !!z && z.layers.some(L => L.on && L.src && (srcById(L.src) || {}).kind === 'paint');
// The zone's painting, made when first wanted; a zone reshaped keeps what is painted, stretched to its new shape
function paintOfZone(z) {
  const aspect = Math.max(1, z.w) / Math.max(1, z.h);
  let P = paints.get(z.id);
  if (!P || Math.abs(P.aspect - aspect) / aspect > 0.01) {
    const N = newPainting(aspect);
    if (P) N.x.drawImage(P.cv, 0, 0, N.w, N.h);
    paints.set(z.id, P = N);
  }
  return P;
}
// From a pad (this computer's Interact window, or a device's, `from` telling them apart): strokes, or a clear
function paintInput(zoneId, m, from = '') {
  const z = zoneById(zoneId);
  if (!z || !m || typeof m !== 'object') return;
  const P = paintOfZone(z), b = paintBrush(m.b);
  if (Array.isArray(m.f)) for (const e of m.f.slice(0, 10)) {
    if (!Array.isArray(e) || !Array.isArray(e[2])) continue;
    paintPoints(P, from + ':' + e[0], !!e[1], e[2].slice(0, 4000), b);
  }
  if (Array.isArray(m.up)) for (const id of m.up.slice(0, 10)) P.fingers.delete(from + ':' + id);
  if (m.clear) paintWipe(P);
}
// The layer's settings (its params, saved with it and its scenes, unlike the painting): a background under the
// strokes, black and see-through at first, so the layers below show where nothing is painted
function paintParams(L, src) {
  const b = ((L && L.params && L.params[src.id]) || {}).background;
  return { background: Array.isArray(b) && b.length >= 3 && b.slice(0, 4).every(v => isFinite(v)) ? b.slice(0, 4) : [0, 0, 0, 0] };
}
// The layer: its background, then the zone's painting over w × h; a thumbnail, a few strokes
let paintThumb = null;
function drawPaint(src, L, w, h, z, t) {
  const top = mediaCanvas.height - h;
  mctx.save();
  mctx.clearRect(0, top, w, h);
  if (t != null || !z) {
    if (!paintThumb) {
      // abstract, in nouPix's own colours: a red spiral painted from the middle out, a white dot of light where it ends
      paintThumb = newPainting(1);
      const spiral = [];
      for (let i = 0; i <= 90; i++) { const t = i / 90, a = t * Math.PI * 3.4, r = 0.06 + 0.3 * t; spiral.push(0.5 + r * Math.cos(a), 0.5 + r * Math.sin(a)); }
      paintPoints(paintThumb, 'spiral', true, spiral, paintBrush({ c: '#ff3b3b', k: 'neon', s: 2 }));
      paintPoints(paintThumb, 'dot', true, spiral.slice(-2), paintBrush({ c: '#ffffff', k: 'glow', s: 3 }));
    }
    mctx.drawImage(paintThumb.cv, 0, top, w, h);
  } else {
    const P = paintOfZone(z), now = performance.now(), bg = paintParams(L, src).background, a = paintC(isFinite(bg[3]) ? +bg[3] : 1, 0, 1);
    if (now - P.at > 2) paintStep(P, now);   // (two layers of it in one zone step it once)
    if (a > 0) { mctx.fillStyle = `rgba(${bg.slice(0, 3).map(v => Math.round(paintC(+v, 0, 1) * 255)).join(',')},${a})`; mctx.fillRect(0, top, w, h); }
    mctx.drawImage(P.cv, 0, top, w, h);
  }
  mctx.restore();
  return true;
}
