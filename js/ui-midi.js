// nouPix · js/ui-midi.js
// MIDI in the interface: the top-bar button (its light blinks with each message, it turns yellow while learning),
// the MIDI window (MIDI on or off, Learn, the controllers, the mappings, the monitor, a virtual controller), the bar that says what to do
// while learning, and the marks on what a control drives: a thin yellow line on a slider where its fader is, and the
// control's name while the MIDI window is open or while learning. While learning, touching anything marked data-midi
// picks it.

/* ---------- what MIDI can drive ---------- */
// A slider: the line and the tag go over it
function midiSlot(input, t, width) {
  const el = h('span', { class: 'mslot', 'data-midi': t }, input, h('i', { class: 'fline', hidden: true }), h('span', { class: 'ftag', hidden: true }));
  if (width) el.style.width = width + 'px';
  return el;
}
// A button or a tile (a scene, a playlist): the tag goes in it
function midiButton(el, t) {
  el.dataset.midi = t;
  el.prepend(h('span', { class: 'ftag', hidden: true }));
  return el;
}
// Where the control of a mapping is: its own, or the same control on another port (see midiMapsFor)
function midiControlOf(w) {
  const c = midi.controls.get(w.key);
  if (c) return c;
  const k = midiKeyParts(w.key);
  if (!k || k.proto !== 'midi') return null;
  for (const [key, o] of midi.controls) { const x = midiKeyParts(key); if (x.proto === 'midi' && x.ch === k.ch && x.type === k.type && x.num === k.num && !midiPortLive(k.port)) return o; }
  return null;
}
function markMidi() {
  if (!project) return;
  const maps = project.midi.maps, L = midi.learn, D = midiDoc(), S = scenesDoc();
  for (const el of $$('[data-midi]').concat(D ? $$('[data-midi]', D) : [], S ? $$('[data-midi]', S) : [])) {
    const t = el.dataset.midi, ws = maps.filter(w => w.to === t);
    el.classList.toggle('midi-mapped', !!ws.length);
    // in the colour of what drives it: OSC's or DMX in's when that is all that does
    const only = ws.length && ws.every(w => ctlProto(w.key) === ctlProto(ws[0].key)) ? ctlProto(ws[0].key) : 'midi';
    el.classList.toggle('p-osc', only === 'osc'); el.classList.toggle('p-dmx', only === 'dmx');
    el.classList.toggle('midi-pick', L.on && L.target === t);
    const tag = el.querySelector(':scope > .ftag, :scope > .t > .ftag');
    // on a scene's button, short (N58, CC21), so it leaves the name its room
    const short = el.classList.contains('scene'), label = key => (short ? midiKeyTag(key).replace('Note ', 'N').replace('CC ', 'CC') : midiKeyTag(key));
    if (tag) {
      tag.hidden = !ws.length; tag.textContent = ws.length ? label(ws[0].key) + (ws.length > 1 ? ' +' + (ws.length - 1) : '') : ''; tag.title = ws.map(w => midiKeyFull(w.key)).join(', ');
      const pr = ws.length ? ctlProto(ws[0].key) : 'midi';   // in its protocol's colour
      tag.classList.toggle('p-osc', pr === 'osc'); tag.classList.toggle('p-dmx', pr === 'dmx');
    }
    const line = el.querySelector(':scope > .fline');
    if (line) {
      const w = ws.find(x => midiKeyParts(x.key).type !== 'note'), c = w && midiControlOf(w);
      line.hidden = !c;
      // over the middle of the slider's handle: a 3 px bar (14 px round on the colour picker's)
      const half = el.querySelector(':scope > input.grad') ? 7 : 1.5;
      if (c) { line.style.left = `calc(${half}px + ${c.last} * (100% - ${2 * half}px))`; line.classList.toggle('away', !midiPicked(w)); }
    }
  }
}

/* ---------- the MIDI window ---------- */
// MIDI has a window of its own, big, to put beside the main one or on another screen. This page draws it (the
// engine stays here), so it closes with this page.
let midiWin = null;
const midiWinOpen = () => !!(midiWin && !midiWin.closed);
const midiDoc = () => (midiWinOpen() ? midiWin.document : null);
function openMidiWindow() {
  if (midiWinOpen()) { raiseWindow(midiWin); return; }
  const w = window.open('', 'olm-midi', 'popup,width=1180,height=760');
  if (!w) { toast('The MIDI window could not open: allow pop-up windows for this page.', 'err'); return; }
  midiWin = w;
  const d = dressWindow(w, 'Control · nouPix', 'midiwin');
  w.addEventListener('keydown', e => {
    if (e.key === 'Escape' && midi.learn.on) midiSetLearn(false);
    // the patch bay: Delete removes the wire picked, Esc lets it go
    if (bay.sel && !typingIn(e.target) && (e.key === 'Delete' || e.key === 'Backspace')) { e.preventDefault(); bayRemoveSel(); }
    if ((bay.sel || bay.pin) && e.key === 'Escape') { bay.sel = null; bay.pin = null; bayWires(); }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') { e.preventDefault(); if (e.shiftKey) redo(); else undo(); }
    // keys 1 to 8 play the virtual controller's pads
    const pad = /^[1-8]$/.test(e.key) && !e.ctrlKey && !e.metaKey && !e.altKey && ctlOn() && ui.midiVc && !typingIn(e.target);
    if (pad) { e.preventDefault(); if (!e.repeat) vcPad(+e.key - 1, true); }
  });
  w.addEventListener('keyup', e => { if (/^[1-8]$/.test(e.key)) vcPad(+e.key - 1, false); });
  w.addEventListener('pagehide', () => { if (midiWin === w) { midiWin = null; updateMidiUI(); } });
  w.addEventListener('resize', () => bayWires());
  midiCapture(d);   // learning picks the macros drawn there, as in the main window
  midiSig = '';
  updateMidiUI();
}
// The MIDI window doesn't outlive this page; a window closed by its own button is noticed
addEventListener('pagehide', () => { if (midiWinOpen()) midiWin.close(); });
setInterval(() => { if (midiWin && midiWin.closed) { midiWin = null; updateMidiUI(); } }, 1000);

