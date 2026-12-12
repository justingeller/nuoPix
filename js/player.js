// nouPix · js/player.js
// Player mode (noupix.py --player FOLDER): a permanent installation that plays one show by its schedule. The bridge
// (player.py) reads the show and the schedule and says which preset plays; this page plays it through the same engine
// as always, says what it did, and shows the status view (js/status.js) instead of the editor. It keeps nothing: the
// project in this browser's storage is the editor's, and stays as it was.

const PLAYER = document.documentElement.hasAttribute('data-player');   // the bridge marks the page it serves
const player = { show: '', preset: null, fallback: null, done: null, recorded: false, map: null };

// Preset: one look for the whole installation. Each zone plays its scene with that name, or its playlist with it when
// it has no such scene; a zone with neither fades to black, as every zone does for OFF.
const presetName = s => String(s || '').trim().toLowerCase();
function presetIn(z, name) {
  const n = presetName(name), sc = z.scenes.find(s => presetName(s.name) === n);
  return sc ? { sc } : { pl: z.playlists.find(p => p.steps.length && presetName(p.name) === n) };
}
const presetExists = name => project.zones.some(z => { const f = presetIn(z, name); return f.sc || f.pl; });
function playPreset(name) {
  for (const z of project.zones) {
    const { sc, pl } = name === 'OFF' ? {} : presetIn(z, name);
    if (pl) { playPlaylist(z, pl.id); continue; }
    stopPlaylist(z);
    if (sc) recallScene(z, sc, sc.fade);
    else if (z.layers.length || z.scene) { startFade(z, project.settings.fade, null); z.layers = []; z.scene = null; }
  }
  syncMedia();
}
// Plays what the bridge asked for, once the show is there, and says so. Asked for what plays already, it only says so.
function playerPlay(seq) {
  if (player.recorded) {   // the bridge plays a recording: nothing is drawn here
    if (player.done !== null || project.zones.some(z => z.layers.length)) { for (const z of project.zones) { z._play = null; z._fade = null; z.layers = []; z.scene = null; } syncMedia(); }
    player.done = null;
    return;
  }
  if (!player.show || player.preset == null) return;
  const missing = player.preset !== 'OFF' && !presetExists(player.preset);
  const playing = !missing ? player.preset : player.fallback !== 'OFF' && presetExists(player.fallback) ? player.fallback : 'OFF';
  if (player.done !== playing) { player.done = playing; playPreset(playing); }
  bridgeSend({ t: 'player', op: 'playing', seq, playing, missing: missing ? player.preset : null });
}
function playerOpen(key, show) {
  loadProject(show);
  // nothing the show was left on, or plays on open, shows before its preset does
  for (const z of project.zones) { z._play = null; z._fade = null; z.layers = []; z.scene = null; }
  player.show = key; player.done = null;
}
// Messages from the bridge. ready: this page (again) has its bridge; it says which show it has, if any.
function playerHello() { bridgeSend({ t: 'player', op: 'ready', have: player.show }); }
function playerMessage(m) {
  if (m.op === 'show') {
    try { playerOpen(m.key, m.project); } catch (e) { report('opening the show', e); player.show = ''; return; }
    if (player.seq) playerPlay(player.seq);
  } else if (m.op === 'recording') player.map = m.fixtures ? m : null;
  else if (m.op === 'play') { Object.assign(player, { preset: m.preset, fallback: m.fallback, seq: m.seq, recorded: !!m.recorded }); playerPlay(m.seq); }
}
// A recording's frame, 15 a second, for the picture of the lights: each pixel's channels as the colour they make
function playerPicture(buf) {
  const u8 = new Uint8Array(buf);
  if (u8[0] !== 78 || u8[1] !== 80 || u8[2] !== 88 || u8[3] !== 82) return false;   // NPXR
  if (!player.map || !player.recorded) return true;
  if (geomDirty) rebuildGeometry();
  for (const m of player.map.fixtures) {
    const f = fxById(m.id), n = m.ch.length;
    if (!f || f._n !== n) continue;   // laid out otherwise since
    for (let i = 0; i < n; i++) recColor(u8, m.ch[i] < 0 ? -1 : 4 + m.ch[i], m, f._disp, i * 3);
  }
  frameIndex++;
  return true;
}
// Every 5 seconds: what the bridge can't see, and the output asked for again (another window may have had it)
function playerReport() {
  if (!bridge.connected) return;
  bridgeSend({ t: 'output', on: true });
  const used = new Set(project.zones.flatMap(z => z.layers.map(L => L.src)));
  const media = project.sources.filter(s => used.has(s.id) && (s.kind === 'image' || s.kind === 'video') && !s.builtin && !mediaEls.get(s.id) && (!s.media || s._mediaGone === s.media)).map(s => s.name);
  bridgeSend({ t: 'player', op: 'report', media, gpu: mixer.ok, stale: !!player.map && recMap().patch !== player.map.patch });
}

