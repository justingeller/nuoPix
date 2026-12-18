// nouPix · js/midi.js
// MIDI in: the faders, knobs, buttons and pads of MIDI controllers drive the master, blackout, the crossfader, the zones' levels,
// their scenes and their playlists, the macros, and the controls of the effects. The mappings are part of the project
// (project.midi.maps, see newMidiMap); whether MIDI is on and which ports are switched off belong to this computer
// (ui.midiOn, ui.midiOff). Learn: move a control, then touch what it should move, or the other way round. Only the
// main window listens: a device on the network (REMOTE_CLIENT) doesn't.

/* ---------- state ---------- */
// status: 'off' (not asked for), 'asking', 'none' (no Web MIDI in this browser), 'blocked' (refused), 'ok'
const midi = {
  status: 'off', access: null,
  ports: [],               // the inputs there are now: { name, state }
  controls: new Map(),     // every control moved: key -> { last: 0–1, t, range: whether it sent a value between the ends }
  learn: { on: false, target: null, pending: null },
  log: [],                 // the monitor: the latest messages first
  learnt: null,            // the control learnt last
  t0: performance.now(),
};
// A control's key in parts. MIDI's: its port, channel, cc or note and number; OSC's and DMX in's have a port of their own
// (the protocol's name, so they list together), OSC its address, DMX its universe and channel (num).
const CTL_PORTS = { osc: 'OSC', dmx: 'DMX in' };
function midiKeyParts(key) {
  let m = MIDI_KEY.exec(key);
  if (m) return { proto: 'midi', port: m[1], ch: +m[2], type: m[3], num: +m[4] };
  if ((m = OSC_KEY.exec(key))) return { proto: 'osc', port: CTL_PORTS.osc, ch: 0, type: 'osc', num: 0, addr: m[1] };
  if ((m = DMX_KEY.exec(key))) return { proto: 'dmx', port: CTL_PORTS.dmx, ch: 0, type: 'dmx', num: +m[2], uni: +m[1] };
  return null;
}
const midiKeyLabel = key => {
  const k = midiKeyParts(key);
  return !k ? '?' : k.proto === 'osc' ? k.addr : k.proto === 'dmx' ? `Ch ${k.num}` : `${k.type === 'cc' ? 'CC' : 'Note'} ${k.num}`;
};
const midiKeyFull = key => {
  const k = midiKeyParts(key);
  return !k ? '?' : k.proto === 'osc' ? 'OSC ' + k.addr : k.proto === 'dmx' ? `DMX ${dmxUniLabel(k.uni)} · ch ${k.num}` : `${midiKeyLabel(key)} · ch${k.ch}`;
};
// A short tag for what a control drives (the yellow tags in the interface): OSC's last part of its address
const midiKeyTag = key => { const k = midiKeyParts(key); return !k ? '?' : k.proto === 'osc' ? 'OSC' : k.proto === 'dmx' ? 'DMX ' + k.num : midiKeyLabel(key); };
// The universe DMX comes in on, as the desk counts it: sACN's one higher
const dmxUniLabel = u => (ui.dmxInProto === 'sacn' ? 'U' + (u + 1) : 'U' + u);
// The virtual controller (on screen, in the MIDI window) is a port too, there while it is shown
const MIDI_VIRTUAL = 'Virtual controller';
const midiPortLive = name => (name === MIDI_VIRTUAL ? !!(ui.midiOn && ui.midiVc) : midi.ports.some(p => p.name === name && p.state !== 'disconnected'));
const midiPortOn = name => !(ui.midiOff || []).includes(name);