/* ---------- redrawing ---------- */
// The engine calls this after any change, and with the message for each message: at most once a frame, the button,
// the learn bar, the marks, and the MIDI window when it is open
let midiQueued = false, midiBlinkT = 0, midiSig = '', midiLogShown = null;
function updateMidiUI(msg) {
  if (msg) midiBlink();
  if (midiQueued) return;
  midiQueued = true;
  requestAnimationFrame(() => { midiQueued = false; midiRedraw(); });
  // a window in the background gets no animation frames: the MIDI window is drawn anyway
  setTimeout(() => { if (midiQueued && document.hidden) { midiQueued = false; midiRedraw(); } }, 100);
}
function midiBlink() {
  const l = $('#midiLed');
  if (!l) return;
  l.classList.add('on'); clearTimeout(midiBlinkT); midiBlinkT = setTimeout(() => l.classList.remove('on'), 90);
}
// What to do next while learning (and how to start), in full in the MIDI window; short in the main window's bar
function midiHint(short) {
  const L = midi.learn;
  if (short) return L.pending ? [h('b', null, midiKeyFull(L.pending)), ': click what it should move.']
    : L.target ? ['Move the control for ', h('b', null, midiTargetLabel(L.target)), '.']
      : ['Learning: move a control, then click what it moves.'];
  return !L.on ? ['Press Learn, move a control on your controller, then choose what it should move.']
    : L.pending ? [h('b', null, midiKeyFull(L.pending)), ' moved: choose what it should move in its list, or click it here or in the main window.']
      : L.target ? ['Now move the control for ', h('b', null, midiTargetLabel(L.target)), '.']
        : ['Move a control on your controller, then choose what it should move: in its list, a macro here, or anything in the main window (Master, Blackout, a zone\'s level, a scene, a playlist, an effect\'s control). Or the other way round. While learning, controls learn instead of playing, but the one just learnt plays; Esc stops learning.'];
}
function midiRedraw() {
  if (!project || REMOTE_CLIENT) return;
  const b = $('#btnMidi'), open = midiWinOpen(), L = midi.learn;
  for (const d of [document, scenesDoc()]) if (d) { d.body.classList.toggle('midi-open', open); d.body.classList.toggle('midi-learning', L.on); }
  b.classList.toggle('on', midi.status === 'ok'); b.classList.toggle('learning', L.on); b.classList.toggle('warn', midi.status === 'blocked');
  b.setAttribute('aria-pressed', String(open));
  const n = midi.ports.filter(p => p.state !== 'disconnected').length, m = project.midi.maps.length;
  b.title = L.on ? 'MIDI: learning. Esc stops.' : midi.status === 'ok' ? `MIDI: ${n} controller${n === 1 ? '' : 's'}, ${m} mapping${m === 1 ? '' : 's'}` : 'MIDI: play this project from a MIDI controller';
  const bar = $('#midiLearnBar');
  bar.hidden = !L.on;
  if (L.on) bar.firstChild.replaceChildren(...midiHint(true));
  markMidi();
  const D = midiDoc();
  if (!D) return;
  D.body.classList.toggle('midi-open', true);
  D.body.classList.toggle('midi-learning', L.on);
  if ((midiTabSig() !== midiSig || !$('.midipanel, .bay', D)) && !vcHeld && !bayDragging) renderMidiWindow(D);
  else midiTabUpdate(D);
  markMidi();   // again, for what the MIDI window has just drawn
}
// What the MIDI window is built from; when it changes, it is built again
const midiTabSig = () => JSON.stringify([ui.vcMode, ui.vcSet, ui.midiOn, ui.oscOn, ui.oscPort, ui.dmxInOn, ui.dmxInProto, ui.dmxInUni, ui.ctlShow, ctlin.osc, ctlin.dmx.on, ctlin.dmx.error, ctlin.dmx.live, ctlin.dmx.from, ctlin.dmx.others, midi.status, midi.ports, ui.midiOff, ui.midiMon, ui.midiVc, midi.learn,
  project.midi.maps.map(w => [w.id, w.key, w.to, w.takeover, w.mode, midiTargetLabel(w.to)]), project.midi.order,
  project.zones.map(z => [z.id, z.name, z.scenes.map(s => [s.id, s.name]), z.playlists.map(p => [p.id, p.name])]),
  [project.macros].concat(project.zones.map(z => z.macros)).map(M => M && [M.color1.mode, M.color2.mode]), macroScope(), midiEffects(), ui.macroOpen, ui.midiView, ui.midiView === 'bay' ? baySig() : 0]);
// The effects in the project: in a zone's layers or in its scenes (so a playlist moving on doesn't change the list)
const midiEffects = () => [...new Set(project.zones.flatMap(z => z.layers.concat(...z.scenes.map(sc => sc.layers)).map(L => L.src)))].filter(id => { const s = id && srcById(id); return s && s.kind === 'isf'; }).sort();

/* ---------- the mappings as a whole: saved, loaded, removed ---------- */
// One show, several controllers: each controller's mappings saved to a file of their own and loaded when it's used
// (a mapping only answers its own controller, by its port's name, so several can also stay in the project together)
function mapsMenu(anchor) {
  const n = project.midi.maps.length;
  menu(anchor, [
    ['Save mappings…', () => {
      download(`${(project.name || 'nouPix').replace(/[\\/:*?"<>|]+/g, ' ').trim() || 'nouPix'} MIDI.noupixmidi`, midiMapsFile());
      toast(`Saved ${n} mapping${n === 1 ? '' : 's'} to a file.`);
    }, { disabled: !n, title: 'A file with every mapping, to load into this show or another' }],
    ['Load mappings…', () => loadMapsFile(), { title: 'Mappings from a file: in place of these, or added to them' }],
    ['Remove all mappings', () => confirmBox('Remove all mappings?', `All ${n} go. The controllers stay listed. ${MOD}Z brings them back.`, 'Remove all', midiClearMaps), { disabled: !n }],
  ]);
}
function loadMapsFile() {
  const D = uiDocNow(), inp = h('input', { type: 'file', accept: '.noupixmidi,.json,application/json', hidden: true });
  inp.addEventListener('change', async () => {
    const f = inp.files[0]; inp.remove();
    if (!f) return;
    let data = null;
    try { data = JSON.parse(await f.text()); } catch (e) { data = null; }
    if (!data || !Array.isArray(data.maps)) { toast(`${f.name} holds no MIDI mappings.`, 'warn'); return; }
    const k = data.maps.length;
    if (!project.midi.maps.length) { midiLoadMaps(data, false); return; }
    // with mappings here already: in their place, or as well
    const close = () => bg.remove();
    const bg = h('div', { class: 'modal-bg', onclick: e => { if (e.target === bg) close(); } },
      h('div', { class: 'modal', role: 'dialog', 'aria-label': 'Load mappings' },
        h('header', null, 'Load mappings'),
        h('div', { class: 'mb' }, h('p', null, `${f.name} has ${k} mapping${k === 1 ? '' : 's'}. Put them in place of the ${project.midi.maps.length} here, or add them?`)),
        h('footer', null, h('button', { class: 'btn', type: 'button', onclick: close }, 'Cancel'),
          h('button', { class: 'btn', type: 'button', onclick: () => { close(); midiLoadMaps(data, true); } }, 'Add'),
          h('button', { class: 'btn primary', type: 'button', onclick: () => { close(); midiLoadMaps(data, false); } }, 'Replace'))));
    D.body.append(bg);
  });
  D.body.append(inp);
  inp.click();
}

