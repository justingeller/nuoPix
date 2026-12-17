// nouPix · js/remote.js
// Remote control: other devices on the network use this project through the main window. The main window (the host)
// keeps the project and sends Art-Net; devices log in as programmer, operator or remote (phones), send it changes,
// and get the project back. This page is either the host or, opened from a device at /app, a client.

/* ---------- state ---------- */
const REMOTE_PORT = 8090;
const REMOTE_CLIENT = /^\/app\/?$/.test(location.pathname);   // this page was opened from another device
const remote = {
  role: null,        // as a client: 'programmer' or 'operator'
  token: null, cid: null, hostOn: false, loaded: false, applying: false, bye: '',
  // as the host: what the user set (kept in this browser) and what the bridge reports
  cfg: { on: false, port: REMOTE_PORT, password: '', http: false },   // http: HTTP triggers answered
  status: null,      // { on, port, urls, error, clients, hasPassword }
  clients: new Map(),   // cid -> { role, addr }
  acks: {},             // cid -> the number of the last project change from that device that was applied here
  seq: 0,               // as a client: the number of the last project change sent
};
// The operator sees the mapping but cannot change it: fixtures, patch, controllers, zone areas, settings
const mappingLocked = () => remote.role === 'operator';
function remoteLoadCfg() {
  const c = store.get('noupix.remote', {});
  remote.cfg = { on: !!(c && c.on), port: clamp(Math.round(numOr(c && c.port, REMOTE_PORT)), 1024, 65535), password: typeof (c && c.password) === 'string' ? c.password : '', http: !!(c && c.http) };
}
function remoteSaveCfg() { store.set('noupix.remote', remote.cfg); }

/* ---------- the host ---------- */
// Switches remote control on or off (or changes its port or password) on the bridge
function remoteConfigure() {
  remoteSaveCfg();
  if (bridge.connected) bridgeSend(Object.assign({ t: 'remote' }, remote.cfg));
  updateRemoteUI();
}
// The bridge (re)connected: it says whether remote control is on; switch it on if it was on when this window closed
function remoteHello(st) {
  remote.status = st || null;
  if (remote.cfg.on) remoteConfigure(); else updateRemoteUI();
}
// Messages from the bridge about remote control, on the host
function remoteHostMessage(m) {
  if (m.t === 'remote') {
    remote.status = m;
    remote.clients = new Map((m.clients || []).map(c => [c.cid, c]));
    if (m.error) toast('Remote control: ' + m.error, 'err');
    updateRemoteUI();
  } else if (m.t === 'rjoin') {
    remote.clients.set(m.cid, { cid: m.cid, role: m.role, addr: m.addr });
    remoteWelcome(m.cid, m.role);
    updateRemoteUI();
  } else if (m.t === 'rleave') {
    remote.clients.delete(m.cid); delete remote.acks[m.cid];
    updateRemoteUI();
  } else if (m.t === 'rmsg') { remoteFromDevice(m.cid, m.role, m.m); return true; }
  else if (m.t === 'rhttp') { const r = httpTrigger(m.path); bridgeSend({ t: 'rhttp', id: m.id, status: r.status, body: r.body }); return true; }
  else return false;
  if (ui.rightTab === 'settings' && !document.activeElement.closest?.('#rightBody')) renderRight();   // its address and devices
  return true;
}
const remoteSend = (to, roles, m) => bridgeSend({ t: 'rout', to, roles, m });
const FULL_ROLES = ['programmer', 'operator'];
const PLAYLIST_DO = ['toggle', 'start', 'play', 'pause', 'resume', 'next', 'prev', 'stop'];   // every role may play the playlists
const hasClients = roles => [...remote.clients.values()].some(c => roles.includes(c.role));
// What every device shows besides the project: the master level, blackout, and where the playlists are, which live
// outside the project
const remoteLive = () => ({ t: 'live', master: project.settings.master, blackout: ui.blackout, output: ui.outputOn, play: playState(), macros: project.macros,
  zoneMacros: Object.fromEntries(project.zones.map(z => [z.id, z.macros])) });
