// nouPix · js/player.js
// Player mode (noupix.py --player FOLDER): a permanent installation that plays one show by its schedule. The bridge
// (player.py) reads the show and the schedule and says which preset plays; this page plays it through the same engine
// as always, says what it did, and shows the status view (js/status.js) instead of the editor. It keeps nothing: the
// project in this browser's storage is the editor's, and stays as it was.

const PLAYER = document.documentElement.hasAttribute('data-player');   // the bridge marks the page it serves
const player = { show: '', preset: null, fallback: null, done: null };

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
  } else if (m.op === 'play') { Object.assign(player, { preset: m.preset, fallback: m.fallback, seq: m.seq }); playerPlay(m.seq); }
}
// Every 5 seconds: what the bridge can't see, and the output asked for again (another window may have had it)
function playerReport() {
  if (!bridge.connected) return;
  bridgeSend({ t: 'output', on: true });
  const used = new Set(project.zones.flatMap(z => z.layers.map(L => L.src)));
  const media = project.sources.filter(s => used.has(s.id) && (s.kind === 'image' || s.kind === 'video') && !s.builtin && !mediaEls.get(s.id) && (!s.media || s._mediaGone === s.media)).map(s => s.name);
  bridgeSend({ t: 'player', op: 'report', media, gpu: mixer.ok });
}

/* ---------- the window ---------- */
function initPlayer() {
  const root = h('main', { id: 'playerView' });
  document.body.append(root);
  statusView(root);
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