/* ---------- OSC and DMX in, in the Control window ---------- */
const CTL_NAMES = { midi: 'MIDI', osc: 'OSC', dmx: 'DMX in' };
const ctlOn = () => !!(ui.midiOn || ui.oscOn || ui.dmxInOn);
// The kinds of input in use: on, or with mappings
function ctlProtos() {
  const used = new Set(project.midi.maps.map(w => ctlProto(w.key)));
  return ['midi', 'osc', 'dmx'].filter(p => used.has(p) || (p === 'midi' ? ui.midiOn : p === 'osc' ? ui.oscOn : ui.dmxInOn));
}
const ctlShown = () => (ctlProtos().length > 1 && ctlProtos().includes(ui.ctlShow) ? ui.ctlShow : 'all');
const ctlShows = key => { const s = ctlShown(); return s === 'all' || ctlProto(key) === s; };
// What the filter hides, said where the controls are: "2 OSC controls hidden", with All to show them
function ctlHiddenNote() {
  const s = ctlShown();
  if (s === 'all') return null;
  const by = {};
  for (const k of new Set(project.midi.maps.map(w => w.key))) if (!ctlShows(k)) by[ctlProto(k)] = (by[ctlProto(k)] || 0) + 1;
  const parts = Object.entries(by).map(([p, n]) => `${n} ${CTL_NAMES[p]} control${n === 1 ? '' : 's'}`);
  return parts.length ? h('p', { class: 'note ctlhidden' }, `${parts.join(', ')} hidden. `,
    h('button', { class: 'linkbtn', type: 'button', onclick: () => { ui.ctlShow = 'all'; savePrefs(); updateMidiUI(); } }, 'Show all')) : null;
}
const thisComputer = () => ((bridge.hello && bridge.hello.interfaces) || []).find(ip => !ip.startsWith('127.')) || 'this computer';
function ctlSwitch(on, label, set) {
  return h('label', { class: 'cswitch' }, h('input', { type: 'checkbox', checked: !!on, 'aria-label': label, onchange: e => set(e.target.checked) }), h('span', null, on ? 'On' : 'Off'));
}
function oscSection() {
  const o = ctlin.osc, port = { v: ui.oscPort };
  const state = !ui.oscOn ? null : o.error ? h('p', { class: 'note warn' }, o.error)
    : o.on ? h('p', { class: 'note' }, `Send to ${thisComputer()}, port ${o.port}.`, o.from ? h('br') : null, o.from ? `Last from ${o.from}.` : null) : h('p', { class: 'note' }, 'Starting…');
  return h('div', { class: 'cin p-osc' },
    h('h3', { class: 'cinhead' }, h('span', { class: 'led', 'data-led': CTL_PORTS.osc }), 'OSC', h('span', { class: 'fill' }), ctlSwitch(ui.oscOn, 'Listen to OSC', v => setCtlIn({ oscOn: v }))),
    ui.oscOn ? [row('Port', numInput(port, 'v', { int: true, min: 1, max: 65535, aria: 'OSC port', onCommit: () => setCtlIn({ oscPort: port.v }) })), state,
      h('button', { class: 'btn sm ghost', type: 'button', onclick: oscHelp }, 'Addresses…')] : null);
}
function dmxInSection() {
  const d = ctlin.dmx, sacn = ui.dmxInProto === 'sacn', uni = { v: ui.dmxInUni + (sacn ? 1 : 0) };
  const state = !ui.dmxInOn ? null : d.error ? h('p', { class: 'note warn' }, d.error)
    : d.live ? h('p', { class: 'note' }, `Receiving from ${d.from}.`)
    : h('p', { class: 'note' }, `Waiting for a desk sending ${sacn ? 'sACN' : 'Art-Net'} universe ${uni.v} to ${thisComputer()}.` + (d.from ? ' It stopped: its last values are held.' : ''));
  // DMX arriving on other universes: most often one side counts from 1 and the other from 0 (QLC+'s Universe 1 is
  // Art-Net's 0), so it is said, with a button to listen there
  const others = ui.dmxInOn && !d.live && Array.isArray(d.others) ? d.others.filter(o => o[0] !== ui.dmxInUni) : [];
  const other = others.length ? h('div', { class: 'note warn cother' },
    others.map(([u, ip]) => h('div', null, `${sacn ? 'sACN' : 'Art-Net'} is arriving on universe ${u + (sacn ? 1 : 0)} from ${ip}. `,
      h('button', { class: 'linkbtn', type: 'button', onclick: () => setCtlIn({ dmxInUni: u }) }, `Listen to universe ${u + (sacn ? 1 : 0)}`)))) : null;
  return h('div', { class: 'cin p-dmx' },
    h('h3', { class: 'cinhead' }, h('span', { class: 'led', 'data-led': CTL_PORTS.dmx }), 'DMX in', h('span', { class: 'fill' }), ctlSwitch(ui.dmxInOn, 'Listen to DMX in', v => setCtlIn({ dmxInOn: v }))),
    ui.dmxInOn ? [row('Protocol', seg([['artnet', 'Art-Net'], ['sacn', 'sACN']], ui.dmxInProto, v => setCtlIn({ dmxInProto: v, dmxInUni: ui.dmxInUni }))),
      row('Universe', numInput(uni, 'v', { int: true, min: sacn ? 1 : 0, max: sacn ? 63999 : 32767, aria: 'DMX in universe', onCommit: () => setCtlIn({ dmxInUni: uni.v - (sacn ? 1 : 0) }) })), state, other] : null);
}
// The OSC addresses that need no learning, for this project
function oscHelp() {
  const D = uiDocNow(), close = () => bg.remove();
  const bg = h('div', { class: 'modal-bg', onclick: e => { if (e.target === bg) close(); } },
    h('div', { class: 'modal wide oschelp', role: 'dialog', 'aria-label': 'OSC addresses' },
      h('header', null, 'OSC addresses'),
      h('div', { class: 'mb' },
        h('p', null, `Send to ${thisComputer()}, port ${ui.oscPort}. Any address can be learnt: press Learn, send it, then click what it should move. These work without learning; a zone, scene, playlist, cue list or timeline by its name or its number from 1.`),
        h('div', { class: 'oscl' }, oscAddresses().map(([a, d]) => h('div', { class: 'oscr' }, h('code', null, a), h('span', null, d))))),
      h('footer', null, h('button', { class: 'btn primary', type: 'button', onclick: close }, 'OK'))));
  D.body.append(bg);
}

