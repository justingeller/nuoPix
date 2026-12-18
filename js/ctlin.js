// nouPix · js/ctlin.js
// OSC and DMX in: other programs (TouchOSC, QLab, Resolume, TouchDesigner…) and lighting desks drive nouPix as MIDI
// controllers do. The bridge listens (ControlIn in noupix.py) and passes what comes in; here each OSC address and each
// channel of the universe DMX comes in on becomes a control (osc:<address>, dmx:<universe>:<channel>), mapped, learnt,
// picked up and saved exactly as MIDI's (midi.js, ctlIn). OSC also has addresses of its own that need no learning
// (/noupix/…, oscCommand). Whether each is on, its port and its universe are this computer's (ui.oscOn…); only the main
// window listens.

/* ---------- state ---------- */
const ctlin = {
  osc: { on: false, port: 0, error: '', from: '' },
  dmx: { on: false, error: '', from: '', live: false },
  dmxVals: new Uint8Array(512),   // where every channel of the desk is
};
const OSC_PREFIX = '/noupix/';

// The bridge listens as this computer's settings say (on connecting, and on each change)
function ctlInConfigure() {
  if (REMOTE_CLIENT || !project) return;
  bridgeSend({ t: 'ctlin', osc: { on: !!ui.oscOn, port: ui.oscPort }, dmx: { on: !!ui.dmxInOn, proto: ui.dmxInProto, uni: ui.dmxInUni } });
}
function setCtlIn(patch) {
  Object.assign(ui, patch);
  ui.oscPort = clamp(Math.round(numOr(ui.oscPort, 8000)), 1, 65535);
  ui.dmxInUni = clamp(Math.round(numOr(ui.dmxInUni, 0)), 0, 32767);
  if (ui.dmxInProto !== 'sacn') ui.dmxInProto = 'artnet';
  savePrefs(); ctlInConfigure(); updateMidiUI();
}
// From the bridge: what listens and what came in
function ctlInMessage(m) {
  if (REMOTE_CLIENT || !project) return;
  if (m.t === 'ctlin') {
    if (isObj(m.osc)) Object.assign(ctlin.osc, m.osc);
    if (isObj(m.dmx)) Object.assign(ctlin.dmx, m.dmx);
    updateMidiUI();
  } else if (m.t === 'osc' && ui.oscOn) {
    ctlin.osc.from = m.from || ctlin.osc.from;
    for (const [addr, args] of Array.isArray(m.m) ? m.m : []) if (typeof addr === 'string') oscIn(addr, Array.isArray(args) ? args : [], m.from);
  } else if (m.t === 'dmxin' && ui.dmxInOn) dmxIn(m);
}

/* ---------- OSC ---------- */
// An OSC message's value, 0 to 1: its first number or true/false; none at all (QLab's network cues, a plain address
// sent) is a press. Numbers past 1 count as full: OSC apps send 0 to 1.
function oscValue(args) {
  const a = args.find(x => typeof x === 'number' || typeof x === 'boolean');
  return a === undefined ? null : typeof a === 'boolean' ? (a ? 1 : 0) : clamp(Math.round(a * 1e4) / 1e4, 0, 1);   // floats come as 32 bits: 0.3, not 0.30000001
}
const oscArgsText = args => args.map(a => (typeof a === 'number' ? String(+a.toFixed(3)) : typeof a === 'string' ? `"${a}"` : String(a))).join(' ');
function oscIn(addr, args, from) {
  const entry = { time: (performance.now() - midi.t0) / 1000, port: 'OSC', key: 'osc:' + addr, val: oscArgsText(args) || '·', to: [], note: '',
    text: addr, from };
  if (addr.toLowerCase().startsWith(OSC_PREFIX)) {
    const r = oscCommand(addr.slice(OSC_PREFIX.length).split('/').filter(Boolean).map(s => { try { return decodeURIComponent(s); } catch (e) { return s; } }), args);
    entry.to = r.did ? [r.did] : []; entry.note = r.error || '';
    midiLog(entry);
    return;
  }
  if (!OSC_KEY.test(entry.key)) { entry.note = 'not an address nouPix takes'; midiLog(entry); return; }
  const v = oscValue(args);
  if (v === null) {   // a press with no value: pressed and let go at once
    ctlIn(entry.key, 1, 'cc', entry, false);
    const w = project.midi.maps.filter(x => x.key === entry.key);
    for (const x of w) midiApply(x, 0, 'cc');
    const c = midi.controls.get(entry.key); if (c) c.last = 0;
    return;
  }
  ctlIn(entry.key, v, 'cc', entry, v > 0 && v < 1);
}