/* ---------- the window ---------- */
function initPlayer() {
  const root = h('main', { id: 'playerView' });
  document.body.append(root);
  statusView(root);
  playerLights(root);
  const file = h('input', { type: 'file', accept: '.csv,text/csv', hidden: true });
  const box = h('div', { class: 'pv-import', hidden: true });
  // Quitting asks first, here in the page: a window.confirm would stop the output
  const ask = h('div', { class: 'pv-import pv-ask', hidden: true }, h('p', null, 'Stop the player? The lights go dark until it is started again.'),
    h('div', { class: 'pv-tools' }, h('button', { type: 'button', onclick: () => { ask.hidden = true; } }, 'Keep playing'), h('button', { type: 'button', onclick: e => playerQuit(ask, e.currentTarget) }, 'Stop and quit')));
  file.addEventListener('change', () => { if (file.files[0]) playerImport(file.files[0], box); file.value = ''; });
  root.append(h('div', { class: 'pv-tools' },
    h('button', { type: 'button', onclick: e => openSchedule(root, e.currentTarget) }, 'Edit schedule'),
    h('button', { type: 'button', onclick: () => file.click() }, 'Import schedule…'),
    h('button', { type: 'button', onclick: () => { const a = h('a', { href: '/player/schedule.csv', download: 'schedule.csv' }); document.body.append(a); a.click(); a.remove(); } }, 'Export schedule'),
    h('button', { type: 'button', onclick: () => { ask.hidden = false; ask.querySelector('button').focus(); } }, 'Quit player')), file, box, ask);
  // a file dropped on the window doesn't open in the show's place
  for (const t of ['dragover', 'drop']) document.addEventListener(t, e => { e.preventDefault(); e.stopImmediatePropagation(); }, true);
  setInterval(playerReport, 5000);
}
// The lights as they are now, beside the status: every fixture's pixels in the colours they get (as on the editor's
// stage), all of them fitted in the space. Which points of the picture each pixel lights, and how much, is worked out
// once for a layout and size, so a drawing only fills colours in: canvas shapes are drawn after the script is done,
// where their cost can't be seen, and thousands of them stalled the output. The output comes first: at most 30
// drawings a second, and fewer, down to one, while frames go out slower than the show asks.
const LIGHTS_AREA = 5e5, LIGHTS_POINTS = 1.5e6;   // the picture's points, and how many are lit in all, at most
function playerLights(root) {
  const c = h('canvas', { class: 'pv-lights', role: 'img', 'aria-label': 'The lights as they are now' }), g = c.getContext('2d', { willReadFrequently: true });
  root.prepend(c);
  let map = null, at = 0, frame = -1, gap = 33, seen = null;
  // { key, img, runs: per fixture, for each pixel where its points start (first), their place (to) and strength (much) }
  const layout = (key, W, H, scale) => {
    const fx = project.fixtures.filter(f => f._n && f._disp), w = Math.max(1, Math.round(W * scale)), hh = Math.max(1, Math.round(H * scale));
    const m = { key, w, h: hh, img: g.createImageData(w, hh), runs: [] };
    if (!fx.length) return m;
    const b = fx.map(fixtureBounds), min = k => b.reduce((v, q) => Math.min(v, q[k]), Infinity), max = k => b.reduce((v, q) => Math.max(v, q[k]), -Infinity);
    const x0 = min('x0'), y0 = min('y0'), x1 = max('x1'), y1 = max('y1'), pad = Math.min(w, hh) * 0.08;
    const z = Math.min((w - 2 * pad) / Math.max(1, x1 - x0), (hh - 2 * pad) / Math.max(1, y1 - y0)), ox = (w - (x0 + x1) * z) / 2, oy = (hh - (y0 + y1) * z) / 2;
    let points = 0;
    for (const f of fx) {
      const r = clamp(f._pitch * z * 0.36, 0.6, pad * 0.45), far = r * 2.1 + 0.5, first = new Uint32Array(f._n + 1), to = [], much = [];
      for (let i = 0; i < f._n; i++) {
        const x = f._pts[2 * i] * z + ox, y = f._pts[2 * i + 1] * z + oy;
        first[i] = to.length;
        for (let py = Math.max(0, Math.floor(y - far)); py <= Math.min(hh - 1, y + far); py++) for (let px = Math.max(0, Math.floor(x - far)); px <= Math.min(w - 1, x + far); px++) {
          const d = Math.hypot(px + 0.5 - x, py + 0.5 - y), dot = clamp(r + 0.5 - d, 0, 1), glow = d < far ? 0.3 * (1 - d / far) ** 2 : 0, v = Math.max(dot, glow);
          if (v > 0.01) { to.push((py * w + px) * 4); much.push(v); }
        }
        if ((points += to.length - first[i]) > LIGHTS_POINTS && scale > 0.1) return layout(key, W, H, scale * 0.7);   // smaller, then
      }
      first[f._n] = to.length;
      m.runs.push({ f, first, to: Uint32Array.from(to), much: Float32Array.from(much) });
    }
    return m;
  };
  const paint = (W, H) => {
    const key = `${geomVersion} ${W} ${H}`;
    if (!map || map.key !== key) { map = layout(key, W, H, Math.min(devicePixelRatio, Math.sqrt(LIGHTS_AREA / (W * H)))); c.width = map.w; c.height = map.h; }
    const px = map.img.data;
    new Uint32Array(px.buffer).fill(0);
    for (const { f, first, to, much } of map.runs) {
      const D = f._disp;
      for (let i = 0; i < f._n; i++) {
        const lit = D[3 * i] + D[3 * i + 1] + D[3 * i + 2] > 6;   // a dark one stays just visible, grey
        const R = lit ? D[3 * i] : 34, G = lit ? D[3 * i + 1] : 34, B = lit ? D[3 * i + 2] : 34;
        for (let k = first[i], end = first[i + 1]; k < end; k++) {
          const o = to[k], v = much[k];
          if (!lit && v <= 0.3) continue;   // and have no glow
          const a = R * v, e = G * v, u = B * v;
          if (a > px[o]) px[o] = a;
          if (e > px[o + 1]) px[o + 1] = e;
          if (u > px[o + 2]) px[o + 2] = u;
          px[o + 3] = 255;
        }
      }
    }
    g.putImageData(map.img, 0, 0);
  };
  const draw = now => {
    requestAnimationFrame(draw);
    if (!seen || now - seen.t > 1000) {   // a second on: did the frames go out as fast as asked?
      if (seen) gap = clamp(!player.recorded && (frameIndex - seen.n) * tickPeriod / (now - seen.t) < 0.9 ? gap * 2 : gap * 0.9, 33, 1000);
      seen = { t: now, n: frameIndex };
    }
    if (!player.show || frame === frameIndex || now - at < gap - 4 || geomDirty) return;
    const W = c.clientWidth, H = c.clientHeight;
    if (!W || !H) return;   // the schedule editor is open over it
    at = now; frame = frameIndex;
    try { paint(W, H); } catch (e) { report('the picture of the lights', e); }
  };
  requestAnimationFrame(draw);
}
// The program stops and the window closes. Where the browser keeps the window, a plain page takes this one's place: left
// as it is, it would connect to the next nouPix started on this address and send to its lights.
async function playerQuit(box, button) {
  button.disabled = true;
  const r = await playerAsk('/player/quit', '');
  if (!r.ok) { button.disabled = false; box.querySelector('p').textContent = r.errors[0]; return; }
  window.close();
  setTimeout(() => location.replace(URL.createObjectURL(new Blob(['<!DOCTYPE html><meta charset="utf-8"><title>nouPix Player</title><body style="background:#000;color:#f0f0f0;font:18px system-ui;display:grid;place-items:center;height:90vh">The player has stopped. You can close this window.'], { type: 'text/html' }))), 400);
}
async function playerAsk(to, body) {
  try { return await (await fetch(to, body === undefined ? { cache: 'no-store' } : { method: 'POST', body })).json(); }
  catch (e) { return { ok: false, errors: ['The bridge did not answer. Try again in a moment.'] }; }
}
// A schedule chosen: what it does on the nights ahead, or what is wrong with it, before it takes the other's place
async function playerImport(f, box) {
  const close = () => { box.hidden = true; box.replaceChildren(); };
  const show = (...parts) => { box.hidden = false; box.replaceChildren(...parts.filter(Boolean)); box.scrollIntoView({ block: 'nearest' }); };
  const wrong = r => show(h('p', { class: 'bad' }, 'The schedule was not imported. The one running goes on.'), ...(r.errors || []).map(e => h('p', null, e)), h('div', { class: 'pv-tools' }, h('button', { type: 'button', onclick: close }, 'Close')));
  const r = await playerAsk('/player/check', f);
  if (!r.ok) return wrong(r);
  show(
    h('p', null, `The next ${r.nights.length} nights with ${f.name}:`),
    r.unknown.length ? h('p', { class: 'warn' }, `Not in the show: ${r.unknown.join(', ')}. The default plays instead.`) : null,
    h('div', { class: 'pv-nights' }, h('table', null, h('tbody', null, r.nights.map(n => h('tr', null, h('td', null, n.date), h('td', null, statusPreset(n.preset)), h('td', null, n.on ? `${n.on} to ${n.off}` : '')))))),
    h('div', { class: 'pv-tools' },
      h('button', { type: 'button', onclick: async e => {
        e.currentTarget.disabled = true;
        const done = await playerAsk('/player/schedule', new Blob([r.csv], { type: 'text/csv' }));
        if (done.ok) close(); else wrong(done);
      } }, 'Replace schedule'),
      h('button', { type: 'button', onclick: close }, 'Cancel')));
}