/* ---------- what the MIDI window shows ---------- */
function renderMidiWindow(D) {
  midiSig = midiTabSig(); midiLogShown = null;
  const L = midi.learn, n = midi.ports.filter(p => p.state !== 'disconnected').length;
  const on = ctlOn(), shows = ctlProtos();
  const head = h('header', { class: 'mwhead' },
    h('span', { class: 'mwtitle', html: $('#btnMidi svg').outerHTML }, 'Control'),
    on ? h('button', { class: 'btn learn' + (L.on ? ' on' : ''), type: 'button', 'aria-pressed': String(L.on), title: 'Learn: move a control, then choose what it should move. Esc stops.', onclick: () => midiSetLearn(!L.on) }, L.on ? 'Learning' : 'Learn') : null,
    on ? h('span', { class: 'mwhint' + (L.on ? ' on' : ''), title: midiHint().map(x => typeof x === 'string' ? x : x.textContent).join('') }, midiHint()) : h('span', { class: 'fill' }),
    // which inputs show, once there are two kinds or more
    on && shows.length > 1 ? h('div', { class: 'seg ctlshow', role: 'group', 'aria-label': 'Show the controls of' },
      [['all', 'All']].concat(shows.map(p => [p, CTL_NAMES[p]])).map(([v, l]) => h('button', { type: 'button', class: (ctlShown() === v ? 'on' : '') + (v === 'all' ? '' : ' p-' + v), 'data-show': v,
        onclick: () => { ui.ctlShow = v; savePrefs(); updateMidiUI(); } }, v === 'all' ? null : h('i', { class: 'pdot' }), l))) : null,
    on ? seg([['list', 'List'], ['bay', 'Patch bay']], ui.midiView === 'bay' ? 'bay' : 'list', v => { ui.midiView = v; bay.sel = null; savePrefs(); updateMidiUI(); }) : null,
    ui.midiOn && midi.status === 'ok' ? h('span', { class: 'pill' + (n ? ' ok' : ' warn') }, h('span', { class: 'dot' }), `${n} controller${n === 1 ? '' : 's'}`) : null,
    on ? gbtn({ icon: 'mapfile', text: 'Mappings', label: 'Mappings', cls: 'mwmaps', title: 'Mappings: save them to a file, load them from one, or remove them all', onclick: e => mapsMenu(e.currentTarget) }) : null,
    on ? h('button', { class: 'btn sm ghost', type: 'button', title: 'Stop listening to MIDI, OSC and DMX in on this computer', onclick: () => { setMidiOn(false); setCtlIn({ oscOn: false, dmxInOn: false }); } }, 'Turn off') : null);
  let body;
  if (!on) {
    body = h('div', { class: 'midipanel off' }, h('div', { class: 'moff' },
      h('p', null, 'Play this project from a MIDI controller, an OSC app (TouchOSC, QLab, Resolume, TouchDesigner…) or a lighting desk: their faders, knobs and buttons can move the master, blackout and the zones\' levels, and play scenes, playlists and cue lists.'),
      h('div', { class: 'mofbtns' }, h('button', { class: 'btn primary', type: 'button', onclick: () => setMidiOn(true) }, 'Turn MIDI on'),
        h('button', { class: 'btn', type: 'button', onclick: () => setCtlIn({ oscOn: true }) }, 'Turn OSC on'),
        h('button', { class: 'btn', type: 'button', onclick: () => setCtlIn({ dmxInOn: true }) }, 'Turn DMX in on')),
      h('p', { class: 'note' }, 'The browser may ask whether nouPix can use your MIDI devices.')));
  } else if (ui.midiView === 'bay') body = bayView();
  else body = h('div', { class: 'midipanel' + (ui.midiMon ? '' : ' monshut') }, midiPorts(), midiMaps(), midiMonitor());
  // every column keeps where it was scrolled to (the list, the bay's columns, the monitor): built again after a
  // change or a message, the row under the pointer stays under it
  const where = c => (c.id ? '#' + c.id : '.' + [...c.classList].join('.'));
  const scrolled = $$('.bcol, .mcol, .mmon', D).map(c => [where(c), c.scrollTop]);
  // the messages showing stay: one said just now (Removed…, a mapping learnt) isn't lost to the change it tells of
  D.body.replaceChildren(head, body, on ? midiVc() : '', $('#toasts', D) || h('div', { class: 'toasts', id: 'toasts' }));
  for (const [k, top] of scrolled) { const c = $(k, D); if (c) c.scrollTop = top; }
  midiTabUpdate(D);
  if (ui.midiView === 'bay') midiWin.requestAnimationFrame(() => bayWires());   // once it is laid out
}
function midiPorts() {
  const known = (ui.midiVc ? [MIDI_VIRTUAL] : []).concat(midi.ports.map(p => p.name));
  for (const w of project.midi.maps) { const k = midiKeyParts(w.key); if (k && k.proto === 'midi' && !known.includes(k.port)) known.push(k.port); }
  const note = { asking: 'Asking for your MIDI devices… The browser may show a question at the top of the main window.',
    none: 'This browser has no MIDI: use Chrome or Edge, or the nouPix app.',
    blocked: 'MIDI was refused, or this computer has none. In Chrome, allow MIDI devices for this page (its site settings), then turn MIDI off and on again.',
    ok: midi.ports.length ? 'Plug controllers in or out at any time: each is found again by its name. On Windows a MIDI port works in one program at a time.' : 'No MIDI controller found: plug one in and it shows here.' }[midi.status] || '';
  return h('div', { class: 'mcol mports' }, h('h3', null, 'MIDI'), !ui.midiOn ? [h('p', { class: 'note' }, 'Off.'), h('button', { class: 'btn sm', type: 'button', onclick: () => setMidiOn(true) }, 'Turn MIDI on')] : [
    ...known.map(name => {
      const live = midiPortLive(name), on = midiPortOn(name);
      return h('label', { class: 'mport' + (live ? '' : ' gone'), title: on ? 'Listening. Untick to ignore it.' : 'Ignored. Tick to listen to it.' },
        h('span', { class: 'led', 'data-led': name }), h('span', { class: 'nm', title: name }, name,
          name === MIDI_VIRTUAL ? h('small', null, 'on screen') : live ? null : h('small', null, 'not plugged in')),
        h('input', { type: 'checkbox', checked: on, 'aria-label': 'Listen to ' + name,
          onchange: e => { const off = new Set(ui.midiOff || []); if (e.target.checked) off.delete(name); else off.add(name); ui.midiOff = [...off]; savePrefs(); updateMidiUI(); } }));
    }),
    note ? h('p', { class: 'note' + (midi.status === 'blocked' || midi.status === 'none' ? ' warn' : '') }, note) : null,
    midi.status === 'blocked' && midi.error ? h('p', { class: 'note' }, 'The browser says: ' + midi.error) : null,
    (midi.status === 'blocked' || midi.status === 'none') ? h('p', { class: 'note' }, 'The virtual controller, at the bottom of this window, works anyway.') : null],
    oscSection(), dmxInSection(),
    h('h3', { class: 'mmhead' }, 'Macros'), macrosPanel());
}
// What a mapping can drive, as a list: Master, Blackout, the crossfader, then each zone's level, scenes, next scene and playlists
// What a mapping drives, as a list; pick: what choosing does (by default the mapping drives that instead)
function midiTargetSelect(w, pick = to => midiSetMap(w.id, { to })) {
  const opt = (t, label) => h('option', { value: t, selected: w.to === t }, label);
  // the effects of the project (and the one this mapping drives), with the controls a MIDI control can move
  const ids = new Set(midiEffects());
  if (w.to.startsWith('p:')) ids.add(w.to.slice(2, w.to.indexOf(':', 2)));
  const fx = [...ids].map(srcById).filter(src => src && src.kind === 'isf');
  return h('select', { class: 'mtarget', 'aria-label': `What ${midiKeyFull(w.key)} drives`, title: 'What it drives', onchange: e => { if (e.target.value) pick(e.target.value); } },
    !w.to ? h('option', { value: '', selected: true }, 'Choose what it moves…') : midiTarget(w.to) ? null : h('option', { value: w.to, selected: true }, 'Missing: it was deleted'),
    opt('master', 'Master'), opt('blackout', 'Blackout'), opt('xf', 'X-Fader'), opt('tap', 'Tap tempo'),
    // All zones' macros, then (with two zones or more) each zone's own
    [''].concat(project.zones.filter(z => project.zones.length > 1 || w.to.startsWith(`mz:${z.id}:`)).map(z => z.id)).map(S => h('optgroup', { label: S ? `Macros · ${zoneById(S).name}` : 'Macros' },
      MACROS.map(d => (d.kind === 'color' ? MACRO_PARTS[macroScopeSet(S)[d.id].mode].map((p, i) => macroTarget(d.id, S, i)) : [macroTarget(d.id, S)]).map(t => opt(t, midiTargetLabel(t)))))),
    project.groups.length ? h('optgroup', { label: 'Groups' }, project.groups.map(g => opt('gr:' + g.id, groupName(g) + ' dimmer'))) : null,
    project.zones.slice().reverse().map(z => h('optgroup', { label: z.name },
      opt('z:' + z.id, z.name + ' level'),
      z.scenes.map(sc => opt(`sc:${z.id}:${sc.id}`, `${z.name} · ${sc.name}`)),
      z.scenes.length ? opt('nx:' + z.id, z.name + ' · next scene') : null,
      z.scenes.length ? opt('sv:' + z.id, z.name + ' · scene by value') : null,
      z.playlists.map(pl => [opt(`pl:${z.id}:${pl.id}`, `${z.name} · ${pl.name} (playlist)`), opt(`pn:${z.id}:${pl.id}`, `${z.name} · ${pl.name} · next step`), opt(`pv:${z.id}:${pl.id}`, `${z.name} · ${pl.name} · step by value`)]))),
    project.cueLists.length || project.timelines.length ? h('optgroup', { label: 'Cue lists and timelines' },
      project.cueLists.length ? opt('vm:cues', 'Cue lists master') : null, project.cueLists.map(L => [opt('cl:' + L.id, L.name + ' · GO'), opt('clb:' + L.id, L.name + ' · Back'), opt('cv:' + L.id, L.name + ' · cue by value')]),
      project.timelines.length ? opt('vm:tl', 'Timelines master') : null, project.timelines.map(T => opt('tlp:' + T.id, T.name + ' · play'))) : null,
    fx.map(src => h('optgroup', { label: src.name + ' (effect)' }, controlsOf(src).map(i => `p:${src.id}:${i.NAME}`).filter(t => midiTarget(t)).map(t => opt(t, midiTargetLabel(t))))));
}
// How a mapping moves what it drives, as buttons: Pickup or Jump for a fader or knob on a fader; Toggle (full, then
// off) or Hold (full while held) for a pad on a fader, and for anything on or off (Follow for a fader or knob); for
// what a press plays, nothing to choose. Null for a mapping whose target is gone.
function midiHow(w) {
  const T = midiTarget(w.to), k = midiKeyParts(w.key);
  if (!T) return null;
  const seg = (key, opts, now = w[key]) => h('span', { class: 'seg mini' }, opts.map(([v, label, tip]) => h('button', { type: 'button', class: now === v ? 'on' : '', title: tip, onclick: () => midiSetMap(w.id, { [key]: v }) }, label)));
  if (T.kind === 'pick') return seg('step', [[1, 'Value = number', 'Value 1 the first, 2 the second…; 0 nothing'], [5, 'Steps of 5', '1–5 the first, 6–10 the second…; 0 nothing']], w.step === 5 ? 5 : 1);
  // a DMX channel on something played or switched: where it fires, typed
  if (k.proto === 'dmx' && !(T.kind === 'fader' && k.type !== 'note')) return h('span', { class: 'mhow' }, midiHowSeg(w, T, k, seg), dmxAtInput(w));
  return midiHowSeg(w, T, k, seg);
}
function dmxAtInput(w) {
  const at = ctlAt(w);
  return h('label', { class: 'mat', title: `It plays when the channel reaches ${at}, and again once it has gone back below ${at - Math.min(25, at - 1)}. 255: only at full.` }, 'at',
    h('input', { type: 'number', min: 1, max: 255, value: at, 'aria-label': 'Fires at', onchange: e => { const v = Math.round(+e.target.value); if (v >= 1 && v <= 255) midiSetMap(w.id, { at: v }); else e.target.value = at; } }));
}
function midiHowSeg(w, T, k, seg) {
  if (T.kind === 'fader' && k.type !== 'note') return seg('takeover', [['pickup', 'Pickup', 'It follows once the fader reaches it'], ['jump', 'Jump', 'It goes where the fader is at once']]);
  if (T.kind === 'fader') return seg('mode', [['toggle', 'Toggle', 'Each press: full, then off'], ['hold', 'Hold', 'Full while held, off when let go'], ['flash', 'Flash', 'Full while held, back where it was when let go']]);
  if (T.kind === 'toggle') return seg('mode', [['toggle', 'Toggle', 'Each press turns it on or off'], k.type !== 'note' ? ['hold', 'Follow', 'On while the control is up: a fader past the middle, a button held or latched'] : ['hold', 'Hold', 'On while held'],
    ['flash', 'Flash', 'On while held, back as it was when let go']]);
  return seg('mode', [['toggle', 'Press', 'A press plays it'], ['flash', 'Flash', 'Plays while held (with its fade); let go and what played before comes back']]);
}
function midiMaps() {
  const maps = project.midi.maps.filter(w => ctlShows(w.key));
  const ports = new Set(maps.map(w => midiKeyParts(w.key)).filter(k => k.proto === 'midi').map(k => k.port));
  const keyAt = new Map(midiKeyOrder(maps.map(w => w.key)).map((k, i) => [k, i]));   // in the controls' order
  const rows = maps.slice().sort((a, b) => keyAt.get(a.key) - keyAt.get(b.key)).map(w => {
    const k = midiKeyParts(w.key), T = midiTarget(w.to);
    return h('div', { class: 'mmap p-' + k.proto + (T ? '' : ' missing'), 'data-map': w.id, title: k.port },
      h('span', { class: 'mk' }, midiKeyFull(w.key), ports.size > 1 && k.proto === 'midi' ? h('small', null, k.port) : null),
      midiTargetSelect(w),
      midiHow(w) || h('span'),
      // the control's value, and on Pickup, until it has picked up: the mark it has to reach
      h('span', { class: 'cval' }, h('i', { class: 'cbar' }), h('i', { class: 'cpick', hidden: true })),
      h('button', { class: 'x', type: 'button', title: 'Remove this mapping', 'aria-label': `Remove ${midiKeyFull(w.key)} to ${T ? T.label : 'missing'}`, onclick: () => midiDisconnect(w.id) }, icon('x')));
  });
  // learning: the control just moved, at the top, with its list to choose what it moves
  const key = midi.learn.on && midi.learn.pending;
  const fresh = key ? h('div', { class: 'mmap new p-' + ctlProto(key), title: midiKeyParts(key).port }, h('span', { class: 'mk' }, midiKeyFull(key), h('small', null, 'new')),
    midiTargetSelect({ key, to: '' }, to => midiConnect(key, to)), h('span', { class: 'muted' }, 'or click it')) : null;
  return h('div', { class: 'mcol mmaps' }, h('h3', null, maps.length ? `Mappings · ${maps.length}` : 'Mappings'),
    h('div', { class: 'mlist' }, fresh, ...rows, maps.length || key ? null : project.midi.maps.length ? null : h('p', { class: 'note' }, 'None yet: press Learn, move a control, then choose what it moves.'), ctlHiddenNote()));
}
// The monitor folds to its heading
function midiMonitor() {
  const open = !!ui.midiMon;
  return h('div', { class: 'mcol mmoncol' },
    h('h3', null, h('button', { class: 'mfold' + (open ? ' open' : ''), type: 'button', 'aria-expanded': String(open), title: open ? 'Fold the monitor' : 'Show every message', onclick: () => { ui.midiMon = !open; savePrefs(); updateMidiUI(); } }, icon('chev'), 'Monitor'),
      h('span', { class: 'fill' }), open ? h('button', { class: 'btn sm ghost', type: 'button', onclick: () => { midi.log = []; midiLogShown = null; updateMidiUI(); } }, 'Clear') : null),
    open ? h('div', { class: 'mmon', id: 'midiMon' }) : null);
}
// How lit a mapping is: 1 while its control moves, fading to 0 over half a second after it stops. While any is still
// fading, the MIDI window is brought up to date again, so it fades smoothly.
let midiFadeT = 0;
function midiHeat(w) {
  const age = performance.now() - (w._hit || -1e9), heat = age < 120 ? 1 : Math.max(0, 1 - (age - 120) / 500);
  if (heat > 0 && !midiFadeT) midiFadeT = setTimeout(() => { midiFadeT = 0; updateMidiUI(); }, 40);
  return heat;
}
// What changes with each message: the bars of the mapped controls, the controllers' lights, the monitor
function midiTabUpdate(D) {
  for (const b of macroBinders) b();
  if ($('.bay', D)) bayUpdate(D);
  for (const el of $$('.mmap', D)) {
    const w = project.midi.maps.find(x => x.id === el.dataset.map), c = w && midiControlOf(w), bar = el.querySelector('.cbar'), pick = el.querySelector('.cpick');
    if (bar) bar.style.width = c ? c.last * 100 + '%' : '0';
    if (pick) {
      const T = w && midiTarget(w.to), wait = !!(T && T.kind === 'fader' && w.takeover === 'pickup' && midiKeyParts(w.key).type !== 'note' && !midiPicked(w));
      pick.hidden = !wait;
      if (wait) { pick.style.left = T.get() * 100 + '%'; el.title = `Pickup: ${T.label} is at ${Math.round(T.get() * 100)} %. Move the control to the white mark and it follows from there.`; }
      else if (el.title.startsWith('Pickup')) el.title = midiKeyParts(w.key).port;
    }
    el.style.setProperty('--heat', w ? midiHeat(w).toFixed(2) : 0);
  }
  for (const t of $$('.vtrack', D)) {
    const v = vcVals.get(+t.dataset.i) || 0, x = v / 127;
    t.querySelector('.vcap').style.bottom = `calc(8px + ${x} * (100% - 16px))`; t.querySelector('.vfill').style.height = `calc(${x} * (100% - 16px))`;
    // the value as it goes out: MIDI's 0–127, OSC's 0–1, DMX's 0–255
    const m = vcMode();
    t.setAttribute('aria-valuenow', v); t.parentElement.querySelector('.v').textContent = m === 'osc' ? (v / 127).toFixed(2) : m === 'dmx' ? Math.round(v / 127 * 255) : v;
  }
  for (const p of $$('.vpad', D)) p.classList.toggle('down', vcDown.has(+p.dataset.i));
  const e0 = midi.log[0];
  if (e0 && e0 !== midiLogShown) { const led = $(`.led[data-led="${CSS.escape(e0.port)}"]`, D); if (led) { led.classList.add('on'); clearTimeout(led._t); led._t = setTimeout(() => led.classList.remove('on'), 90); } }
  const mon = $('#midiMon', D);
  if (!mon || midiLogShown === e0) { midiLogShown = e0; return; }
  midiLogShown = e0;
  mon.replaceChildren(...(midi.log.length ? midi.log.slice(0, 60).map(e => h('div', { class: 'mrow' + (e.port === CTL_PORTS.osc ? ' p-osc' : e.port === CTL_PORTS.dmx ? ' p-dmx' : '') },
    h('span', { class: 't' }, e.time.toFixed(2)), h('span', { class: 'm', title: e.port }, e.text), h('span', { class: 'v' }, e.val),
    h('span', { class: 'd' + (e.to.length ? ' go' : e.note === 'learnt' ? ' learnt' : '') }, e.to.length ? '→ ' + e.to.join(', ') : e.note)))
    : [h('p', { class: 'note' }, 'No messages yet.')]));
}