// The addresses that need no learning, after /noupix/:
//   master 0.8 · blackout [1|0] (none: on or off in turn) · xfade 0.5 · tap
//   zone/<zone>/level 0.8 · zone/<zone>/scene <scene> (or zone/<zone>/scene/<scene>) · zone/<zone>/next · zone/<zone>/stop
//   zone/<zone>/playlist/<playlist> [1|0] · zone/<zone>/playlist/<playlist>/next
//   group/<group>/level 0.8 · cue/<list>/go · cue/<list>/back · cue/<list>/stop · timeline/<timeline>/play · …/stop
//   macro/<macro> 0.5 (All zones': speed, intensity, saturation…)
// A zone, scene, list… by its name (any case), its id, or its number from 1 as the interface lists them. A trigger plays
// on a press: a message whose value is 0 or false (a button let go) does nothing.
function oscCommand(p, args) {
  const v = oscValue(args), arg = args.find(x => typeof x === 'string' || typeof x === 'number');
  const press = v === null || v > 0, no = error => ({ error }), ok = did => ({ did });
  const fader = (t, name) => {
    if (v === null) return no(`${name} takes a value from 0 to 1.`);
    const T = midiTarget(t); if (!T) return no('Gone.');
    T.set(v); return ok(`${T.label} ${pct(v)}`);
  };
  const trigger = t => { const T = midiTarget(t); if (!T) return no('Gone.'); if (press) T.set(1); return ok(T.label); };
  const pick = (list, x) => {
    if (x == null || x === '') return null;
    const s = String(x).trim(), low = s.toLowerCase();
    return list.find(o => o.id === s) || list.find(o => String(o.name).trim().toLowerCase() === low)
      || (/^\d+$/.test(s) && +s >= 1 ? list[+s - 1] : null) || null;
  };
  const [what, a, b, c] = p, w = (what || '').toLowerCase();
  if (w === 'master') return fader('master', 'Master');
  if (w === 'xfade' || w === 'xf') return fader('xf', 'The X-Fader');
  if (w === 'tap') return trigger('tap');
  if (w === 'blackout') {
    if (v === null) toggleBlackout(); else if (!!v !== ui.blackout) toggleBlackout();
    return ok(ui.blackout ? 'Blackout on' : 'Blackout off');
  }
  if (w === 'macro') {
    const d = MACROS.find(x => x.id.toLowerCase() === String(a || '').toLowerCase() || x.label.toLowerCase() === String(a || '').toLowerCase());
    if (!d || d.kind === 'color') return no(a ? `No macro called ${a} that takes a value.` : 'Give a macro.');
    return fader(macroTarget(d.id), d.label);
  }
  if (w === 'group') {
    const g = pick(project.groups.map(x => ({ id: x.id, name: groupName(x) })), a);
    if (!g) return no(a ? `No group called ${a}.` : 'Give a group.');
    return fader('gr:' + g.id, groupName(groupById(g.id)));
  }
  if (w === 'cue' || w === 'cuelist') {
    const L = pick(project.cueLists, a);
    if (!L) return no(a ? `No cue list called ${a}.` : 'Give a cue list.');
    const d = (b || 'go').toLowerCase();
    if (!press) return ok('');
    if (d === 'go') { cueTileGo(L); return ok(L.name + ' · GO'); }
    if (d === 'back') { cueBack(L); return ok(L.name + ' · Back'); }
    if (d === 'stop') { cueStop(L); return ok(L.name + ' · Stop'); }
    return no(`A cue list does go, back or stop, not ${b}.`);
  }
  if (w === 'timeline') {
    const T = pick(project.timelines, a);
    if (!T) return no(a ? `No timeline called ${a}.` : 'Give a timeline.');
    const d = (b || 'play').toLowerCase();
    if (!press) return ok('');
    if (d === 'play') { tlTilePlay(T); return ok(T.name + ' · play'); }
    if (d === 'stop') { if (tl.id === T.id) tlStop(); return ok(T.name + ' · stop'); }
    if (d === 'pause') { if (tl.id === T.id) tlPause(); return ok(T.name + ' · pause'); }
    return no(`A timeline does play, pause or stop, not ${b}.`);
  }
  if (w === 'zone') {
    // zones as the Scenes panel lists them, top first
    const z = pick(project.zones.slice().reverse(), a);
    if (!z) return no(a ? `No zone called ${a}.` : 'Give a zone.');
    const d = (b || '').toLowerCase();
    if (d === 'level' || d === 'opacity') return fader('z:' + z.id, z.name + ' level');
    if (d === 'next') return trigger('nx:' + z.id);
    if (d === 'stop') { if (press) stopZone(z); return ok(z.name + ' · stop'); }
    if (d === 'scene') {
      const sc = pick(z.scenes, c != null ? c : arg);
      if (!sc) return no(`${z.name} has no scene ${c != null ? c : arg != null ? arg : ''}.`.replace(' .', '.'));
      if (press || c == null) goScene(z, sc);
      return ok(`${z.name} · ${sc.name}`);
    }
    if (d === 'playlist') {
      const pl = pick(z.playlists, c);
      if (!pl) return no(c ? `${z.name} has no playlist called ${c}.` : 'Give a playlist.');
      const e = (p[4] || '').toLowerCase();
      if (e === 'next') return trigger(`pn:${z.id}:${pl.id}`);
      if (e === 'stop') { if (press) playlistDo(z, pl, 'stop'); return ok(pl.name + ' · stop'); }
      if (!pl.steps.length) return no(`${pl.name} has no steps.`);
      const on = v === null ? !(playingList(z) === pl && z._play.on) : v > 0;
      playlistDo(z, pl, on ? 'start' : 'pause');
      return ok(`${z.name} · ${pl.name} ${on ? 'plays' : 'paused'}`);
    }
    return no(`A zone does level, scene, next, stop or playlist, not ${b || 'nothing'}.`);
  }
  return no(`Nothing called ${what || ''} after ${OSC_PREFIX}: see Addresses… in the Control window.`);
}
// Every fixed address of this project, for the help: [address, what it does]
function oscAddresses() {
  const enc = s => encodeURIComponent(String(s));
  const out = [[OSC_PREFIX + 'master 0.8', 'Master, 0 to 1'], [OSC_PREFIX + 'blackout 1', 'Blackout on (0 off; nothing: in turn)'],
    [OSC_PREFIX + 'xfade 0.5', 'The X-Fader'], [OSC_PREFIX + 'tap', 'Tap tempo']];
  for (const z of project.zones.slice().reverse()) {
    const zn = enc(z.name);
    out.push([`${OSC_PREFIX}zone/${zn}/level 1`, `${z.name}: its level`], [`${OSC_PREFIX}zone/${zn}/scene 1`, `${z.name}: its first scene (or its name)`],
      [`${OSC_PREFIX}zone/${zn}/next`, `${z.name}: the next scene`], [`${OSC_PREFIX}zone/${zn}/stop`, `${z.name}: stop`]);
    for (const pl of z.playlists) out.push([`${OSC_PREFIX}zone/${zn}/playlist/${enc(pl.name)}/next`, `${z.name}: ${pl.name}, the next step (or starts it)`]);
  }
  for (const L of project.cueLists) out.push([`${OSC_PREFIX}cue/${enc(L.name)}/go`, `${L.name}: GO (or /back, /stop)`]);
  for (const T of project.timelines) out.push([`${OSC_PREFIX}timeline/${enc(T.name)}/play`, `${T.name}: play from the start (or /pause, /stop)`]);
  return out;
}

