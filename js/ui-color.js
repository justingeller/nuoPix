// nouPix · js/ui-color.js
// The colour picker for the colour controls of shaders: a swatch in the panel opens a picker with a colour wheel and
// intensity, RGB and HSV sliders, a hex box, lighting presets, the project's colour palettes and recent colours; the
// window that keeps the palettes (openPalettes).

/* ---------- colour math (0–1, hue in degrees) ---------- */
function hsvToRgb(h, s, v) {
  const f = n => { const k = (n + h / 60) % 6; return v - v * s * Math.max(0, Math.min(k, 4 - k, 1)); };
  return [f(5), f(3), f(1)];
}
function rgbToHsv(r, g, b) {
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
  let h = 0;
  if (d) h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [(h * 60 + 360) % 360, mx ? d / mx : 0, mx];
}
const toHex = c => '#' + c.slice(0, 3).map(x => Math.round(clamp(x, 0, 1) * 255).toString(16).padStart(2, '0')).join('').toUpperCase();
function fromHex(s) {
  let m = /^#?([0-9a-f]{6})$/i.exec(s.trim());
  if (!m) { const t = /^#?([0-9a-f])([0-9a-f])([0-9a-f])$/i.exec(s.trim()); if (t) m = [0, t[1] + t[1] + t[2] + t[2] + t[3] + t[3]]; }
  return m ? [0, 2, 4].map(i => parseInt(m[1].substr(i, 2), 16) / 255) : null;
}

/* ---------- presets and recent colours ---------- */
// Colours as lighting people name them (gel and console names)
const LIGHT_COLORS = [['Red', '#FF0000'], ['Orange', '#FF6000'], ['Amber', '#FFB000'], ['Yellow', '#FFFF00'], ['Lime', '#A0FF00'], ['Green', '#00FF00'], ['Mint', '#00FF90'],
  ['Cyan', '#00FFFF'], ['Sky blue', '#0090FF'], ['Blue', '#0000FF'], ['Congo blue', '#4000FF'], ['Lavender', '#A060FF'], ['Magenta', '#FF00FF'], ['Pink', '#FF3C82'], ['White', '#FFFFFF'], ['Off', '#000000']];
const RECENT_MAX = 8;
const recentColors = () => { const r = store.get('noupix.colors', []); return Array.isArray(r) ? r.filter(x => fromHex(String(x))).slice(0, RECENT_MAX) : []; };
function rememberColor(hex) { store.set('noupix.colors', [hex, ...recentColors().filter(x => x !== hex)].slice(0, RECENT_MAX)); }

/* ---------- the swatch in the panel ---------- */
// A colour as a fill: over a checkerboard while it lets the layers below show through
const CHECKER = 'repeating-conic-gradient(var(--line3) 0 25%, var(--bg2) 0 50%) 0 0 / 8px 8px';
function alphaFill(c) {
  const a = c[3] ?? 1, rgb = c.slice(0, 3).map(x => Math.round(clamp(x, 0, 1) * 255)).join(',');
  return a >= 1 ? `rgb(${rgb})` : `linear-gradient(rgba(${rgb},${a}), rgba(${rgb},${a})), ${CHECKER}`;
}
// get() gives the colour [r, g, b, a], set(c) changes it live, done() makes it one undo step; key names the control,
// so the picker can find its swatch again when the panel is drawn anew. link, for a control that can follow a palette
// colour: { get() its palette colour's id or null, set(id or null) }; linked, the swatch shows that colour's name.
function colorRow(label, get, set, done, key, link) {
  const fill = h('i'), hex = h('span', { class: 'mono' }), name = h('span', { class: 'cpname' });
  const b = h('button', { class: 'cswatch', type: 'button', 'data-cp': key, 'aria-label': label + ': choose a colour', 'aria-haspopup': 'dialog' }, fill, name, hex);
  const show = c => {
    const a = c[3] ?? 1, hit = link && link.get() && palColor(link.get());
    fill.style.background = alphaFill(c);
    hex.textContent = hit ? (a < 1 ? `${Math.round(a * 100)}%` : '') : toHex(c) + (a < 1 ? ` ${Math.round(a * 100)}%` : '');
    name.innerHTML = hit ? lineIcon('link') : '';
    if (hit) name.append(hit.c.name);
    b.classList.toggle('linked', !!hit);
    b.title = hit ? `${hit.c.name}, from the palette ${hit.P.name}` : '';
  };
  show(get());
  b._show = show;
  b.addEventListener('click', () => (colorPop && colorPop.key === key ? closeColorPicker() : openColorPicker(b, { label, get, set, done, key, link })));
  return row(label, b);
}

// A background's colour and under it its alpha as a slider of its own, for content drawn over other layers (Fixture
// Colors, the Fixture Chase, Paint): at 0% the layers below show through wherever it lights nothing, so layers stack
function backgroundRows(get, set, done, key, tip, link) {
  const o = { a: clamp(numOr(get()[3], 1), 0, 1) };
  const swatch = () => document.querySelector(`.cswatch[data-cp="${CSS.escape(key)}"]`);
  const color = tipRow(colorRow('Background', get, c => { set(c); o.a = clamp(numOr(c[3], 1), 0, 1); }, () => { done(); renderRight(); }, key, link), tip);
  const alpha = tipRow(sliderRow('Background alpha', o, 'a', { fmt: pct, onInput: v => { const c = get().slice(0, 3).concat(v); set(c); const sw = swatch(); if (sw && sw._show) sw._show(c); }, onCommit: done }),
    'How much the background hides the layers below where nothing is lit: 0% none (they show through), 100% all.');
  return [color, alpha];
}

// A layer's colour control as one that can follow a palette colour (colorRow's link)
const palLinker = (L, src, key) => ({ get: () => palLink(L, src, key), set: id => setPalLink(L, src, key, id) });

/* ---------- the picker ---------- */
let colorPop = null;
function closeColorPicker() {
  if (!colorPop) return;
  colorPop.close();
  colorPop = null;
}
const COLOR_MODES = [['wheel', 'Wheel'], ['rgb', 'RGB'], ['hsv', 'HSV']];
const WHEEL = 168;
let wheelImage = null;   // the colour wheel at full intensity, drawn once
function drawWheelImage(px) {
  const img = new ImageData(px, px), R = px / 2;
  for (let y = 0; y < px; y++) for (let x = 0; x < px; x++) {
    const dx = x + 0.5 - R, dy = y + 0.5 - R, d = Math.hypot(dx, dy) / R, i = 4 * (y * px + x);
    if (d > 1.01) continue;
    const [r, g, b] = hsvToRgb((Math.atan2(dx, -dy) * 180 / Math.PI + 360) % 360, Math.min(1, d), 1);
    img.data.set([r * 255, g * 255, b * 255, d > 1 ? (1.01 - d) * 25500 : 255], i);
  }
  return img;
}

function openColorPicker(anchor, o) {
  closeColorPicker();
  const before = o.get().slice(), beforeLink = o.link ? o.link.get() : null;
  let alpha = before[3] ?? 1;
  let keep = false;   // a change that keeps the palette link: a palette colour picked, the alpha moved
  // a colour fully see-through (none yet, as Fixture Colors' fixtures start): picking one makes it solid, unless its
  // Alpha is moved first
  let solid = alpha <= 0;
  let rgb = before.slice(0, 3), hsv = rgbToHsv(...rgb);
  if (!COLOR_MODES.some(([m]) => m === ui.colorMode)) ui.colorMode = 'wheel';

  // A change from anywhere: keep both RGB and HSV (hue stays put on greys and black), show it, send it to the layer
  const apply = () => {
    if (o.link && !keep && o.link.get()) o.link.set(null);   // a colour of its own: no longer the palette's
    o.set([...rgb, alpha]);
    const sw = anchor.isConnected ? anchor : document.querySelector(`.cswatch[data-cp="${CSS.escape(o.key)}"]`);
    if (sw && sw._show) sw._show([...rgb, alpha]);
    refresh();
  };
  const lift = () => { if (solid) { solid = false; alpha = 1; } };
  const fromRGB = c => { lift(); rgb = c.map(x => clamp(x, 0, 1)); const n = rgbToHsv(...rgb); hsv = [n[1] ? n[0] : hsv[0], n[2] ? n[1] : hsv[1], n[2]]; apply(); };
  const fromHSV = c => { lift(); hsv = [((c[0] % 360) + 360) % 360, clamp(c[1], 0, 1), clamp(c[2], 0, 1)]; rgb = hsvToRgb(...hsv); apply(); };
  const done = () => { o.done(); rememberColor(toHex(rgb)); showRecent(); showPalettes(); };

  // a slider with its range painted in, and a number box; scale turns 0–1 into what is shown (0–255, %, °, K)
  const gslider = (label, min, max, step, get, put, track, unit = '') => {
    const r = h('input', { type: 'range', class: 'grad', min, max, step, 'aria-label': label });
    const n = h('input', { type: 'number', min, max, step, 'aria-label': label });
    r.addEventListener('input', () => put(parseFloat(r.value)));
    r.addEventListener('change', done);
    n.addEventListener('change', () => { const v = parseFloat(n.value); if (isFinite(v)) { put(clamp(v, min, max)); done(); } });
    const el = h('div', { class: 'cpslider' }, h('span', { class: 'cpl' }, label), r, h('label', { class: 'cpn' }, n, unit ? h('span', null, unit) : null));
    // Shift + scroll: a notch is about a hundredth of the range; hue goes round
    const notch = Math.max(step, niceStep((max - min) / 100));
    let moved = false;
    shiftWheel(el, k => { const v = notchFrom(get(), k, notch); put(unit === '°' ? ((v % 360) + 360) % 360 : clamp(v, min, max)); moved = true; }, () => { if (moved) { moved = false; done(); } });
    el._sync = () => { const v = get(); if (document.activeElement !== r) r.value = v; if (document.activeElement !== n) n.value = step >= 1 ? Math.round(v) : Math.round(v * 10) / 10; r.style.background = track(); };
    return el;
  };
  const css = c => `rgb(${c.map(x => Math.round(x * 255)).join(',')})`;
  const grad = (n, f) => 'linear-gradient(to right,' + Array.from({ length: n }, (_, i) => css(f(i / (n - 1)))).join(',') + ')';

  // ---- the parts
  const was = h('button', { class: 'cpwas', type: 'button', title: 'Before: click to go back to it', 'aria-label': 'Back to the colour before', onclick: () => {
    alpha = before[3] ?? 1; solid = false; fromRGB(before.slice(0, 3));
    if (o.link) o.link.set(beforeLink);
    done();
  } });
  const now = h('div', { class: 'cpnow' });
  const hexIn = h('input', { type: 'text', class: 'mono', 'aria-label': 'Hex colour', spellcheck: false, maxlength: 7 });
  hexIn.addEventListener('change', () => { const c = fromHex(hexIn.value); if (c) { fromRGB(c); done(); } else hexIn.value = toHex(rgb); });

  const dpr = Math.min(2, window.devicePixelRatio || 1), px = Math.round(WHEEL * dpr);
  const wheel = h('canvas', { class: 'cpwheel', width: px, height: px, 'aria-label': 'Colour wheel: hue around, saturation from the middle out' });
  wheel.style.width = wheel.style.height = WHEEL + 'px';
  const pickWheel = e => {
    const r = wheel.getBoundingClientRect(), dx = e.clientX - r.left - r.width / 2, dy = e.clientY - r.top - r.height / 2;
    fromHSV([(Math.atan2(dx, -dy) * 180 / Math.PI + 360) % 360, Math.min(1, Math.hypot(dx, dy) / (r.width / 2)), hsv[2] || 1]);
  };
  wheel.addEventListener('pointerdown', e => { wheel.setPointerCapture(e.pointerId); pickWheel(e); wheel.onpointermove = pickWheel; });
  wheel.addEventListener('pointerup', () => { wheel.onpointermove = null; done(); });
  const drawWheel = () => {
    const x = wheel.getContext('2d'), R = px / 2;
    if (!wheelImage || wheelImage.width !== px) wheelImage = drawWheelImage(px);
    x.putImageData(wheelImage, 0, 0);
    if (hsv[2] < 1) { x.fillStyle = `rgba(0,0,0,${1 - hsv[2]})`; x.beginPath(); x.arc(R, R, R + 1, 0, 2 * Math.PI); x.fill(); }
    const a = hsv[0] * Math.PI / 180, cx = R + Math.sin(a) * hsv[1] * R * 0.985, cy = R - Math.cos(a) * hsv[1] * R * 0.985;
    x.lineWidth = 2 * dpr; x.strokeStyle = hsv[2] > 0.55 ? '#111' : '#fff';
    x.beginPath(); x.arc(cx, cy, 6 * dpr, 0, 2 * Math.PI); x.fillStyle = css(rgb); x.fill(); x.stroke();
  };

  // Alpha: how much of the layers below shows through where this colour is (0% all of them, 100% none), its track the
  // colour over a checkerboard
  const alphaRow = gslider('Alpha', 0, 100, 1, () => alpha * 100, v => { solid = false; alpha = v / 100; keep = true; apply(); keep = false; },
    () => `linear-gradient(to right, rgba(${rgb.map(x => Math.round(x * 255)).join(',')},0), ${css(rgb)}), ${CHECKER}`, '%');
  const intensity = () => gslider('Intensity', 0, 100, 1, () => hsv[2] * 100, v => fromHSV([hsv[0], hsv[1], v / 100]), () => grad(2, t => hsvToRgb(hsv[0], hsv[1], t)), '%');
  const parts = {
    wheel: [h('div', { class: 'cpwheelbox' }, wheel), intensity()],
    rgb: ['Red', 'Green', 'Blue'].map((l, k) => gslider(l, 0, 255, 1, () => rgb[k] * 255, v => { const c = rgb.slice(); c[k] = v / 255; fromRGB(c); },
      () => grad(2, t => { const c = rgb.slice(); c[k] = t; return c; }))),
    hsv: [gslider('Hue', 0, 360, 1, () => hsv[0], v => fromHSV([v, hsv[1], hsv[2]]), () => grad(7, t => hsvToRgb(t * 360, 1, 1)), '°'),
      gslider('Saturation', 0, 100, 1, () => hsv[1] * 100, v => fromHSV([hsv[0], v / 100, hsv[2]]), () => grad(2, t => hsvToRgb(hsv[0], t, hsv[2] || 1)), '%'),
      intensity()],
  };
  const body = h('div', { class: 'cpbody' });
  const tabs = seg(COLOR_MODES, ui.colorMode, v => { ui.colorMode = v; savePrefs(); showMode(); });
  const showMode = () => { body.replaceChildren(...parts[ui.colorMode]); refresh(); };

  const chip = (name, hex) => h('button', { class: 'cpchip', type: 'button', title: name, 'aria-label': name, style: { background: hex }, onclick: () => { fromRGB(fromHex(hex)); done(); } });
  // The project's colour palettes: a colour picked here links this control to it (where it can follow one), so it
  // changes whenever that palette colour does; right-click one for more. Save adds the colour above to a palette.
  const palBox = h('div', { class: 'cppals' });
  // The palette colour this control follows, or followed until a colour was picked by hand here: a line says so, and
  // offers to make that palette colour this one (Update), for everything using it
  let lastPal = beforeLink;
  const palNote = h('div', { class: 'cpnote' });
  const sq = (hex, cls = '') => h('i', { class: 'cpsq ' + cls, style: { background: hex } });
  const showPalNote = () => {
    const hit = lastPal && palColor(lastPal), on = o.link && o.link.get();
    palNote.className = 'cpnote';
    if (!hit) { palNote.replaceChildren(); return; }
    const hex = toHex(rgb);
    if (on === lastPal && hit.c.hex === hex) {
      // following it: a quiet line, its swatch, its name and palette
      palNote.classList.add('linked');
      palNote.replaceChildren(h('span', { class: 'cplk', html: lineIcon('link') }), sq(hit.c.hex), h('span', { class: 'cpnm' }, h('b', null, hit.c.name), h('span', null, hit.P.name)));
      return;
    }
    // changed by hand: what it was in its palette, what it is now, and Overwrite
    palNote.classList.add('changed');
    palNote.replaceChildren(
      h('div', { class: 'cpow' }, sq(hit.c.hex), h('span', { class: 'cparr' }, '→'), sq(hex),
        h('span', { class: 'cpnm' }, h('b', null, hit.c.name), h('span', null, hit.P.name))),
      gbtn({ icon: 'save', cls: 'cpsave1', label: `Overwrite ${hit.c.name}`, title: `Overwrite ${hit.c.name}: it becomes this colour, in everything using it`, onclick: () => overwrite(hit) }));
  };
  // Asks first, showing the palette colour before and after and what uses it
  const overwrite = hit => {
    const id = hit.c.id, hex = toHex(rgb), u = paletteUses(id);
    const where = [u.scenes ? `${u.scenes} scene${u.scenes === 1 ? '' : 's'}` : '', u.live ? `${u.live} layer${u.live === 1 ? '' : 's'} playing now` : ''].filter(Boolean).join(' and ');
    const close = () => { bg.remove(); D.removeEventListener('keydown', key, true); };
    // (its name can change in the same go)
    const nameIn = h('input', { type: 'text', class: 'owname', value: hit.c.name, 'aria-label': 'Name of the colour', maxlength: 60 });
    const ok = () => {
      close();
      const nm = nameIn.value.trim();
      if (nm && nm !== hit.c.name) hit.c.name = nm.slice(0, 60);
      setPaletteColor(id, hex);
      if (o.link) o.link.set(id);
      done(); renderRight(); showPalNote();
    };
    const key = e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); } else if (e.key === 'Enter') { e.preventDefault(); ok(); } };
    const card = (hx, label) => h('div', { class: 'owc' }, h('i', { style: { background: hx } }), h('span', { class: 'mono' }, hx), h('small', null, label));
    const bg = h('div', { class: 'modal-bg', onclick: e => { if (e.target === bg) close(); } },
      h('div', { class: 'modal owmodal', role: 'alertdialog', 'aria-label': `Overwrite ${hit.c.name}?` },
        h('header', null, `Overwrite ${hit.c.name}?`),
        h('div', { class: 'mb' },
          h('div', { class: 'owrow' }, card(hit.c.hex, 'Now'), h('span', { class: 'owarr' }, '→'), card(hex, 'Becomes')),
          row('Name', nameIn),
          h('p', null, h('b', null, hit.c.name), ` in ${hit.P.name}. `, where ? `Everything using it changes with it: ${where}.` : 'Nothing else uses it now.'),
          h('p', { class: 'muted' }, 'This colour follows it again. Undo takes it back.')),
        h('footer', null, h('button', { class: 'btn', type: 'button', onclick: close }, 'Cancel'), h('button', { class: 'btn primary', type: 'button', onclick: ok }, 'Overwrite'))));
    D.body.append(bg);
    D.addEventListener('keydown', key, true);
    nameIn.focus(); nameIn.select();
  };
  const pickPal = c => {
    lift(); keep = true; fromRGB(fromHex(c.hex)); keep = false;
    lastPal = c.id;
    if (o.link) o.link.set(c.id);
    done(); showPalNote();
    const sw = anchor.isConnected ? anchor : null;
    if (sw && sw._show) sw._show(o.get());
  };
  const palMenu = (e, c) => {
    e.preventDefault();
    menu({ x: e.clientX, y: e.clientY }, [
      { head: c.name },
      ['Make it the colour above', () => { setPaletteColor(c.id, toHex(rgb)); showPalettes(); showPalNote(); renderRight(); }, { title: 'Everything using it changes too' }],
      ['Edit palettes…', () => openPalettes(c.id)],
      '-',
      ['Remove from the palette', () => { removePaletteColor(c.id); showPalettes(); renderRight(); }, { danger: true }]]);
  };
  // A small form under the palettes: a new palette, its name and its first colour's (+ New palette), or the colour above
  // added to a palette (its +). What is typed stays while the colour is changed meanwhile; a colour left unnamed takes
  // the name shown in grey, its lighting name, which follows the colour.
  let saving = null;   // { pal: a palette's id, or '' for a new one; pn, nm: what is typed }
  const suggest = () => colorName(rgb);
  function saveForm(pals) {
    const s = saving, isNew = !s.pal, P0 = pals.find(x => x.id === s.pal);
    const pn = isNew ? h('input', { type: 'text', class: 'cppalname', value: s.pn || '', placeholder: 'Name of the new palette', 'aria-label': 'Name of the new palette', maxlength: 60, oninput: e => { s.pn = e.target.value; } }) : null;
    const nm = h('input', { type: 'text', class: 'cpcname', value: s.nm || '', placeholder: suggest(), 'aria-label': 'Name of the colour', maxlength: 60, oninput: e => { s.nm = e.target.value; } });
    const ok = () => {
      const P = P0 || addPalette((s.pn || '').trim() || 'My colours');
      const c = addPaletteColor(P, (s.nm || '').trim() || suggest(), toHex(rgb));
      saving = null; lastPal = c.id;
      if (o.link) { o.link.set(c.id); o.done(); const sw = anchor.isConnected ? anchor : null; if (sw && sw._show) sw._show(o.get()); }
      showPalettes(); showPalNote();
    };
    const keys = e => { if (e.key === 'Enter') { e.preventDefault(); ok(); } if (e.key === 'Escape') { e.stopPropagation(); saving = null; showPalettes(); } };
    nm.addEventListener('keydown', keys); if (pn) pn.addEventListener('keydown', keys);
    if (s.fresh) { s.fresh = false; setTimeout(() => (pn || nm).focus(), 0); }
    return h('div', { class: 'cpsave' },
      P0 ? h('div', { class: 'cpstitle' }, 'Add the colour above to ', h('b', null, P0.name)) : null,
      pn ? h('div', { class: 'cpsrow' }, h('span', { class: 'cpsl' }, 'Palette'), pn) : null,
      h('div', { class: 'cpsrow' }, h('span', { class: 'cpsl' }, isNew ? 'First colour' : 'Colour'), nm),
      h('div', { class: 'cpsbtns' }, h('button', { class: 'btn sm', type: 'button', onclick: () => { saving = null; showPalettes(); } }, 'Cancel'),
        h('button', { class: 'btn sm primary', type: 'button', onclick: ok }, isNew ? 'Create' : 'Add')));
  }
  function showPalettes() {
    const pals = project.palettes || [], on = o.link ? o.link.get() : null;
    // (drawn again while a field of the form is typed in, as when a palette is added in the window: it keeps the caret)
    const was = palBox.contains(D.activeElement) && D.activeElement.matches('.cpsave input') ? [D.activeElement.className, D.activeElement.selectionStart] : null;
    const open = id => { saving = { pal: id, pn: '', nm: '', fresh: true }; showPalettes(); };
    palBox.replaceChildren(...[
      h('div', { class: 'cplbl cpalhd' }, h('span', null, 'Colour palettes'),
        h('button', { class: 'pinfo', type: 'button', 'aria-label': 'What a colour palette is', 'data-tip': 'Colour palettes|' + PALETTE_INFO, onclick: () => noteBox('Colour palettes', ...PALETTE_HELP) }, 'i'),
        h('span', { class: 'fill' }),
        h('button', { class: 'cplink', type: 'button', onclick: () => openPalettes() }, 'Edit…')),
      ...(pals.some(P => P.colors.length) ? pals.filter(P => P.colors.length).map(P => h('div', { class: 'cppal' },
        h('span', { class: 'cppn' }, P.name),
        h('div', { class: 'cpchips' }, ...P.colors.map(c => h('button', { class: 'cpchip' + (c.id === on ? ' on' : ''), type: 'button', title: `${c.name} · ${P.name}`, 'aria-label': `${c.name}, palette ${P.name}`,
          style: { background: c.hex }, onclick: () => pickPal(c), oncontextmenu: e => palMenu(e, c) })),
          h('button', { class: 'cpchip cpadd', type: 'button', title: `Add the colour above to ${P.name}`, 'aria-label': `Add the colour above to ${P.name}`, onclick: () => open(P.id) }, '+')),
        saving && saving.pal === P.id ? saveForm(pals) : null))
        : []),
      saving && !saving.pal ? saveForm(pals) : h('div', { class: 'cpnews' },
        h('button', { class: 'cplink cpnew', type: 'button', title: 'A new palette, starting with the colour above', onclick: () => open('') }, '+ New palette'),
        h('button', { class: 'cplink cpnew', type: 'button', title: 'A ready-made palette: moods, or colour theory round a hue', onclick: () => openPalettes(null, true) }, '+ Preset palette'))].filter(Boolean));
    const f = was && palBox.querySelector('.cpsave input.' + was[0].split(' ')[0]);
    if (f) { f.focus(); f.setSelectionRange(was[1], was[1]); }
  }
  const recentBox = h('div', { class: 'cpchips grid' });
  const showRecent = () => { const r = recentColors(); recentBox.replaceChildren(...(r.length ? r.map(x => chip(x, x)) : [h('span', { class: 'muted', style: { gridColumn: '1 / -1' } }, 'Colours you pick show here.')])); };

  function refresh() {
    was.style.background = alphaFill(before);
    now.style.background = alphaFill(rgb.concat(alpha));
    alphaRow._sync();
    if (document.activeElement !== hexIn) hexIn.value = toHex(rgb);
    if (ui.colorMode === 'wheel') drawWheel();
    for (const el of body.children) if (el._sync) el._sync();
    showPalNote();
  }

  const pop = h('div', { class: 'cpop', role: 'dialog', 'aria-label': 'Colour: ' + o.label },
    h('div', { class: 'cphead' }, h('span', { class: 'cpt' }, o.label), h('button', { class: 'x', type: 'button', 'aria-label': 'Close', onclick: closeColorPicker }, '×')),
    h('div', { class: 'cptop' }, h('div', { class: 'cpcmp' }, was, now), hexIn),
    tabs, body, alphaRow,
    h('div', { class: 'cplbl' }, 'Presets'), h('div', { class: 'cpchips grid' }, LIGHT_COLORS.map(([n, x]) => chip(n, x))),
    palNote, palBox,
    h('div', { class: 'cplbl' }, 'Recent'), recentBox);
  const D = anchor.ownerDocument || document, W = D.defaultView || window;   // (the Cue list's or Timeline's own window too)
  D.body.append(pop);
  showMode(); showRecent(); showPalettes();

  // beside the swatch: below it, or above when there is no room, always inside the window
  const r = anchor.getBoundingClientRect(), w = pop.offsetWidth, ht = pop.offsetHeight;
  pop.style.left = clamp(r.right - w, 8, innerWidth - w - 8) + 'px';
  pop.style.top = clamp(r.bottom + 6 + ht < innerHeight - 8 ? r.bottom + 6 : r.top - ht - 6, 8, Math.max(8, innerHeight - ht - 8)) + 'px';

  // (a window opened over it, as its (i) does, has the keys and clicks to itself: the picker stays under it)
  const over = () => [...D.querySelectorAll('.modal-bg')].some(m => pop.compareDocumentPosition(m) & Node.DOCUMENT_POSITION_FOLLOWING);
  const off = e => { if (!pop.contains(e.target) && !e.target.closest('.cswatch, .menu') && !over()) closeColorPicker(); };   // (a palette colour's menu is the picker's)
  const esc = e => { if (e.key === 'Escape' && !over()) { e.stopPropagation(); closeColorPicker(); } };
  // Listening at once (not after a timeout) is safe: the click that opened it is past its pointerdown. A timeout could
  // let a quick click elsewhere on a busy page go by before it is listened for, and the picker would stay open.
  D.addEventListener('pointerdown', off, true); W.addEventListener('keydown', esc, true);
  anchor.classList.add('open');
  // moved from elsewhere (a MIDI fader on a macro, a device): the picker follows, without a step of undo of its own
  const sync = () => {
    const c = o.get().slice(0, 3);
    if (c.every((x, k) => Math.abs(x - rgb[k]) < 1e-4)) return;
    rgb = c.map(x => clamp(x, 0, 1));
    const n = rgbToHsv(...rgb);
    hsv = [n[1] ? n[0] : hsv[0], n[2] ? n[1] : hsv[1], n[2]];
    const sw = anchor.isConnected ? anchor : document.querySelector(`.cswatch[data-cp="${CSS.escape(o.key)}"]`);
    if (sw && sw._show) sw._show(o.get());
    refresh();
  };
  colorPop = { key: o.key, pop, sync, close: () => {
    pop.remove(); anchor.classList.remove('open');
    D.removeEventListener('pointerdown', off, true); W.removeEventListener('keydown', esc, true);
  } };
}

