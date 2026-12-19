// nouPix · js/util.js
// Small helpers used everywhere: page elements ($, $$, h, svgEl), numbers and text (clamp, wrap180, fmtN, pct…),
// local storage (store), toast messages, error reports, file download and the icon set. Uses nothing else.

/* ---------- utilities ---------- */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  if (attrs) for (const k in attrs) {
    const v = attrs[k];
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    // (custom properties, --name, need setProperty: assigning them does nothing)
    else if (k === 'style' && typeof v === 'object') { for (const [p, x] of Object.entries(v)) if (p.startsWith('--')) { if (x != null) el.style.setProperty(p, x); } else el.style[p] = x; }
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else if (k === 'html') el.innerHTML = v;
    else if (k === 'value' || k === 'checked' || k === 'selected' || k === 'disabled' || k === 'draggable') el[k] = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const c of kids.flat(Infinity)) if (c != null && c !== false) el.append(c instanceof Node ? c : String(c));
  return el;
}
const svgEl = markup => { const t = document.createElement('template'); t.innerHTML = markup.trim(); return t.content.firstChild; };
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const esc = t => String(t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const uid = () => Math.random().toString(36).slice(2, 10);
const rad = d => d * Math.PI / 180;
const wrap180 = a => ((a % 360) + 540) % 360 - 180;   // an angle in degrees, as -180 to 180
const wrap360 = a => ((a % 360) + 360) % 360;         // an angle in degrees, as 0 to 360
const fmtN = n => Math.round(n).toLocaleString('en-US');
const fmtV = v => (Number.isInteger(v) ? String(v) : String(Math.round(v * 100) / 100));
function parseIP(s) {
  const m = /^\s*(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})\s*$/.exec(s || '');
  if (!m) return null;
  const b = m.slice(1).map(Number);
  return b.every(x => x <= 255) ? b : null;
}
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem(k, typeof v === 'string' ? v : JSON.stringify(v)); return true; } catch (e) { return false; } },
  remove(k) { try { localStorage.removeItem(k); } catch (e) { /* storage off */ } },
};
// This app was called openLedMapper, and Weft before that: what it kept in the browser carries over (once, and only
// where nothing newer is kept)
function carryOverStorage() {
  for (const old of ['openledmapper.', 'weft.']) for (const k of ['project', 'ui', 'guide', 'project.unopened', 'clip', 'remote', 'colors']) {
    try {
      const v = localStorage.getItem(old + k);
      if (v == null || localStorage.getItem('noupix.' + k) != null) continue;
      localStorage.removeItem(old + k); // makes room for the copy
      try { localStorage.setItem('noupix.' + k, v); } catch (e) { localStorage.setItem(old + k, v); }
    } catch (e) { /* storage off */ }
  }
}
// An element of this page or of a window it draws into (where `instanceof Element` is false: another window's)
const isEl = x => !!x && x.nodeType === 1;
// The window the user is working in: this page, or a window it draws into (the MIDI or the Scenes window), so
// messages, menus and dialogs show where they are looking
let uiDoc = document;
function watchDoc(d) { for (const t of ['pointerdown', 'keydown', 'focusin']) d.addEventListener(t, () => { uiDoc = d; }, true); }
const uiDocNow = () => (uiDoc !== document && uiDoc.defaultView && !uiDoc.defaultView.closed ? uiDoc : document);
watchDoc(document);
function toast(msg, kind = '') {
  const t = h('div', { class: 'toast ' + kind, role: 'status' }, msg);
  ($('#toasts', uiDocNow()) || $('#toasts')).append(t);
  setTimeout(() => t.remove(), kind === 'err' ? 6000 : 3200);
}
function debounce(fn, ms) { let id; return (...a) => { clearTimeout(id); id = setTimeout(() => fn(...a), ms); }; }
// An error in one part of a frame (a shader, the stage) must not stop the output or the stage: it is logged once
const reported = new Set();
function report(where, e) {
  const key = where + ': ' + ((e && e.message) || e);
  if (reported.has(key)) return;
  reported.add(key);
  console.error('JGPix, ' + key, e);
}
function download(name, text, type = 'application/json') {
  const a = h('a', { href: URL.createObjectURL(new Blob([text], { type })), download: name });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
// Thin line icons for buttons without boxes (gbtn, ui-forms.js): 16 × 16, drawn in 1.2 px lines with square ends
const LINE_ICONS = {
  play: '<path d="M5 3.5l8 4.5-8 4.5z" fill="currentColor" stroke="none"/>',
  pause: '<path d="M4.5 3.5h2.5v9H4.5zM9 3.5h2.5v9H9z" fill="currentColor" stroke="none"/>',
  stop: '<rect x="4" y="4" width="8" height="8" fill="currentColor" stroke="none"/>',
  back: '<path d="M4 3.5v9"/><path d="M12.5 3.5L6 8l6.5 4.5z" fill="currentColor" stroke="none"/>',
  link: '<path d="M6.3 9.7l3.4-3.4"/><path d="M7.2 4.6l1.1-1.1a2.6 2.6 0 0 1 3.7 3.7L10.9 8.3"/><path d="M8.8 11.4l-1.1 1.1a2.6 2.6 0 0 1-3.7-3.7L5.1 7.7"/>',
  once: '<path d="M2 8h9"/><path d="M8.5 5.5L11 8l-2.5 2.5"/><path d="M13.5 4v8"/>',
  // every output of the Patch tab folded (two chevrons meeting on a line) or unfolded (moving apart from it)
  foldAll: '<path d="M2.5 8h11"/><path d="M5 2.5l3 3 3-3"/><path d="M5 13.5l3-3 3 3"/>',
  unfoldAll: '<path d="M2.5 8h11"/><path d="M5 5.5l3-3 3 3"/><path d="M5 10.5l3 3 3-3"/>',
  loop: '<path d="M6 11.5H2.5v-7h11v7H9"/><path d="M10.5 9.5L8.5 11.5l2 2"/>',
  region: '<path d="M3 3.5H1.5v9H3M13 3.5h1.5v9H13"/><path d="M7 10.5H4.5v-5h7v5H9"/><path d="M10 9L8.5 10.5 10 12"/>',
  loopfit: '<path d="M3.5 3.5H2v9h1.5M12.5 3.5H14v9h-1.5"/><path d="M5 8h6"/><path d="M6.5 6.5L5 8l1.5 1.5M9.5 6.5L11 8l-1.5 1.5"/>',
  fit: '<path d="M2 5.5V2h3.5M10.5 2H14v3.5M14 10.5V14h-3.5M5.5 14H2v-3.5"/><rect x="5.5" y="5.5" width="5" height="5"/>',
  marker: '<path d="M4 14.5V1.5"/><path d="M4 2h8l-2 2.75L12 7.5H4"/><path d="M12 10v5M9.5 12.5h5"/>',
  audio: '<path d="M2 7v2M4.5 5v6M7 3v10M9.5 6v4"/><path d="M13 9.5v5M10.5 12h5"/>',
  snap: '<path d="M4 2v6a4 4 0 008 0V2"/><path d="M4 5h2.5M9.5 5H12"/>',
  plus: '<path d="M8 3v10M3 8h10"/>',
  folder: '<path d="M1.5 3.5h4.5l1.5 1.5h7v7.5h-13z"/><path d="M1.5 6.5h13"/>',
  // save: a disk, for writing a colour over the one it was (Overwrite in a colour palette)
  save: '<path d="M3 3h8l2 2v8H3z"/><path d="M5.5 3v3h4.5V3"/><rect x="5.5" y="9" width="5" height="4"/>',
  // a tick and a cross, for a line's own Add and Cancel
  ok: '<path d="M3 8.5l3.2 3.2L13 4.8"/>',
  cancel: '<path d="M4.5 4.5l7 7M11.5 4.5l-7 7"/>',
  more: '<circle cx="3.5" cy="8" r="1" fill="currentColor" stroke="none"/><circle cx="8" cy="8" r="1" fill="currentColor" stroke="none"/><circle cx="12.5" cy="8" r="1" fill="currentColor" stroke="none"/>',
  hzoom: '<path d="M1.5 8h13"/><path d="M4 5.5L1.5 8 4 10.5M12 5.5l2.5 2.5-2.5 2.5"/>',
  vzoom: '<path d="M8 1.5v13"/><path d="M5.5 4L8 1.5 10.5 4M5.5 12L8 14.5 10.5 12"/>',
  // a scene edited: a pencil, its tip on a line (save what plays into the scene)
  edit: '<path d="M3 13l1-3.5 7-7 2.5 2.5-7 7z"/><path d="M9.5 4L12 6.5"/><path d="M2 15h12"/>',
  // Patch mode: universes (blocks stacked), pixels (dots along a line), manual (one dot set at a place)
  byUni: '<rect x="2.5" y="2.5" width="11" height="2.75"/><rect x="2.5" y="6.62" width="11" height="2.75"/><rect x="2.5" y="10.75" width="11" height="2.75"/>',
  byPx: '<path d="M1.5 8h13"/><circle cx="3.5" cy="8" r="1.4" fill="currentColor"/><circle cx="8" cy="8" r="1.4" fill="currentColor"/><circle cx="12.5" cy="8" r="1.4" fill="currentColor"/>',
  byHand: '<path d="M8 1.5v3M8 11.5v3M1.5 8h3M11.5 8h3"/><circle cx="8" cy="8" r="3.5"/><circle cx="8" cy="8" r="1" fill="currentColor"/>',
};
// (the timeline's length set to the end of what is on it: its contents with the end line right after them)
LINE_ICONS.lenfit = '<rect x="1.5" y="5" width="9" height="6"/><path d="M13.5 2.5v11"/><path d="M10.5 8h3"/>';
// flip: an axis (dashed) with the picture on one side and its mirror, filled, on the other
LINE_ICONS.flipH = '<path d="M8 1.5v13" stroke-dasharray="1.6 1.4"/><path d="M6 4.5L2 8l4 3.5z"/><path d="M10 4.5L14 8l-4 3.5z" fill="currentColor"/>';
// a file of MIDI mappings: a sheet with its corner folded and a fader on it (the MIDI window's Mappings)
LINE_ICONS.mapfile = '<path d="M3 1.5h6.5l3.5 3.5v9.5H3z"/><path d="M9.5 1.5V5H13"/><path d="M6 7.5v5"/><path d="M4.5 9.5h3"/><path d="M10 7.5v5"/><path d="M8.5 11h3"/>';
LINE_ICONS.flipV = '<path d="M1.5 8h13" stroke-dasharray="1.6 1.4"/><path d="M4.5 6L8 2l3.5 4z"/><path d="M4.5 10L8 14l3.5-4z" fill="currentColor"/>';
const lineIcon = k => `<svg class="li" viewBox="0 0 16 16" aria-hidden="true">${LINE_ICONS[k] || ''}</svg>`;
const ICONS = {
  stream: '<svg viewBox="0 0 16 16"><circle cx="8" cy="9" r="1.6" fill="currentColor"/><path d="M5.2 6.3a3.8 3.8 0 0 0 0 5.4M10.8 6.3a3.8 3.8 0 0 1 0 5.4M3.2 4.3a6.6 6.6 0 0 0 0 9.4M12.8 4.3a6.6 6.6 0 0 1 0 9.4" fill="none" stroke="currentColor" stroke-width="1.3"/></svg>',
  play: '<svg viewBox="0 0 16 16"><path d="M4.5 2.8v10.4L13 8z" fill="currentColor"/></svg>',
  pause: '<svg viewBox="0 0 16 16"><g fill="currentColor"><rect x="3.5" y="3" width="3" height="10" rx=".5"/><rect x="9.5" y="3" width="3" height="10" rx=".5"/></g></svg>',
  rotL: '<svg viewBox="0 0 16 16"><path d="M3.6 6.2A5 5 0 1 1 3.2 10" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/><path d="M2.4 2.8v3.9h3.9" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  rotR: '<svg viewBox="0 0 16 16"><path d="M12.4 6.2A5 5 0 1 0 12.8 10" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/><path d="M13.6 2.8v3.9H9.7" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  next: '<svg viewBox="0 0 16 16"><g fill="currentColor"><path d="M3 2.8v10.4L10.5 8z"/><rect x="11" y="3" width="2" height="10" rx=".5"/></g></svg>',
  playlist: '<svg viewBox="0 0 16 16"><path d="M2 3.5h8.5M2 7h8.5M2 10.5h4.5" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/><path d="M9.5 9v5.5l4.6-2.75z" fill="currentColor"/></svg>',
  power: '<svg viewBox="0 0 16 16"><path d="M8 2v5.5M4.6 4.4a5 5 0 106.8 0" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>',
  restart: '<svg viewBox="0 0 16 16"><g fill="currentColor"><rect x="3" y="3" width="2" height="10" rx=".5"/><path d="M13 2.8v10.4L5.5 8z"/></g></svg>',
  line: '<svg viewBox="0 0 16 16"><path d="M2.5 13.5l11-11" stroke="currentColor" stroke-width="1.5"/><circle cx="2.5" cy="13.5" r="1.6" fill="currentColor"/><circle cx="13.5" cy="2.5" r="1.6" fill="currentColor"/></svg>',
  matrix: '<svg viewBox="0 0 16 16"><g fill="currentColor"><rect x="2" y="2" width="3" height="3"/><rect x="6.5" y="2" width="3" height="3"/><rect x="11" y="2" width="3" height="3"/><rect x="2" y="6.5" width="3" height="3"/><rect x="6.5" y="6.5" width="3" height="3"/><rect x="11" y="6.5" width="3" height="3"/><rect x="2" y="11" width="3" height="3"/><rect x="6.5" y="11" width="3" height="3"/><rect x="11" y="11" width="3" height="3"/></g></svg>',
  circle: '<svg viewBox="0 0 16 16"><circle cx="8" cy="8" r="5.5" fill="none" stroke="currentColor" stroke-width="1.5"/><circle cx="8" cy="2.5" r="1.6" fill="currentColor"/></svg>',
  dot: '<svg viewBox="0 0 16 16"><circle cx="8" cy="8" r="4.1" fill="currentColor"/><circle cx="8" cy="8" r="6.2" fill="none" stroke="currentColor" stroke-width="1" opacity=".55"/></svg>',
  path: '<svg viewBox="0 0 16 16"><path d="M2 12c3-7 4 1 7-3s4-5 5-5.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  isf: '<svg viewBox="0 0 16 16"><path d="M5 4L2 8l3 4M11 4l3 4-3 4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  image: '<svg viewBox="0 0 16 16"><rect x="2" y="3" width="12" height="10" rx="1" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M3 12l3.5-4 2.5 3 1.5-1.5L13 12" fill="none" stroke="currentColor" stroke-width="1.3"/></svg>',
  video: '<svg viewBox="0 0 16 16"><rect x="2" y="3.5" width="12" height="9" rx="1" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M7 6v4l3.5-2z" fill="currentColor"/></svg>',
  screen: '<svg viewBox="0 0 16 16"><rect x="2" y="3" width="12" height="8" rx="1" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M6 14h4M8 11v3" stroke="currentColor" stroke-width="1.4"/></svg>',
  camera: '<svg viewBox="0 0 16 16"><rect x="1.5" y="4.5" width="9.5" height="7" rx="1" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M11 7l3.5-2v6L11 9z" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/></svg>',
  capture: '<svg viewBox="0 0 16 16"><rect x="2" y="3" width="12" height="8" rx="1" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M8 5.5v4M6.3 8L8 9.7 9.7 8" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M5 13.5h6" stroke="currentColor" stroke-width="1.4"/></svg>',
  eye: '<svg viewBox="0 0 16 16"><path d="M1.5 8S4 3.5 8 3.5 14.5 8 14.5 8 12 12.5 8 12.5 1.5 8 1.5 8z" fill="none" stroke="currentColor" stroke-width="1.3"/><circle cx="8" cy="8" r="2" fill="currentColor"/></svg>',
  eyeOff: '<svg viewBox="0 0 16 16"><path d="M2 2l12 12M6.2 4A7 7 0 018 3.5C12 3.5 14.5 8 14.5 8a12 12 0 01-2 2.6M9.9 12.2A6 6 0 018 12.5C4 12.5 1.5 8 1.5 8a12 12 0 012.4-3" fill="none" stroke="currentColor" stroke-width="1.3"/></svg>',
  bulb: '<svg viewBox="0 0 16 16"><path d="M8 1.8a4.3 4.3 0 00-2.6 7.7c.5.4.8 1 .8 1.6v.6h3.6v-.6c0-.6.3-1.2.8-1.6A4.3 4.3 0 008 1.8z" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/><path d="M6.3 13.2h3.4M6.8 14.8h2.4" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/></svg>',
  unlock: '<svg viewBox="0 0 16 16"><rect x="3.5" y="7" width="9" height="6.5" rx="1" fill="currentColor"/><path d="M5.5 7V5a2.5 2.5 0 014.9-.7" fill="none" stroke="currentColor" stroke-width="1.4"/></svg>',
  lock: '<svg viewBox="0 0 16 16"><rect x="3.5" y="7" width="9" height="6.5" rx="1" fill="currentColor"/><path d="M5.5 7V5a2.5 2.5 0 015 0v2" fill="none" stroke="currentColor" stroke-width="1.4"/></svg>',
  zone: '<svg viewBox="0 0 16 16"><rect x="2.5" y="3.5" width="11" height="9" rx="1" fill="none" stroke="currentColor" stroke-width="1.4" stroke-dasharray="2.5 1.8"/><rect x="1" y="2" width="3" height="3" fill="currentColor"/><rect x="12" y="11" width="3" height="3" fill="currentColor"/></svg>',
  x: '<svg viewBox="0 0 12 12" width="11" height="11"><path d="M3 3l6 6M9 3L3 9" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  monitor: '<svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.3"><rect x="1.5" y="2.5" width="13" height="11"/><path d="M4 11V8M6.5 11V5.5M9 11V7M11.5 11V4.5"/></svg>',
  out: '<svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="square"><rect x="2" y="4" width="8" height="8"/><path d="M10 8h4.5M12 5.5 14.5 8 12 10.5"/></svg>',
  trash: '<svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 4.5h11M6 4.5V3h4v1.5M4 4.5l.7 9h6.6l.7-9M6.7 7v4.5M9.3 7v4.5"/></svg>',
  alignL: '<svg viewBox="0 0 16 16"><path d="M2.5 1.5v13" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/><g fill="currentColor"><rect x="4.5" y="4" width="9" height="3" rx=".6"/><rect x="4.5" y="9" width="5.5" height="3" rx=".6"/></g></svg>',
  alignCX: '<svg viewBox="0 0 16 16"><path d="M8 1.5v13" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/><g fill="currentColor"><rect x="3" y="4" width="10" height="3" rx=".6"/><rect x="5" y="9" width="6" height="3" rx=".6"/></g></svg>',
  alignR: '<svg viewBox="0 0 16 16"><path d="M13.5 1.5v13" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/><g fill="currentColor"><rect x="2.5" y="4" width="9" height="3" rx=".6"/><rect x="6" y="9" width="5.5" height="3" rx=".6"/></g></svg>',
  alignT: '<svg viewBox="0 0 16 16"><path d="M1.5 2.5h13" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/><g fill="currentColor"><rect x="4" y="4.5" width="3" height="9" rx=".6"/><rect x="9" y="4.5" width="3" height="5.5" rx=".6"/></g></svg>',
  alignCY: '<svg viewBox="0 0 16 16"><path d="M1.5 8h13" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/><g fill="currentColor"><rect x="4" y="3" width="3" height="10" rx=".6"/><rect x="9" y="5" width="3" height="6" rx=".6"/></g></svg>',
  alignB: '<svg viewBox="0 0 16 16"><path d="M1.5 13.5h13" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/><g fill="currentColor"><rect x="4" y="2.5" width="3" height="9" rx=".6"/><rect x="9" y="6" width="3" height="5.5" rx=".6"/></g></svg>',
  distH: '<svg viewBox="0 0 16 16"><path d="M1.5 2v12M14.5 2v12" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" opacity=".55"/><g fill="currentColor"><rect x="3.6" y="4" width="2.2" height="8" rx=".5"/><rect x="6.9" y="4" width="2.2" height="8" rx=".5"/><rect x="10.2" y="4" width="2.2" height="8" rx=".5"/></g></svg>',
  distV: '<svg viewBox="0 0 16 16"><path d="M2 1.5h12M2 14.5h12" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" opacity=".55"/><g fill="currentColor"><rect x="4" y="3.6" width="8" height="2.2" rx=".5"/><rect x="4" y="6.9" width="8" height="2.2" rx=".5"/><rect x="4" y="10.2" width="8" height="2.2" rx=".5"/></g></svg>',
  centre: '<svg viewBox="0 0 16 16"><rect x="1.75" y="1.75" width="12.5" height="12.5" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.3"/><rect x="5.5" y="5.5" width="5" height="5" rx=".6" fill="currentColor"/></svg>',
  group: '<svg viewBox="0 0 16 16"><path d="M1.75 4.25a1 1 0 011-1h3.2l1.5 1.5h5.8a1 1 0 011 1v6.5a1 1 0 01-1 1H2.75a1 1 0 01-1-1z" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linejoin="round"/></svg>',
  groupAdd: '<svg viewBox="0 0 16 16"><path d="M1.75 4.25a1 1 0 011-1h3.2l1.5 1.5h5.8a1 1 0 011 1v6.5a1 1 0 01-1 1H2.75a1 1 0 01-1-1z" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linejoin="round"/><path d="M8 7.2v4M6 9.2h4" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>',
  ungroup: '<svg viewBox="0 0 16 16"><path d="M1.75 4.25a1 1 0 011-1h3.2l1.5 1.5h5.8a1 1 0 011 1v6.5a1 1 0 01-1 1H2.75a1 1 0 01-1-1z" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linejoin="round" stroke-dasharray="2.2 1.6"/><path d="M6 9.2h4" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>',
  panel: '<svg viewBox="0 0 16 16"><rect x="1.75" y="2.75" width="12.5" height="10.5" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M10 3v10" stroke="currentColor" stroke-width="1.3"/><rect x="10.6" y="3.4" width="3" height="9.2" fill="currentColor" opacity=".45"/></svg>',
  panelLeft: '<svg viewBox="0 0 16 16"><rect x="1.75" y="2.75" width="12.5" height="10.5" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M6 3v10" stroke="currentColor" stroke-width="1.3"/><rect x="2.4" y="3.4" width="3" height="9.2" fill="currentColor" opacity=".45"/></svg>',
  panelBottom: '<svg viewBox="0 0 16 16"><rect x="1.75" y="2.75" width="12.5" height="10.5" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M2 9.5h12" stroke="currentColor" stroke-width="1.3"/><rect x="2.4" y="10.1" width="11.2" height="2.5" fill="currentColor" opacity=".45"/></svg>',
  popout: '<svg viewBox="0 0 16 16"><path d="M7 3H3.5A1.5 1.5 0 0 0 2 4.5v8A1.5 1.5 0 0 0 3.5 14h8a1.5 1.5 0 0 0 1.5-1.5V9" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/><path d="M9.5 2H14v4.5M14 2L7.5 8.5" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  sun: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><circle cx="8" cy="8" r="2.9"/><path d="M8 1.4v1.7M8 12.9v1.7M1.4 8h1.7M12.9 8h1.7M3.3 3.3l1.2 1.2M11.5 11.5l1.2 1.2M3.3 12.7l1.2-1.2M11.5 4.5l1.2-1.2"/></svg>',
  moon: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"><path d="M13.4 9.7A5.7 5.7 0 0 1 6.3 2.6a5.7 5.7 0 1 0 7.1 7.1z"/></svg>',
  chev: '<svg viewBox="0 0 10 10"><path d="M2 3.5l3 3 3-3" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
};
const icon = name => svgEl(ICONS[name]);

/* ---------- checking values ---------- */
// Project files can be older, partial or edited by hand. Missing or unreadable values get their defaults,
// so the file opens instead of stopping the app; complete files come through unchanged.
const isObj = v => !!v && typeof v === 'object' && !Array.isArray(v);
const isId = v => (typeof v === 'string' && v !== '') || (typeof v === 'number' && isFinite(v));
// a finite number, or a string holding one; anything else gets the default
const numOr = (v, d) => (typeof v === 'number' ? (isFinite(v) ? v : d) : typeof v === 'string' && v.trim() !== '' && isFinite(+v) ? +v : d);

/* ---------- formats ---------- */
const pct = v => Math.round(v * 100) + '%';
// A file's size, short: 840 kB, 12.3 MB, 1.24 GB
const fmtBytes = n => (n >= 1e9 ? (n / 1e9).toFixed(2) + ' GB' : n >= 1e6 ? (n / 1e6).toFixed(1) + ' MB' : n >= 1e3 ? Math.round(n / 1e3) + ' kB' : n + ' B');
// For JSON.stringify: leaves out the keys starting with _ (worked out at run time, never saved)
const replacer = (k, v) => (k.startsWith('_') ? undefined : v);
// Several fixtures align to the box around all of them, a single one to the canvas. Locked fixtures stay put,
// but still count for the box, so the others can be lined up with one that is locked.
// With one whole group selected, its fixtures are lined up with each other. Otherwise each whole group in the
// selection moves as one block (a block holding a locked fixture stays put), and the other fixtures one by one.
const r3 = v => Math.round(v * 1000) / 1000;
const fmtDur = d => !isFinite(d) ? 'live' : `${Math.floor(d / 60)}:${(d % 60).toFixed(1).padStart(4, '0')}`;

/* ---------- keys ---------- */
const MOD = /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘' : 'Ctrl ';
const typingIn = t => t && t.closest && t.closest('input:not([type=checkbox]):not([type=range]):not([type=color]), textarea, select, [contenteditable="true"]');