// What the phones show: each zone (top first) with its scenes, the scene playing, its level, its content, its
// playlists and the one playing
function remoteState() {
  const name = id => { const s = srcById(id); return s ? s.name : null; };
  return { t: 'state', name: project.name, master: project.settings.master, blackout: ui.blackout,
    // the X-Fader, when the Remote page is to show it: on or off, its zones (those it will take when off) and where it is
    xfade: project.xfade.phone && project.zones.length > 1 ? xfForPhone() : null,
    zones: project.zones.slice().reverse().map(z => ({ id: z.id, name: z.name, tag: z.tag, opacity: z.opacity, xf: xfDriven(z), scene: z.scene,
      scenes: z.scenes.map(sc => ({ id: sc.id, name: sc.name, tag: sc.tag || '', fade: sc.fade })),
      content: z.layers.filter(L => L.on && L.src && name(L.src)).map(L => name(L.src)),
      touch: zoneTouches(z),   // it plays something that follows a finger: the page offers Interact
      paint: zonePaints(z) ? { aspect: Math.max(1, z.w) / Math.max(1, z.h) } : null,   // it plays Paint: the pad to paint on
      playlists: z.playlists.map(pl => ({ id: pl.id, name: pl.name, length: playlistLength(pl), steps: pl.steps.length })),
      play: playForPhone(z) })) };
}
function xfForPhone() {
  const X = project.xfade, zs = project.zones, a = zoneById(X.a) || zs.find(z => z.id !== X.b), b = zoneById(X.b) && X.b !== a.id ? zoneById(X.b) : zs.find(z => z !== a);
  return { on: !!xfZones(), a: a.name, b: b.name, x: X.x };
}
function remoteWelcome(cid, role) {
  if (FULL_ROLES.includes(role)) remoteSend(cid, null, { t: 'project', data: serialize(false), live: remoteLive(), acks: remote.acks });
  else { remoteSend(cid, null, remoteState()); remoteSend(cid, null, remoteShots()); }
}
// The scenes' snapshots for the phones' buttons: apart from the state, and only when they change (the state goes out
// on every change, many a second while a level moves)
function remoteShots() {
  const shots = {};
  for (const z of project.zones) for (const sc of z.scenes) if (sc.thumb) shots[sc.id] = sc.thumb;
  return { t: 'shots', shots };
}
const remoteShotsKey = () => project.zones.map(z => z.scenes.map(sc => sc.id + ':' + (sc.thumb ? sc.thumb.length + sc.thumb.slice(-12) : '')).join()).join('|');
// After every change on the host: the project to the programmers and operators, the state to the phones.
// Several changes in a row go out once, a moment after the first.
let remoteTimer = null, remoteLast = '';
function remoteChanged() {
  if (REMOTE_CLIENT) return remoteClientChanged();
  if (!remote.clients.size || remoteTimer) return;
  remoteTimer = setTimeout(() => {
    remoteTimer = null;
    if (!bridge.connected) return;
    if (hasClients(FULL_ROLES)) {
      const data = serialize(false), key = data + JSON.stringify(remote.acks);
      if (key !== remoteLast) { remoteLast = key; remoteSend(null, FULL_ROLES, { t: 'project', data, acks: remote.acks }); }
    }
    if (hasClients(['remote'])) {
      remoteSend(null, ['remote'], remoteState());
      const k = remoteShotsKey();
      if (k !== remote.shotsKey) { remote.shotsKey = k; remoteSend(null, ['remote'], remoteShots()); }
    }
  }, 80);
}
function remoteLiveChanged() {
  if (REMOTE_CLIENT || !remote.clients.size || !bridge.connected) return;
  remoteSend(null, FULL_ROLES, remoteLive());
  remoteChanged();
}
// A change from a device. What it may change depends on its role, which the bridge gives (not the device).
function remoteFromDevice(cid, role, m) {
  if (!isObj(m)) return;
  const z = typeof m.zone === 'string' ? zoneById(m.zone) : null;
  if (m.op === 'scene' && z) {
    const sc = z.scenes.find(s => s.id === m.scene);
    if (sc) goScene(z, sc, !!m.cut);
  } else if (m.op === 'stop' && z && role !== 'http') {
    stopZone(z);
  } else if (m.op === 'playlist' && z && PLAYLIST_DO.includes(m.do)) {
    const pl = z.playlists.find(p => String(p.id) === String(m.list)) || null;
    if (pl || !['toggle', 'start', 'play'].includes(m.do)) playlistDo(z, pl, m.do, clamp(Math.round(numOr(m.i, 0)), 0, 1e6));
  } else if (m.op === 'opacity' && z && isFinite(m.value)) {
    setZoneOpacity(z, clamp(+m.value, 0, 1));
    remoteChanged(); commitSoft();
  } else if (m.op === 'touch' && z && role !== 'http' && Array.isArray(m.pts)) {   // a finger on a pad: every device
    touchInput(z.id, m.pts, cid);
  } else if (m.op === 'paint' && z && role !== 'http') {   // strokes or a clear from a Paint pad: every device
    paintInput(z.id, m, cid);
  } else if (m.op === 'map' && z && role !== 'http') {   // a pad opening: where the zone's fixtures are, to draw on it
    remoteSend(cid, null, { t: 'map', zone: z.id, pts: touchMap(z) });
  } else if (m.op === 'xfade' && isFinite(m.value) && (role !== 'remote' || project.xfade.phone)) {   // the Remote page only when it shows it
    setXfade(+m.value);
    remoteChanged(); commitSoft();
  } else if (m.op === 'master' && role !== 'remote' && isFinite(m.value)) {
    project.settings.master = clamp(+m.value, 0, 1);
    $('#master').value = project.settings.master; $('#masterVal').textContent = pct(project.settings.master);
    saveSoon(); remoteLiveChanged();
  } else if (m.op === 'blackout' && role !== 'remote') {
    if (!!m.on !== ui.blackout) toggleBlackout();
  } else if (m.op === 'macro' && role !== 'remote' && typeof m.id === 'string' && macroDef(m.id) && isObj(m.patch) && (m.zone == null || zoneById(m.zone))) {
    setMacro(m.id, m.patch, m.zone || '');
  } else if (m.op === 'project' && typeof m.data === 'string' && FULL_ROLES.includes(role)) {
    if (isFinite(m.seq)) remote.acks[cid] = Math.max(remote.acks[cid] || 0, +m.seq);   // that device's change is in from now on
    let data = m.data;
    try { data = role === 'operator' ? contentOf(data) : keepLocal(data); } catch (e) { return; }
    if (data === serialize(false)) { remoteWelcome(cid, role); return; }   // nothing new: just put that device right
    try { restore(data); } catch (e) { report('a change from a remote device', e); remoteWelcome(cid, role); return; }
    pushHistory(); remoteChanged();   // the others get it, and that device hears its change is in
  }
}
/* ---------- HTTP triggers ---------- */
// While remote control and its HTTP triggers are on, show control software, a Stream Deck or a script on the network
// plays scenes and sets levels with a plain GET on the remote control's address:
//   /trigger/scene/<zone>/<scene>[/cut]   /trigger/level/<zone>/<0–100>   /trigger/master/<0–100>
//   /trigger/blackout/on|off|toggle       /trigger (the list, in JSON)
// Zones and scenes go by name (any case) or id. Each is carried out as a device's message is (remoteFromDevice, as the
// role 'http': what an operator may play, never the project), and answered in JSON.
const byNameOrId = (list, key) => list.find(x => x.id === key) || list.find(x => String(x.name).trim().toLowerCase() === key.trim().toLowerCase());
const percentOf = s => (/^\d+(\.\d+)?%?$/.test(s) ? clamp(parseFloat(s), 0, 100) / 100 : NaN);
function httpTrigger(url) {
  let parts;
  try { parts = new URL(url, 'http://x').pathname.split('/').filter(Boolean).map(decodeURIComponent); } catch (e) { return { status: 400, body: { error: 'Not a trigger address.' } }; }
  const [, what, a, b, c] = parts, ok = did => ({ status: 200, body: { ok: true, did } }), no = (status, error) => ({ status, body: { error } });
  if (!what) return { status: 200, body: { triggers: httpTriggers().map(t => ({ path: t.path, does: t.does })) } };
  const run = m => remoteFromDevice(0, 'http', m);
  if (what === 'master') {
    const v = percentOf(a || '');
    if (!isFinite(v)) return no(400, 'Give the master level from 0 to 100: /trigger/master/50');
    run({ op: 'master', value: v });
    return ok(`Master ${pct(v)}`);
  }
  if (what === 'blackout') {
    const on = a === 'on' ? true : a === 'off' ? false : a === 'toggle' ? !ui.blackout : null;
    if (on === null) return no(400, 'Blackout on, off or toggle: /trigger/blackout/on');
    run({ op: 'blackout', on });
    return ok(on ? 'Blackout on' : 'Blackout off');
  }
  if (what !== 'scene' && what !== 'level') return no(404, `No trigger called ${what}. GET /trigger lists them.`);
  const z = a ? byNameOrId(project.zones, a) : null;
  if (!z) return no(404, a ? `No zone called ${a}.` : 'Give a zone.');
  if (what === 'level') {
    const v = percentOf(b || '');
    if (!isFinite(v)) return no(400, `Give ${z.name}'s level from 0 to 100: /trigger/level/${encodeURIComponent(z.name)}/50`);
    run({ op: 'opacity', zone: z.id, value: v });
    return ok(`${z.name} level ${pct(v)}`);
  }
  const sc = b ? byNameOrId(z.scenes, b) : null;
  if (!sc) return no(404, b ? `${z.name} has no scene called ${b}.` : 'Give a scene.');
  run({ op: 'scene', zone: z.id, scene: sc.id, cut: c === 'cut' });
  return ok(`${z.name} · ${sc.name}` + (c === 'cut' ? ' (cut)' : ''));
}
// Every trigger of this project, with what it does: by name, or by id where two have the same name
function httpTriggers() {
  const key = (x, list) => encodeURIComponent(list.filter(y => String(y.name).trim().toLowerCase() === String(x.name).trim().toLowerCase()).length > 1 || !String(x.name).trim() ? x.id : x.name);
  const out = [{ path: '/trigger/master/100', does: 'Master to 100 % (any level from 0 to 100)' },
    { path: '/trigger/blackout/toggle', does: 'Blackout on or off (or /on, /off)' }];
  for (const z of project.zones.slice().reverse()) {   // top first, as the Scenes panel shows them
    const zk = key(z, project.zones);
    out.push({ path: `/trigger/level/${zk}/100`, does: `${z.name}: level to 100 % (any level from 0 to 100)`, zone: z.name });
    for (const sc of z.scenes) out.push({ path: `/trigger/scene/${zk}/${key(sc, z.scenes)}`, does: `${z.name}: play ${sc.name}` + (sc.fade > 0 ? ` (fade ${fmtV(sc.fade)} s; add /cut to cut)` : ''), zone: z.name });
  }
  return out;
}
// Where this window finds its Art-Net bridge stays this window's own, whatever a device sends
function keepLocal(data) {
  const d = JSON.parse(data);
  if (!isObj(d)) throw new Error('not a project');
  if (isObj(d.settings)) d.settings.bridgeUrl = project.settings.bridgeUrl;
  return JSON.stringify(d);
}
// From an operator's project, only the content goes in: each zone's layers, scenes, scene playing, level and
// playlists, the crossfader, and the shaders. Everything else (fixtures, groups, patch, controllers, zone areas and names, settings,
// files) stays.
function contentOf(data) {
  const d = JSON.parse(data), p = JSON.parse(serialize(false));
  if (!isObj(d)) throw new Error('not a project');
  const theirs = new Map((Array.isArray(d.zones) ? d.zones : []).filter(isObj).map(z => [z.id, z]));
  for (const z of p.zones) {
    const o = theirs.get(z.id);
    if (!o) continue;
    for (const k of ['layers', 'scenes', 'scene', 'opacity', 'playlists']) if (k in o) z[k] = o[k];
  }
  if (isObj(d.xfade)) p.xfade = d.xfade;
  const shaders = (Array.isArray(d.sources) ? d.sources : []).filter(s => isObj(s) && !s.builtin && s.kind === 'isf');
  p.sources = p.sources.filter(s => s.builtin || s.kind !== 'isf').concat(shaders);
  return JSON.stringify(p);
}