/* ---------- the virtual controller ---------- */
// A controller on screen, for trying a show without one: 8 faders and 8 pads (also keys 1 to 8 in the window) that
// send MIDI (on a port called Virtual controller), OSC or DMX in, as chosen in its head (ui.vcMode). Each fader's and
// pad's address is this computer's and can be changed by clicking its name (ui.vcSet): a CC or note and the channel,
// any OSC address (/noupix/… ones too), a DMX channel on the universe DMX in listens to. It folds to its heading.
const VC_N = 8, VC_MODES = ['midi', 'osc', 'dmx'];
const VC_DEFAULT = {
  midi: { ch: 1, f: [21, 22, 23, 24, 25, 26, 27, 28], p: [36, 37, 38, 39, 40, 41, 42, 43] },
  osc: { f: [1, 2, 3, 4, 5, 6, 7, 8].map(i => '/vc/fader/' + i), p: [1, 2, 3, 4, 5, 6, 7, 8].map(i => '/vc/pad/' + i) },
  dmx: { f: [1, 2, 3, 4, 5, 6, 7, 8], p: [9, 10, 11, 12, 13, 14, 15, 16] },
};
const VC_PADS = VC_DEFAULT.midi.p;   // the pads' notes at first (keys 1 to 8 play pads 1 to 8 whatever they send)
const vcVals = new Map([...Array(VC_N).keys()].map(i => [i, 0])), vcDown = new Set();   // by fader, 0 to 127; pads held
let vcHeld = false;   // a fader held or a name typed in: the window isn't built again under the pointer
const vcMode = () => (VC_MODES.includes(ui.vcMode) ? ui.vcMode : 'midi');
const vcOkAddr = v => typeof v === 'string' && OSC_KEY.test('osc:' + v);
const vcInt = (lo, hi) => v => Number.isInteger(v) && v >= lo && v <= hi;
// The addresses as set, repaired: anything missing or wrong is its default
function vcSet() {
  const s = isObj(ui.vcSet) ? ui.vcSet : {}, d = VC_DEFAULT, part = k => (isObj(s[k]) ? s[k] : {});
  const list = (a, def, ok) => def.map((x, i) => (Array.isArray(a) && ok(a[i]) ? a[i] : x));
  const fixed = {
    midi: { ch: vcInt(1, 16)(part('midi').ch) ? part('midi').ch : 1, f: list(part('midi').f, d.midi.f, vcInt(0, 127)), p: list(part('midi').p, d.midi.p, vcInt(0, 127)) },
    osc: { f: list(part('osc').f, d.osc.f, vcOkAddr), p: list(part('osc').p, d.osc.p, vcOkAddr) },
    dmx: { f: list(part('dmx').f, d.dmx.f, vcInt(1, 512)), p: list(part('dmx').p, d.dmx.p, vcInt(1, 512)) },
  };
  // the same object while nothing needed repairing, so what holds it (a field being typed in) writes into the real one
  if (JSON.stringify(fixed) !== JSON.stringify(ui.vcSet)) ui.vcSet = fixed;
  return ui.vcSet;
}
// The control a fader ('f') or pad ('p') is, as the mappings know it
function vcKey(kind, i) {
  const S = vcSet(), m = vcMode(), a = S[m][kind][i];
  return m === 'osc' ? 'osc:' + a : m === 'dmx' ? `dmx:${ui.dmxInUni}:${a}` : `midi:${MIDI_VIRTUAL}:${S.midi.ch}:${kind === 'f' ? 'cc' : 'note'}:${a}`;
}
const vcName = (kind, i) => { const S = vcSet(), m = vcMode(), a = S[m][kind][i]; return m === 'osc' ? a : m === 'dmx' ? 'Ch ' + a : (kind === 'f' ? 'CC ' : 'Note ') + a; };
const vcLabel = key => midiMapsFor(key).map(w => midiTargetLabel(w.to)).join(', ') || '—';
// What a fader or pad sends, in the protocol chosen: as a real controller, an OSC app or a desk would
function vcSend(kind, i, v, on) {
  const S = vcSet(), m = vcMode(), a = S[m][kind][i];
  if (m === 'midi') midiIn(kind === 'f' ? { port: MIDI_VIRTUAL, ch: S.midi.ch, type: 'cc', num: a, val: v } : { port: MIDI_VIRTUAL, ch: S.midi.ch, type: on ? 'on' : 'off', num: a, val: on ? 100 : 0 });
  else if (m === 'osc') oscIn(a, [kind === 'f' ? Math.round(v / 127 * 1000) / 1000 : on ? 1 : 0], MIDI_VIRTUAL);
  else dmxIn({ uni: ui.dmxInUni, from: MIDI_VIRTUAL, ch: [[a, kind === 'f' ? Math.round(v / 127 * 255) : on ? 255 : 0]] });
}
function vcFader(i, v) {
  v = clamp(Math.round(v), 0, 127);
  if (v === vcVals.get(i)) return;
  vcVals.set(i, v);
  vcSend('f', i, v);
}
function vcPad(i, on) {
  if (vcDown.has(i) === on) return;
  if (on) vcDown.add(i); else vcDown.delete(i);
  vcSend('p', i, 0, on);
}
function setVc(patch) { Object.assign(ui, patch); vcSet(); savePrefs(); updateMidiUI(); }
// A fader's or pad's name, clicked: typed in place (Enter keeps it, Esc leaves it as it was)
function vcEdit(el, kind, i) {
  const m = vcMode(), S = vcSet(), was = S[m][kind][i];
  const inp = h('input', { class: 'vcin', type: m === 'osc' ? 'text' : 'number', value: was, 'aria-label': `${kind === 'f' ? 'Fader' : 'Pad'} ${i + 1}'s ${m === 'osc' ? 'address' : m === 'dmx' ? 'channel' : kind === 'f' ? 'CC' : 'note'}`,
    min: m === 'dmx' ? 1 : 0, max: m === 'dmx' ? 512 : 127, spellcheck: false });
  let done = false;
  const end = keep => {
    if (done) return; done = true; vcHeld = false;
    let v = m === 'osc' ? inp.value.trim() : Math.round(+inp.value);
    if (m === 'osc' && v && !v.startsWith('/')) v = '/' + v;
    const ok = m === 'osc' ? vcOkAddr(v) : m === 'dmx' ? vcInt(1, 512)(v) : vcInt(0, 127)(v);
    if (keep && ok && v !== was) { vcSet()[m][kind][i] = v; setVc({}); return; }
    if (keep && !ok) toast(m === 'osc' ? 'An OSC address starts with / and has no spaces.' : m === 'dmx' ? 'A channel from 1 to 512.' : 'A number from 0 to 127.', 'warn');
    updateMidiUI(); el.hidden = false; inp.remove();
  };
  inp.addEventListener('keydown', e => { e.stopPropagation(); if (e.key === 'Enter') end(true); else if (e.key === 'Escape') end(false); });
  inp.addEventListener('blur', () => end(true));
  inp.addEventListener('pointerdown', e => e.stopPropagation());
  vcHeld = true; el.hidden = true; el.after(inp); inp.focus(); inp.select();
}
function midiVc() {
  const open = !!ui.midiVc, m = vcMode(), S = vcSet();
  const where = m === 'midi' ? null : m === 'osc' ? 'Click a name to change its address: any OSC address, /noupix/… too.' : `Channels of DMX in's universe ${dmxUniLabel(ui.dmxInUni).slice(1)}. Click a name to change it.`;
  const head = h('div', { class: 'vchead' },
    h('button', { class: 'mfold' + (open ? ' open' : ''), type: 'button', 'aria-expanded': String(open), title: open ? 'Fold the virtual controller' : 'Show the virtual controller',
      onclick: () => { ui.midiVc = !open; savePrefs(); updateMidiUI(); } }, icon('chev'), 'Virtual controller'),
    open ? h('div', { class: 'seg vcmode', role: 'group', 'aria-label': 'The virtual controller sends' }, VC_MODES.map(k => h('button', { type: 'button', class: (k === m ? 'on' : '') + ' p-' + k, 'data-mode': k,
      onclick: () => setVc({ vcMode: k }) }, h('i', { class: 'pdot' }), CTL_NAMES[k]))) : null,
    open && m === 'midi' ? h('label', { class: 'vcch' }, 'Channel', h('input', { type: 'number', min: 1, max: 16, value: S.midi.ch, 'aria-label': 'Virtual controller channel',
      oninput: e => { const c = Math.round(+e.target.value); if (vcInt(1, 16)(c) && c !== vcSet().midi.ch) { vcSet().midi.ch = c; savePrefs(); } },
      onchange: () => updateMidiUI() })) : null,
    h('span', { class: 'note' }, !open ? 'To try a show without a controller' : where || 'Click a name to change its CC or note. Keys 1–8 play the pads.'),
    open ? h('span', { class: 'fill' }) : null,
    open && JSON.stringify(S[m]) !== JSON.stringify(VC_DEFAULT[m]) ? h('button', { class: 'linkbtn', type: 'button', onclick: () => { ui.vcSet[m] = JSON.parse(JSON.stringify(VC_DEFAULT[m])); setVc({}); } }, 'Reset addresses') : null);
  if (!open) return h('section', { class: 'vc' }, head);
  const nameEl = (kind, i) => {
    const el = h('span', { class: 'nm vced', title: 'Click to change it', tabindex: 0 }, vcName(kind, i));
    el.addEventListener('pointerdown', e => e.stopPropagation());
    el.addEventListener('click', e => { e.stopPropagation(); vcEdit(el, kind, i); });
    el.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); vcEdit(el, kind, i); } });
    return el;
  };
  const faders = [...Array(VC_N).keys()].map(i => {
    const track = h('div', { class: 'vtrack', tabindex: 0, role: 'slider', 'aria-label': `Fader ${i + 1}, ${vcName('f', i)}`, 'aria-valuemin': 0, 'aria-valuemax': 127, 'data-i': i },
      h('i', { class: 'vfill' }), h('i', { class: 'vcap' }));
    const at = y => { const r = track.getBoundingClientRect(); return (1 - clamp((y - r.top - 8) / (r.height - 16), 0, 1)) * 127; };
    const up = () => { if (vcHeld) { vcHeld = false; updateMidiUI(); } };
    track.addEventListener('pointerdown', e => { vcHeld = true; track.setPointerCapture(e.pointerId); vcFader(i, at(e.clientY)); });
    track.addEventListener('pointermove', e => { if (vcHeld && track.hasPointerCapture(e.pointerId)) vcFader(i, at(e.clientY)); });
    for (const t of ['pointerup', 'pointercancel', 'lostpointercapture']) track.addEventListener(t, up);
    track.addEventListener('wheel', e => { e.preventDefault(); vcFader(i, vcVals.get(i) + (e.deltaY < 0 ? 4 : -4)); }, { passive: false });
    track.addEventListener('keydown', e => { const d = { ArrowUp: 1, ArrowDown: -1, PageUp: 10, PageDown: -10 }[e.key]; if (d) { e.preventDefault(); vcFader(i, vcVals.get(i) + d * (e.shiftKey ? 10 : 1)); } });
    const tg = vcLabel(vcKey('f', i));
    return h('div', { class: 'vf' }, h('span', { class: 'v' }), track, nameEl('f', i), h('span', { class: 'tg', title: tg }, tg));
  });
  // a pad sounds while held; its release is heard wherever the pointer goes (the window may be built again meanwhile)
  const pads = [...Array(VC_N).keys()].map(i => {
    const tg = vcLabel(vcKey('p', i));
    const el = h('div', { class: 'vpad', role: 'button', tabindex: -1, 'data-i': i, 'aria-label': `Pad ${i + 1}, ${vcName('p', i)}` },
      h('span', { class: 'nk' }, String(i + 1)), h('span', { class: 'tg', title: tg }, tg));
    el.addEventListener('pointerdown', e => {
      e.preventDefault();
      vcPad(i, true);
      const win = el.ownerDocument.defaultView, off = () => { vcPad(i, false); win.removeEventListener('pointerup', off); win.removeEventListener('pointercancel', off); };
      win.addEventListener('pointerup', off); win.addEventListener('pointercancel', off);
    });
    return h('div', { class: 'vpw' }, el, nameEl('p', i));   // its name under it, as a fader's: the pad itself is for hitting
  });
  return h('section', { class: 'vc open p-' + m }, head, h('div', { class: 'vcbody' }, h('div', { class: 'vfaders' }, faders), h('div', { class: 'vpads' }, pads)));
}