/* ---------- colour palettes ---------- */
const PALETTE_INFO = 'Colours of this show, by name. Pick one and this colour follows it: change it in its palette and every content using it changes too. Macros still shift it as they play.';
const PALETTE_HELP = ['A colour picked from a palette stays linked to it. Change that palette colour (right-click it, or Edit…) and every effect, background and fixture colour using it changes with it, in the scenes too.',
  'The Color 1 and 2 macros, MIDI and the patch bay still shift the colour on top while they play; the palette colour stays underneath, as you chose it.',
  'Pick any other colour and that control is your own again.'];
// The name a lighting person would give a colour: white or grey for the pale ones, else the nearest of the presets
function colorName(rgb) {
  const [hh, s, v] = rgbToHsv(...rgb);
  if (v < 0.05) return 'Off';
  if (s < 0.18) return v > 0.8 ? 'White' : 'Grey';
  let best = 'Red', d = 999;
  for (const [n, x] of LIGHT_COLORS.slice(0, 14)) { const q = rgbToHsv(...fromHex(x)), e = Math.min(Math.abs(q[0] - hh), 360 - Math.abs(q[0] - hh)); if (e < d) { d = e; best = n; } }
  return best;
}
// Ready-made palettes, copied into the project when added. Moods: picked for LEDs, saturated, nothing muddy (a dim
// colour is the same colour at a lower level on a pixel).
const PALETTE_MOODS = [
  ['Candlelight', [['Flame', '#FF6A00'], ['Ember', '#FF3000'], ['Glow', '#FFA040'], ['Wax', '#FFD8A0']]],
  ['Sunset', [['Sun', '#FF4000'], ['Coral', '#FF4060'], ['Amber', '#FFB000'], ['Dusk', '#7020FF']]],
  ['Ocean', [['Lagoon', '#00FFC8'], ['Wave', '#00A0FF'], ['Deep', '#0030FF'], ['Foam', '#C8FFFF']]],
  ['Ice', [['Frost', '#C8F4FF'], ['Glacier', '#60E0FF'], ['Arctic', '#0080FF'], ['Snow', '#FFFFFF']]],
  ['Forest', [['Leaf', '#40FF20'], ['Fern', '#00FF80'], ['Lime', '#A0FF00'], ['Sunbeam', '#FFD000']]],
  ['Neon club', [['Hot pink', '#FF0090'], ['Electric', '#2000FF'], ['UV', '#7000FF'], ['Acid', '#A0FF00']]],
  ['Festive', [['Red', '#FF0000'], ['Holly', '#00FF40'], ['Gold', '#FFB000'], ['Snow', '#FFFFFF']]],
  ['Desert', [['Sand', '#FFC070'], ['Terracotta', '#FF5020'], ['Saffron', '#FF9000'], ['Sky', '#40B0FF']]],
  ['Whites', [['Candle', '#FF8A1A'], ['Tungsten', '#FFA757'], ['Warm', '#FFB46B'], ['Neutral', '#FFD1A3'], ['Daylight', '#FFF1E0'], ['Cool', '#E0EAFF']]]
];
// Colour theory: colours round the wheel from a hue you choose, at full saturation
const PALETTE_RULES = [
  ['complementary', 'Complementary', [0, 180], 'Two opposites: the strongest contrast.'],
  ['split', 'Split', [0, 150, 210], 'A colour and the two beside its opposite: contrast that is easier on the eye.'],
  ['analogous', 'Analogous', [-30, 0, 30], 'Neighbours on the wheel: calm, one mood.'],
  ['triadic', 'Triadic', [0, 120, 240], 'Three evenly round the wheel: bright and balanced.'],
  ['square', 'Square', [0, 90, 180, 270], 'Four evenly round the wheel: the most colourful.']
];
function ruleColors(rule, hue) {
  const r = PALETTE_RULES.find(x => x[0] === rule) || PALETTE_RULES[0], seen = {};
  return r[2].map(a => {
    const rgb = hsvToRgb(((hue + a) % 360 + 360) % 360, 1, 1), n = colorName(rgb);
    seen[n] = (seen[n] || 0) + 1;
    return [seen[n] > 1 ? `${n} ${seen[n]}` : n, toHex(rgb)];
  });
}
// The palettes' window: each palette with its colours (the colour, its name, where it is used), and palettes added
// from the moods, from colour theory, or empty. focus: a palette colour to show first; adding: opened at Add a palette.
function openPalettes(focus, adding) {
  closeColorPicker();
  const D = uiDocNow();
  const st = { add: 'moods', rule: 'triadic', hue: 0 };
  const body = h('div', { class: 'mb' });
  const close = () => { closeColorPicker(); bg.remove(); D.removeEventListener('keydown', key, true); renderRight(); };
  const key = e => { if (e.key === 'Escape' && !colorPop) { e.preventDefault(); close(); } };
  const uses = id => { const u = paletteUses(id); return u.scenes || u.live ? [u.scenes ? `${u.scenes} scene${u.scenes === 1 ? '' : 's'}` : '', u.live ? `${u.live} playing` : ''].filter(Boolean).join(' · ') : 'Not used'; };
  const chips = list => h('div', { class: 'cpchips' }, list.map(([n, x]) => h('i', { class: 'cpchip', title: n, style: { background: x } })));
  function draw() {
    const pals = project.palettes || [];
    const list = pals.map((P, i) => h('section', { class: 'palette' },
      h('div', { class: 'palhd' },
        h('input', { type: 'text', class: 'palname', value: P.name, 'aria-label': 'Palette name', maxlength: 60, onchange: e => renamePalette(P, e.target.value) }),
        h('button', { class: 'btn sm', type: 'button', disabled: i === 0, 'aria-label': 'Move up', onclick: () => { movePalette(P, -1); draw(); } }, '↑'),
        h('button', { class: 'btn sm', type: 'button', disabled: i === pals.length - 1, 'aria-label': 'Move down', onclick: () => { movePalette(P, 1); draw(); } }, '↓'),
        h('button', { class: 'btn sm', type: 'button', onclick: () => confirmBox('Remove this palette?', `${P.name} and its ${P.colors.length} colours go. What uses them keeps its colour, no longer linked.`, 'Remove', () => { removePalette(P); draw(); }) }, 'Remove')),
      ...P.colors.map(c => {
        const sw = colorRow(c.name, () => fromHex(c.hex).concat(1), v => setPaletteColor(c.id, toHex(v), true), () => { setPaletteColor(c.id, c.hex); draw(); }, 'pal:' + c.id);
        const r = h('div', { class: 'palc' + (c.id === focus ? ' focus' : '') },
          sw.querySelector('.cswatch'),
          h('input', { type: 'text', value: c.name, 'aria-label': 'Colour name', maxlength: 60, onchange: e => { renamePaletteColor(c, e.target.value); draw(); } }),
          h('span', { class: 'muted uses' }, uses(c.id)),
          h('button', { class: 'x', type: 'button', 'aria-label': 'Remove ' + c.name, onclick: () => { const u = paletteUses(c.id); const go = () => { removePaletteColor(c.id); draw(); }; if (u.scenes || u.live) confirmBox(`Remove ${c.name}?`, 'What uses it keeps its colour, no longer linked.', 'Remove', go); else go(); } }, '×'));
        return r;
      }),
      h('div', { class: 'actions' }, h('button', { class: 'btn sm', type: 'button', onclick: () => { addPaletteColor(P, P.colors.length ? 'Colour ' + (P.colors.length + 1) : 'White', P.colors.length ? P.colors[P.colors.length - 1].hex : '#FFFFFF'); draw(); } }, '+ Colour'))));
    const adder = st.add === 'moods'
      ? h('div', { class: 'palmoods' }, PALETTE_MOODS.map(([n, cs]) => h('button', { class: 'palmood', type: 'button', onclick: () => { addPalette(n, cs); toast(`Added the palette ${n}.`); draw(); } }, h('b', null, n), chips(cs))))
      : st.add === 'theory'
        ? (() => {
          const rule = PALETTE_RULES.find(x => x[0] === st.rule), cs = ruleColors(st.rule, st.hue);
          const hue = h('input', { type: 'range', class: 'grad', min: 0, max: 359, step: 1, value: st.hue, 'aria-label': 'Hue',
            style: { background: 'linear-gradient(to right,' + [0, 60, 120, 180, 240, 300, 360].map(a => toHex(hsvToRgb(a % 360, 1, 1))).join(',') + ')' },
            oninput: e => { st.hue = +e.target.value; prev.replaceWith(prev = chips(ruleColors(st.rule, st.hue))); } });
          let prev = chips(cs);
          return h('div', { class: 'paltheory' },
            seg(PALETTE_RULES.map(r => [r[0], r[1]]), st.rule, v => { st.rule = v; draw(); }),
            h('p', { class: 'note' }, rule[3]),
            row('Starting hue', hue), prev,
            h('div', { class: 'actions' }, h('button', { class: 'btn primary', type: 'button', onclick: () => { const cs2 = ruleColors(st.rule, st.hue); addPalette(`${rule[1]} · ${cs2[0][0]}`, cs2); draw(); } }, 'Add this palette')));
        })()
        : h('div', { class: 'actions' }, h('button', { class: 'btn primary', type: 'button', onclick: () => { addPalette('', []); draw(); } }, 'Add an empty palette'));
    body.replaceChildren(
      h('p', { class: 'note' }, PALETTE_INFO),
      ...(list.length ? list : [h('p', { class: 'note' }, 'No palettes in this project yet. Add one below, or save a colour from any colour picker.')]),
      h('h4', { class: 'paladd' }, 'Add a palette'),
      seg([['moods', 'Moods'], ['theory', 'Colour theory'], ['empty', 'Empty']], st.add, v => { st.add = v; draw(); }),
      adder);
    const f = focus && body.querySelector('.palc.focus');
    if (f) { f.scrollIntoView({ block: 'center' }); focus = null; }
    // (opened to add one: at its ready-made palettes)
    if (adding) { adding = false; body.querySelector('.paladd').scrollIntoView({ block: 'start' }); }
  }
  const bg = h('div', { class: 'modal-bg', onclick: e => { if (e.target === bg) close(); } },
    h('div', { class: 'modal wide palwin', role: 'dialog', 'aria-label': 'Colour palettes' },
      h('header', null, 'Colour palettes'), body,
      h('footer', null, h('button', { class: 'btn primary', type: 'button', onclick: close }, 'Done'))));
  D.body.append(bg);
  D.addEventListener('keydown', key, true);
  draw();
}