/* ---------- a client (this page opened from another device) ---------- */
function connectRemote() {
  clearTimeout(bridge.retry);
  remote.token = sessionStorage.getItem('olm.remote.token');
  if (!remote.token) { location.replace('/'); return; }
  const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/rws?token=${encodeURIComponent(remote.token)}`);
  bridge.ws = ws; bridge.state = 'connecting';
  ws.onopen = () => { bridge.connected = true; bridge.state = 'ok'; };
  ws.onmessage = ev => {
    let m; try { m = JSON.parse(ev.data); } catch (e) { return; }
    if (m.t === 'hello') {
      remote.role = m.role; remote.cid = m.cid; remote.hostOn = m.host; showVersion(m.version);
      document.body.classList.toggle('ro-map', mappingLocked());
      remoteOverlay(); updateRemoteUI();
    } else if (m.t === 'denied') { sessionStorage.removeItem('olm.remote.token'); location.replace('/'); }
    else if (m.t === 'bye') { remote.bye = m.reason || 'Disconnected.'; remoteOverlay(); }
    else if (m.t === 'host') { remote.hostOn = m.on; remoteOverlay(); updateRemoteUI(); }
    else if (m.t === 'project') { remote.hostOn = true; remoteApply(m.data, m.acks && m.acks[remote.cid]); if (m.live) remoteApplyLive(m.live); remoteOverlay(); }
    else if (m.t === 'live') remoteApplyLive(m);
  };
  ws.onclose = () => {
    bridge.connected = false; bridge.ws = null; bridge.state = 'connecting';
    updateRemoteUI();
    if (!remote.bye) { remote.hostOn = false; remoteOverlay(); bridge.retry = setTimeout(connectRemote, 2000); }
  };
}
// The project from the host replaces this one; selection and view stay, and it is one step of undo here.
// A copy made before the host had this device's last change (ack is the number of the last one it had) is a step
// behind: it is skipped, a newer one follows. While the user drags or types, the newest copy waits until that is over,
// so nothing jumps under the pointer.
let remoteDown = false, remoteHeld = null, remoteHeldTimer = null;
function remoteApply(data, ack) {
  if (remote.loaded && (ack || 0) < remote.seq) return;
  remoteHeld = { data, ack };
  clearTimeout(remoteHeldTimer);
  const busy = remote.loaded && (remoteDown || remoteOut || typingIn(document.activeElement));
  if (busy) { remoteHeldTimer = setTimeout(() => { const h = remoteHeld; if (h) remoteApply(h.data, h.ack); }, 200); return; }
  remoteHeld = null;
  if (remote.loaded && data === serialize(false)) return;
  remote.applying = true;
  try {
    if (!remote.loaded) { loadProject(JSON.parse(data)); remote.loaded = true; }
    else { restore(data); pushHistory(); }
  } finally { remote.applying = false; }
  redrawStage();
}
if (REMOTE_CLIENT) {
  addEventListener('pointerdown', () => { remoteDown = true; }, true);
  addEventListener('pointerup', () => { remoteDown = false; }, true);
  addEventListener('pointercancel', () => { remoteDown = false; }, true);
  // sliders and fields reach the host while they move, not only when let go
  addEventListener('input', () => remoteClientChanged(), true);
}
function remoteApplyLive(m) {
  if (isObj(m.play)) applyPlayState(m.play);
  if (isFinite(m.master)) { project.settings.master = m.master; $('#master').value = m.master; $('#masterVal').textContent = pct(m.master); }
  if (!!m.blackout !== ui.blackout) { ui.blackout = !!m.blackout; $('#btnBlackout').classList.toggle('on', ui.blackout); $('#btnBlackout').setAttribute('aria-pressed', ui.blackout); }
  if (isObj(m.macros)) { project.macros = fixMacros(m.macros); updateMacrosUI(); }
  if (isObj(m.zoneMacros)) { for (const z of project.zones) if (isObj(m.zoneMacros[z.id])) z.macros = fixMacros(m.zoneMacros[z.id]); updateMacrosUI(); }
}
// A change made here goes to the host: at most about ten times a second while it goes on, and once at the end
let remoteOut = null;
function remoteClientChanged() {
  if (remote.applying || !remote.loaded || remoteOut) return;
  remoteOut = setTimeout(() => { remoteOut = null; remoteOp({ op: 'project', data: serialize(false), seq: ++remote.seq }); }, 80);
}
function remoteOp(m) { if (bridge.connected && bridge.ws && bridge.ws.readyState === 1) bridge.ws.send(JSON.stringify(m)); }
function remoteLogout() { sessionStorage.removeItem('olm.remote.token'); location.replace('/'); }