/* ---------- DMX in ---------- */
// The channels that changed on the desk's universe. A channel mapped to something moves it; while learning, the one that
// moved most is the one learnt. The others are only kept, so the monitor and learning know where they are. The first
// packet ('all') gives where everything is: nothing moves for it.
function dmxIn(m) {
  const uni = numOr(m.uni, ui.dmxInUni);
  if (m.from !== MIDI_VIRTUAL) { ctlin.dmx.from = m.from || ctlin.dmx.from; ctlin.dmx.live = true; }   // the virtual controller is no desk
  if (Array.isArray(m.all)) {
    m.all.slice(0, 512).forEach((v, i) => { ctlin.dmxVals[i] = clamp(v | 0, 0, 255); });
    // every mapping on this universe starts from where its channel is: nothing plays for the desk connecting
    for (const w of project.midi.maps) { const k = midiKeyParts(w.key); if (k && k.proto === 'dmx' && k.uni === uni) ctlPrime(w, ctlin.dmxVals[k.num - 1] / 255); }
    updateMidiUI(); return;
  }
  const ch = (Array.isArray(m.ch) ? m.ch : []).filter(x => Array.isArray(x) && x[0] >= 1 && x[0] <= 512);
  if (!ch.length) return;
  let most = null, moved = 0;
  const loose = [];
  for (const [n, v0] of ch) {
    const v = clamp(v0 | 0, 0, 255), was = ctlin.dmxVals[n - 1], d = Math.abs(v - was);
    ctlin.dmxVals[n - 1] = v;
    const key = `dmx:${uni}:${n}`, mapped = project.midi.maps.some(w => w.key === key);
    // a mapping made since the desk connected starts from where the channel was
    for (const w of project.midi.maps) if (w.key === key && w._down === undefined && w._sv === undefined) ctlPrime(w, was / 255);
    if (midi.learn.on) { if (v > 0 && d >= moved) { moved = d; most = [key, n, v]; } else if (!mapped) loose.push(n); }
    if (mapped && !(midi.learn.on && most && most[0] === key)) dmxControl(key, n, v);
    else if (!mapped && !midi.learn.on) loose.push(n);
  }
  if (most) dmxControl(most[0], most[1], most[2]);
  if (loose.length && !most && !ch.some(([n]) => project.midi.maps.some(w => w.key === `dmx:${uni}:${n}`))) {
    midiLog({ time: (performance.now() - midi.t0) / 1000, port: CTL_PORTS.dmx, key: '', val: '', to: [], note: 'not mapped',
      text: loose.length === 1 ? `DMX ch ${loose[0]}` : `DMX ${loose.length} channels` });
  }
}
function dmxControl(key, n, v) {
  const entry = { time: (performance.now() - midi.t0) / 1000, port: CTL_PORTS.dmx, key, val: v, to: [], note: '', text: `DMX ch ${n}` };
  ctlIn(key, v / 255, 'cc', entry, v > 0 && v < 255);
}