/* ---------- targets ---------- */
// What a mapping drives, from its target: a fader (0 to 1), a toggle (on or off) or a trigger (a press does it).
// Null when it is gone: a zone, scene or playlist deleted. m:<macro> is a macro of All zones, mz:<zone>:<macro> a
// zone's own (.0 to .2: the parts of a colour, as its mode has them); p:<source>:<control> a control of an effect.
const SHOW_NAMES = { cues: 'Cue lists', tl: 'Timelines' };
function midiTarget(t) {
  if (t.startsWith('p:')) return effectTarget(t);
  const mt = macroTargetOf(t);
  if (mt) {
    const { zone, id, i } = mt, d = macroDef(id), z = zone ? zoneById(zone) : null;
    if (!d || (zone && !z) || (d.kind === 'color') !== (i != null)) return null;
    const M = () => macroScopeSet(zone), pre = z ? z.name + ' · ' : '';
    if (i == null) return { kind: 'fader', label: pre + d.label, get: () => M()[id].v / macroMax(d), set: x => setMacro(id, { v: x * macroMax(d) }, zone) };
    const part = MACRO_PARTS[M()[id].mode][+i];
    return part ? { kind: 'fader', label: `${pre}${d.label} · ${part[1]}`, get: () => macroPart(M()[id], +i), set: x => setMacroPart(id, +i, x, zone) } : null;
  }
  if (t === 'master') return { kind: 'fader', label: 'Master', get: () => project.settings.master, set: midiSetMaster };
  if (t === 'tap') return { kind: 'trigger', label: 'Tap tempo', get: () => 0, set: () => tempoTap() };
  if (t === 'blackout') return { kind: 'toggle', label: 'Blackout', get: () => (ui.blackout ? 1 : 0), set: v => { if (!!v !== ui.blackout) toggleBlackout(); } };
  // there whether the crossfader is on or off: a fader mapped to it stays mapped
  if (t === 'xf') return { kind: 'fader', label: 'X-Fader', get: () => project.xfade.x, set: v => { setXfade(v); remoteChanged(); commitSoft(); } };
  if (t.startsWith('gr:')) {   // a group's dimmer
    const g = groupById(t.slice(3));
    return g ? { kind: 'fader', label: groupName(g) + ' dimmer', get: () => groupLevel(g), set: v => { setGroupLevel(g, v); remoteChanged(); commitSoft(); } } : null;
  }
  // the Scenes panel's Cue lists and Timelines rows: their masters, a cue list's GO, a timeline played from the start
  if (t === 'vm:cues' || t === 'vm:tl') {
    const k = t.slice(3), name = SHOW_NAMES[k];
    return { kind: 'fader', label: name + ' master', get: () => clamp(numOr(project.masters[k], 1), 0, 1), set: v => { setRowMaster(k, v); commitSoft(); } };
  }
  if (t.startsWith('cl:')) {
    const L = cueListOf(t.slice(3));
    return L ? { kind: 'trigger', label: L.name + ' · GO', get: () => 0, set: () => cueTileGo(L) } : null;
  }
  // picked by value: a channel's value is the number of the cue (or, in a zone, of its scene or its playlist's step)
  if (t.startsWith('cv:')) {
    const L = cueListOf(t.slice(3));
    return L ? { kind: 'pick', label: L.name + ' · cue by value', get: () => 0, set: () => {}, count: () => L.cues.length,
      now: () => { const c = cueOf(L, cueState(L).cur); return c ? 'Cue ' + c.num : '—'; }, pick: i => { const c = L.cues[i - 1]; if (c) cueGo(L, c); } } : null;
  }
  if (t.startsWith('clb:')) {
    const L = cueListOf(t.slice(4));
    return L ? { kind: 'trigger', label: L.name + ' · Back', get: () => 0, set: () => cueBack(L) } : null;
  }
  if (t.startsWith('tlp:')) {
    const T = tlOf(t.slice(4));
    return T ? { kind: 'trigger', label: T.name + ' · play', get: () => (tl.id === T.id && tl.playing ? 1 : 0), set: () => tlTilePlay(T) } : null;
  }
  const [k, zid, id] = t.split(':'), z = zid ? zoneById(zid) : null;
  if (!z) return null;
  // on the X-Fader's zones, the most the zone reaches: the fader mixes within it
  if (k === 'z') return { kind: 'fader', label: z.name + ' level' + (xfDriven(z) ? ' (its most, on the X-Fader)' : ''), get: () => z.opacity,
    set: v => { setZoneOpacity(z, v); remoteChanged(); commitSoft(); } };
  if (k === 'sc') {
    const sc = z.scenes.find(s => s.id === id);
    return sc ? { kind: 'trigger', label: `${z.name} · ${sc.name}`, get: () => (z.scene === sc.id ? 1 : 0), set: () => goScene(z, sc), flash: () => zoneBack(z) } : null;
  }
  if (k === 'nx') return { kind: 'trigger', label: z.name + ' · next scene', get: () => 0, set: () => midiNextScene(z), flash: () => zoneBack(z) };
  if (k === 'sv') return { kind: 'pick', label: z.name + ' · scene by value', get: () => 0, set: () => {}, count: () => z.scenes.length,
    now: () => { const sc = z.scenes.find(s => s.id === z.scene); return sc ? sc.name : '—'; }, pick: i => { const sc = z.scenes[i - 1]; if (sc) goScene(z, sc); } };
  if (k === 'pv') {
    const pl = z.playlists.find(p => String(p.id) === id);
    return pl ? { kind: 'pick', label: `${z.name} · ${pl.name} · step by value`, get: () => 0, set: () => {}, count: () => pl.steps.length,
      now: () => (playingList(z) === pl && z._play ? 'Step ' + (z._play.i + 1) : '—'), pick: i => { if (pl.steps[i - 1]) playlistDo(z, pl, 'play', i - 1); } } : null;
  }
  // a playlist's next step; a press starts it when it doesn't play, so one button plays a show through
  if (k === 'pn') {
    const pl = z.playlists.find(p => String(p.id) === id);
    return pl ? { kind: 'trigger', label: `${z.name} · ${pl.name} · next step`, get: () => 0,
      set: () => { if (!pl.steps.length) return; playlistDo(z, pl, playingList(z) === pl && z._play.on ? 'next' : 'start'); } } : null;
  }
  if (k === 'pl') {
    const pl = z.playlists.find(p => String(p.id) === id);
    return pl ? { kind: 'toggle', label: `${z.name} · ${pl.name}`, get: () => (playingList(z) === pl && z._play.on ? 1 : 0), set: v => { if (pl.steps.length) playlistDo(z, pl, v ? 'start' : 'pause'); } } : null;
  }
  return null;
}
const midiTargetLabel = t => { const T = midiTarget(t); return T ? T.label : 'Missing'; };
// A macro's target: All zones' (zone '') or a zone's, a colour's part i; and back: { zone, id, i } or null
const macroTarget = (id, zone = '', i = null) => (zone ? `mz:${zone}:` : 'm:') + id + (i == null ? '' : '.' + i);
function macroTargetOf(t) {
  if (typeof t !== 'string') return null;
  let zone = '', rest;
  if (t.startsWith('m:')) rest = t.slice(2);
  else if (t.startsWith('mz:') && t.indexOf(':', 3) > 3) { const k = t.indexOf(':', 3); zone = t.slice(3, k); rest = t.slice(k + 1); }
  else return null;
  const [id, i] = rest.split('.');
  return { zone, id, i: i == null ? null : i };
}
// A macro mapped for All zones and for a zone as well: whichever moves last sets that zone. Said as the mapping is made.
function macroClash(to) {
  const a = macroTargetOf(to);
  if (!a) return '';
  const b = project.midi.maps.map(w => macroTargetOf(w.to)).find(b => b && b.id === a.id && !b.zone !== !a.zone);
  const z = b && zoneById(a.zone || b.zone), d = macroDef(a.id);
  if (!z || !d) return '';
  return a.zone ? ` All zones · ${d.label} is mapped too: whichever moves last sets ${z.name}.` : ` ${z.name} · ${d.label} is mapped too: whichever moves last sets it there.`;
}
// p:<source>:<control>: one control of an effect, in every layer that plays it now; a scene played afterwards brings
// its own value (a fader on Pickup then waits until it gets there). A number is a fader (a speed from still to full,
// its direction kept; a list steps through its choices), a tick is on or off, an event plays on a press. Colours and
// points are driven through the macros.
function effectTarget(t) {
  const i = t.indexOf(':', 2), src = i > 2 ? srcById(t.slice(2, i)) : null, name = t.slice(i + 1);
  const inp = src && src.kind === 'isf' && controlsOf(src).find(x => x.NAME === name);
  if (!inp) return null;
  const label = `${src.name} · ${inp.LABEL || inp.NAME}`, layers = () => project.zones.filter(zoneFollows).flatMap(z => z.layers.filter(L => L.src === src.id));
  const now = () => paramValue(layers()[0] || { params: {} }, src, inp);
  const put = v => setEffectControl(src, inp.NAME, v);
  if (inp.TYPE === 'bool') return { kind: 'toggle', label, get: () => (now() ? 1 : 0), set: v => put(!!v) };
  if (inp.TYPE === 'event') {   // a moment on, as its Trigger button does: not a change to keep
    const fire = v => { for (const L of layers()) setParam(L, src, inp.NAME, v); };
    return { kind: 'trigger', label, get: () => 0, set: () => { fire(true); setTimeout(() => fire(false), 80); } };
  }
  if (inp.TYPE === 'long') {
    const vals = inp.VALUES || [], n = vals.length - 1;
    return n > 0 ? { kind: 'fader', label, get: () => Math.max(0, vals.indexOf(now())) / n, set: x => put(vals[Math.round(x * n)]) } : null;
  }
  if (inp.TYPE !== 'float' && inp.TYPE !== 'int') return null;
  if (isSpeedInput(src, inp)) {
    const M = speedTop(inp);
    return { kind: 'fader', label, get: () => Math.min(1, Math.abs(now()) / M), set: x => put((now() < 0 ? -1 : 1) * x * M) };
  }
  const lo = inp.MIN ?? 0, hi = inp.MAX ?? 1;
  return { kind: 'fader', label, get: () => (hi > lo ? clamp((now() - lo) / (hi - lo), 0, 1) : 0),
    set: x => { const v = lo + x * (hi - lo); put(inp.TYPE === 'int' ? Math.round(v) : v); } };
}
// What a zone plays now, to go back to after a flash: the function it returns brings it back, over the fade of the
// scene flashed. A playlist that was playing carries on; otherwise the layers come back as they were, with their scene.
function zoneBack(z) {
  const playing = !!(z._play && z._play.on), scene = z.scene, layers = cloneLayers(z.layers);
  return () => {
    const cur = z.scenes.find(s => s.id === z.scene), fade = cur ? cur.fade : project.settings.transition;
    if (playing && z._play) resumePlaylist(z);
    else recallScene(z, { id: z.scenes.some(s => s.id === scene) ? scene : null, layers }, fade);
    syncMedia(); renderSrcList(); renderDock();
    commitSoft();
  };
}
function midiSetMaster(v) {
  project.settings.master = v;
  $('#master').value = v; $('#masterVal').textContent = pct(v);
  saveSoon(); remoteLiveChanged();
}
// The scene after the one playing, back to the first after the last
function midiNextScene(z) {
  if (!z.scenes.length) return;
  const i = z.scenes.findIndex(s => s.id === z.scene);
  goScene(z, z.scenes[(i + 1) % z.scenes.length]);
}