/* ---------- learning, the button ---------- */
// While learning, a touch on something MIDI can drive picks it, and does nothing else (a scene doesn't play, a
// slider doesn't move)
const midiPickEl = e => midi.learn.on && e.target.closest && !e.target.closest('.mfold') && e.target.closest('[data-midi]');
// While learning, a touch on anything marked data-midi picks it, and does nothing else (a slider stays where it was)
function midiCapture(doc) {
  doc.addEventListener('pointerdown', e => {
    const el = midiPickEl(e);
    if (!el) return;
    e.preventDefault(); e.stopPropagation();
    if (e.target.type === 'range') e.target._midiKeep = e.target.value;
    midiLearnTarget(el.dataset.midi, e.altKey);
  }, true);
  for (const t of ['click', 'dblclick', 'input', 'change']) doc.addEventListener(t, e => {
    if (!midiPickEl(e)) return;
    e.preventDefault(); e.stopPropagation();
    if (e.target._midiKeep != null) e.target.value = e.target._midiKeep;
  }, true);
}
function initMidiUI() {
  if (ui.dockTab === 'midi') ui.dockTab = 'scenes';   // MIDI was a tab of the dock before it had its window
  if (REMOTE_CLIENT) return;
  $('#btnMidi').addEventListener('click', () => {
    const first = !ui.midiOn;
    openMidiWindow();
    if (first) setMidiOn(true);
  });
  document.body.append(h('div', { class: 'midibar', id: 'midiLearnBar', hidden: true, role: 'status' }, h('span'),
    h('button', { class: 'btn sm', type: 'button', onclick: () => midiSetLearn(false) }, 'Stop learning')));
  midiCapture(document);
  addEventListener('keydown', e => { if (e.key === 'Escape' && midi.learn.on && !typingIn(e.target) && !$('.menu')) midiSetLearn(false); });
}