/* ---------- MIDI in ---------- */
// Web MIDI: asked for once MIDI is on (the browser may ask the user). Ports that come and go are found again by name.
function startMidi() {
  if (REMOTE_CLIENT || midi.status === 'asking' || midi.status === 'ok') return;
  if (!navigator.requestMIDIAccess) { midi.status = 'none'; updateMidiUI(); return; }
  midi.status = 'asking'; updateMidiUI();
  let asked;
  try { asked = navigator.requestMIDIAccess({ sysex: false }); } catch (e) { asked = Promise.reject(e); }
  asked.then(access => {
    if (!ui.midiOn) return;   // switched off while the browser asked
    midi.access = access; midi.status = 'ok';
    const list = () => {
      const ins = [...access.inputs.values()];
      for (const p of ins) p.onmidimessage = e => midiMessage(p.name, e.data);
      midi.ports = ins.map(p => ({ name: p.name, state: p.state }));
      updateMidiUI();
    };
    access.onstatechange = list;
    list();
  }, e => { midi.status = 'blocked'; midi.error = (e && e.message) || ''; updateMidiUI(); });
}
function stopMidi() {
  if (midi.access) { for (const p of midi.access.inputs.values()) p.onmidimessage = null; midi.access.onstatechange = null; }
  midi.access = null; midi.status = 'off'; midi.ports = [];
  midiSetLearn(false);
}
function setMidiOn(on) {
  ui.midiOn = !!on; savePrefs();
  if (on) startMidi(); else stopMidi();
  updateMidiUI();
}
// Control change, note on and note off; everything else (clock, sysex…) is left alone
function midiMessage(port, data) {
  const st = data[0], type = st & 0xF0, ch = (st & 0x0F) + 1;
  if (type === 0xB0) midiIn({ port, ch, type: 'cc', num: data[1], val: data[2] });
  else if (type === 0x90 || type === 0x80) midiIn({ port, ch, type: type === 0x90 && data[2] > 0 ? 'on' : 'off', num: data[1], val: data[2] });
}
// The mappings of a control: the ones made on its port; if there are none, the ones made on a port that isn't plugged
// in now (the same controller under another name, on another computer)
function midiMapsFor(key) {
  const maps = project.midi.maps, mine = maps.filter(w => w.key === key);
  if (mine.length) return mine;
  const k = midiKeyParts(key);
  if (!k || k.proto !== 'midi') return mine;
  return maps.filter(w => { const o = midiKeyParts(w.key); return o && o.proto === 'midi' && o.ch === k.ch && o.type === k.type && o.num === k.num && !midiPortLive(o.port); });
}
// m: { port, ch, type: 'cc' | 'on' | 'off', num, val 0–127 }
function midiIn(m) {
  if (REMOTE_CLIENT || !project) return;
  const key = `midi:${m.port}:${m.ch}:${m.type === 'cc' ? 'cc' : 'note'}:${m.num}`, c = clamp(m.val / 127, 0, 1);
  const entry = { time: (performance.now() - midi.t0) / 1000, port: m.port, key, val: m.val, to: [], note: '',
    text: m.type === 'cc' ? `CC ${m.num} · ch${m.ch}` : `Note ${m.type === 'off' ? 'off' : 'on'} ${m.num} · ch${m.ch}` };
  if (!midiPortOn(m.port)) { entry.note = 'port off'; midiLog(entry); return; }
  ctlIn(key, c, m.type, entry, m.type === 'cc' && m.val > 0 && m.val < 127);
}
// A control moved, whatever it comes from (MIDI, OSC, DMX in): c from 0 to 1; type 'cc' for a value (a fader, or a
// button sending its ends), 'on' and 'off' for a pad pressed and let go; mid: it sent a value between the ends (a fader).
// entry: the monitor's line for it.
function ctlIn(key, c, type, entry, mid) {
  const was = midi.controls.get(key);
  if (type !== 'off') midi.controls.set(key, { last: type === 'on' ? 1 : c, t: performance.now(), range: !!(was && was.range) || !!mid });
  else if (was) was.last = 0;   // a pad let go: its bar goes down
  if (midi.learn.on) {
    // A note off or a CC at 0 (a button let go, a fader at its bottom) never starts learning. The control learnt last
    // is done: its release or the rest of its move doesn't start it again, so the next click waits for a new control.
    // It goes to something clicked first, though.
    const start = type !== 'off' && !(type === 'cc' && c === 0);
    if (start && midi.learn.target) { midiConnect(key, midi.learn.target, midi.learn.only); entry.note = 'learnt'; }
    else if (start && midi.learnt !== key) { midi.learn.pending = key; ctlReveal(key); entry.note = 'learning: choose what it should move'; }
    else if (midi.learnt === key) {
      // the control just learnt already does what it was learnt onto, learning on or not: it is seen to work
      const ws = midiMapsFor(key);
      for (const w of ws) midiApply(w, c, type);
      entry.to = ws.map(w => midiTargetLabel(w.to)); entry.note = 'just learnt';
    }
  } else {
    const ws = midiMapsFor(key);
    for (const w of ws) midiApply(w, c, type);
    entry.to = ws.map(w => midiTargetLabel(w.to));
    if (!ws.length) entry.note = 'not mapped';
  }
  midiLog(entry);
}
function midiLog(e) {
  midi.log.unshift(e);
  if (midi.log.length > 80) midi.log.length = 80;
  updateMidiUI(e);
}
// One message on one mapping. A button (a note, or a control mapped to something that is on or off) plays a trigger
// on a press; turns a toggle over on each press, or with Hold keeps it on while held; sends a fader from one end to
// the other. With Flash, anything is on while held and back as it was when let go. A fader or knob on a fader: with Pickup, nothing happens until it reaches the value (or passes it);
// with Jump, the value goes where it is at once.
function midiApply(w, c, type) {
  const T = midiTarget(w.to);
  if (!T) return;
  w._hit = performance.now();
  // picked by value: plays when the number it picks changes (0 picks nothing), so a value held doesn't play again
  if (T.kind === 'pick') {
    const i = ctlPickOf(w, c);
    if (i !== w._sv) { w._sv = i; if (i > 0 && i <= T.count()) T.pick(i); }
    return;
  }
  if (T.kind !== 'fader' || type !== 'cc') {
    const was = !!w._down, press = type === 'cc' ? ctlPressed(w, c, was) : type === 'on';
    w._down = press;
    // Flash: on while held (a scene plays, a fader goes full), and back to how it was when let go
    if (w.mode === 'flash') {
      if (press && !was) { const v = T.get(); w._back = T.flash ? T.flash() : () => T.set(v); T.set(1); }
      else if (!press && was && w._back) { const back = w._back; w._back = null; back(); }
      return;
    }
    if (T.kind === 'trigger') { if (press && !was) T.set(1); }
    else if (w.mode === 'hold') { if (press !== was) T.set(press ? 1 : 0); }
    else if (press && !was) T.set(T.get() > 0.5 ? 0 : 1);
    return;
  }
  const p = T.get();
  if (w.takeover === 'pickup') {
    // moved by something else since (the mouse, a phone, another control): it has to be picked up again
    if (w._picked && Math.abs(p - w._set) > 0.01) w._picked = false;
    if (!w._picked) {
      w._picked = Math.abs(c - p) < 0.02 || (w._last != null && (w._last - p) * (c - p) <= 0);
      if (!w._picked) { w._last = c; return; }
    }
  }
  w._last = c; w._picked = true;
  T.set(c);
  w._set = T.get();   // where it went: a list or whole numbers go in steps
}
// A control's value as its protocol counts it: DMX 0–255, MIDI and the rest 0–127
const ctlRaw = (w, c) => Math.round(c * (w.key.startsWith('dmx:') ? 255 : 127));
// The number a value picks: each value one (value 3, the third), or steps of 5 (1–5 the first, 6–10 the second…)
const ctlPickOf = (w, c) => { const v = ctlRaw(w, c); return v <= 0 ? 0 : w.step === 5 ? Math.ceil(v / 5) : v; };
// Where a DMX channel counts as pressed: its mapping's 'at' (1–255, 128 at first). Let go once it is back below that by
// a margin (up to 25), so a slow fade around it never plays twice; at 255 it plays only at full.
const ctlAt = w => (Number.isInteger(w.at) && w.at >= 1 && w.at <= 255 ? w.at : 128);
function ctlPressed(w, c, was) {
  if (!w.key.startsWith('dmx:')) return c >= 0.5;
  const v = ctlRaw(w, c), at = ctlAt(w);
  return was ? v >= at - Math.min(25, at - 1) : v >= at;
}
// A DMX mapping takes where its channel already is as its starting point: a fader parked up when the desk connects, or
// when the mapping is made, isn't a fresh press, nor a value a fresh pick
function ctlPrime(w, c) {
  const T = midiTarget(w.to);
  if (T && T.kind === 'pick') w._sv = ctlPickOf(w, c);
  else w._down = ctlPressed(w, c, false);
}
// Whether a fader mapped to t has picked it up: a slider shows the fader's line faint until it has
function midiPicked(w) {
  const T = midiTarget(w.to);
  return w.takeover === 'jump' || !T || (!!w._picked && Math.abs(T.get() - w._set) <= 0.01);
}

/* ---------- learn and mappings ---------- */
function midiSetLearn(on) {
  midi.learn = { on: !!on && !REMOTE_CLIENT, target: null, pending: null };
  midi.learnt = null;
  updateMidiUI();
}
// Something touched while learning: the control moved last goes to it, or it waits for a control. With Alt held, the
// control drives only that from now on (its other mappings go); without, as well as what it drives already.
function midiLearnTarget(t, only = false) {
  if (!midi.learn.on) return;
  if (midi.learn.pending) midiConnect(midi.learn.pending, t, only);
  else { midi.learn.target = midi.learn.target === t ? null : t; midi.learn.only = only; updateMidiUI(); }
}
// Learning a control onto something another control drives replaces that control (two on the same thing are set in
// the MIDI window, from a mapping's list). A control that drives something already does this as well (only this, with
// only: Alt held on the click). A fader or knob learnt onto something that is on or off follows it (Hold: on while it
// is past the middle); a button toggles it.
// A control being learnt or mapped is never hidden by the Control window's filter by protocol: it goes back to All
function ctlReveal(key) { if (ui.ctlShow && ui.ctlShow !== 'all' && ctlProto(key) !== ui.ctlShow) { ui.ctlShow = 'all'; savePrefs(); } }
function midiConnect(key, to, only = false) {
  ctlReveal(key);
  midi.learn.pending = null; midi.learn.target = null;
  midi.learnt = key;
  const mine = project.midi.maps.filter(w => w.key === key && w.to !== to);
  if (project.midi.maps.some(w => w.key === key && w.to === to) && !(only && mine.length)) { toast(`${midiKeyLabel(key)} already does that.`); updateMidiUI(); return; }
  const old = project.midi.maps.filter(w => w.to === to && w.key !== key), w = midiNewMap(key, to);
  project.midi.maps = project.midi.maps.filter(x => x.to !== to && !(only && x.key === key));
  project.midi.maps.push(w);
  commit();
  const also = !only && mine.length ? [...new Set(mine.map(x => midiTargetLabel(x.to)))] : [];
  toast(`${midiKeyFull(key)} → ${midiTargetLabel(to)}` + (old.length ? ` (instead of ${[...new Set(old.map(w => midiKeyLabel(w.key)))].join(', ')})` : '')
    + (also.length ? `, as well as ${also.join(', ')}. Alt-click replaces instead.` : only && mine.length ? ` only (instead of ${[...new Set(mine.map(x => midiTargetLabel(x.to)))].join(', ')})` : '')
    + macroClash(to));
  updateMidiUI();
}
// A new mapping: a control that moved like a fader, onto something on or off, follows it (Hold)
function midiNewMap(key, to) {
  const w = newMidiMap(key, to), T = midiTarget(to), c = midi.controls.get(key);
  if (T && T.kind === 'toggle' && c && c.range) w.mode = 'hold';
  return w;
}
// A mapping made by hand (a wire drawn in the patch bay): another control on the same thing stays
function midiAddMap(key, to) {
  ctlReveal(key);
  if (!midiTarget(to)) return;
  if (project.midi.maps.some(w => w.key === key && w.to === to)) { toast(`${midiKeyLabel(key)} already does that.`); return; }
  project.midi.maps.push(midiNewMap(key, to));
  commit();
  toast(`${midiKeyFull(key)} → ${midiTargetLabel(to)}` + macroClash(to));
  updateMidiUI();
}
function midiSetMap(id, patch) {
  const w = project.midi.maps.find(x => x.id === id);
  if (!w) return;
  Object.assign(w, patch);
  w._picked = false;
  commit(); updateMidiUI();
  if (patch.to && macroClash(patch.to)) toast(`${midiTargetLabel(patch.to)}.` + macroClash(patch.to));
}
function midiDisconnect(id) {
  const w = project.midi.maps.find(x => x.id === id);
  project.midi.maps = project.midi.maps.filter(w => w.id !== id);
  commit(); updateMidiUI();
  if (w) toast(`Removed ${midiKeyFull(w.key)} → ${midiTargetLabel(w.to)}. ${MOD}Z brings it back.`);
}
// Every mapping removed at once (one step of undo); the controls stay known
function midiClearMaps() {
  const n = project.midi.maps.length;
  project.midi.maps = [];
  midi.learn.pending = null;
  commit(); updateMidiUI();
  toast(`Removed ${n} mapping${n === 1 ? '' : 's'}. ${MOD}Z brings them back.`);
}
// The mappings as a file of their own, to keep a controller's setup and load it into this show or another
function midiMapsFile() {
  return JSON.stringify({ format: 'noupix-midi', version: 1, maps: project.midi.maps, order: project.midi.order }, replacer, 2);
}
// A mappings file read back: in place of the mappings there (replace) or added to them; repaired as a project's are, and
// what it drives that this project hasn't said. False when the file holds no mappings.
function midiLoadMaps(data, add) {
  if (!data || typeof data !== 'object' || !Array.isArray(data.maps)) return false;
  const now = add ? project.midi : { maps: [], order: [] };
  // (each mapping with an id of its own; the order of the controls as it was, then the file's)
  const m = fixMidi({ maps: now.maps.concat(data.maps.map(w => Object.assign({}, w, { id: null }))), order: now.order.concat(Array.isArray(data.order) ? data.order : []) });
  const got = m.maps.length - now.maps.length;
  project.midi = m;
  for (const w of project.midi.maps) w._picked = false;
  commit(); updateMidiUI();
  const missing = m.maps.slice(now.maps.length).filter(w => !midiTarget(w.to)).length;
  toast(`${add ? 'Added' : 'Loaded'} ${got} mapping${got === 1 ? '' : 's'}.` + (missing ? ` ${missing} drive${missing === 1 ? 's' : ''} something this project hasn't: shown as missing.` : ''), missing ? 'warn' : undefined);
  return true;
}
// A control not wanted any more: its mappings go, and it is forgotten until it moves again
function midiForget(key) {
  project.midi.maps = project.midi.maps.filter(w => w.key !== key);
  project.midi.order = project.midi.order.filter(k => k !== key);
  midi.controls.delete(key);
  if (midi.learn.pending === key) midi.learn.pending = null;
  commit(); updateMidiUI();
}
// The controls in order: as the user put them, then the others by port, type, channel and number
function midiKeyOrder(keys) {
  const at = new Map(project.midi.order.map((k, i) => [k, i])), parts = k => { const p = midiKeyParts(k); return [p.proto === 'midi' ? 0 : p.proto === 'osc' ? 1 : 2, p.port, p.type, p.ch, p.num, p.addr || '']; };
  return [...new Set(keys)].filter(k => midiKeyParts(k)).sort((a, b) => {
    const x = at.has(a) ? at.get(a) : Infinity, y = at.has(b) ? at.get(b) : Infinity;
    if (x !== y) return x - y;
    const p = parts(a), q = parts(b);
    for (let i = 0; i < p.length; i++) if (p[i] !== q[i]) return p[i] < q[i] ? -1 : 1;
    return 0;
  });
}
// The controls put in this order (dragged in the patch bay); the mappings in the list follow it
function midiSetOrder(keys) {
  project.midi.order = [...new Set(keys)];
  const at = new Map(project.midi.order.map((k, i) => [k, i]));
  project.midi.maps = project.midi.maps.slice().sort((a, b) => (at.get(a.key) ?? 1e9) - (at.get(b.key) ?? 1e9));
  commit(); updateMidiUI();
}
