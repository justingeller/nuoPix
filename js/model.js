// nouPix · js/model.js
// The project and its parts: constants and defaults, the project and ui state, factories (newFixture, newZone,
// newController…), groups, the selection, look-ups by id, saved preferences. Uses util.

/* ---------- constants, state, factories ---------- */
// The colours a group, a zone or a scene can be given (none at first: nothing gets one unless the user gives it).
// Saturated, and none of them red or yellow, which the interface keeps for what acts and for MIDI. A group's shows on
// its fixtures, a zone's on its scenes' edge, a scene's on its mark while it plays.
const TAGS = ['#2f7bff', '#00c2ff', '#00d68f', '#8fe000', '#ff8a00', '#ff2fd1', '#9b5cff', '#ff5c8a'];
const isTag = c => typeof c === 'string' && /^#[0-9a-f]{6}$/i.test(c);
const ORDERS = ['RGB', 'RBG', 'GRB', 'GBR', 'BRG', 'BGR', 'RGBW', 'GRBW', 'WRGB', 'W', 'WC', 'CW'];
// Tunable white: two channels a pixel, warm (W) and cold (C), in either order. The content's colour picks the mix:
// reds and oranges the warm channel, teals and blues the cold one, white and greys both (twMix, twBias; outputTunable)
const isTunable = o => o === 'WC' || o === 'CW';
// What a colour order is, in words, for the lists that offer them
const orderLabel = o => (o === 'WC' ? 'Warm, Cold  (tunable white)' : o === 'CW' ? 'Cold, Warm  (tunable white)' : o + (o.length === 4 ? '  (RGBW)' : o === 'W' ? '  (mono)' : ''));
// The light of each channel of a tunable white fixture, as the stage shows it
const TW_WARM = [255, 165, 80], TW_COLD = [200, 222, 255];
const TYPE_LABEL = { line: 'Line', circle: 'Circle', matrix: 'Matrix', path: 'Path', dot: 'Dot' };
// Dimming curves: how a pixel's level (its content after the fixture's dimmer and trims and the master) becomes its
// DMX value. Gamma works on every fixture; the others need 16-bit fixtures, whose fine channel keeps the low end
// smooth where 8 bits would jump between the first few levels.
const CURVES = [['gamma', 'Gamma'], ['linear', 'Linear'], ['square', 'Square law'], ['invsquare', 'Inverse square'], ['scurve', 'S curve']];
const CURVE_IDS = new Set(CURVES.map(c => c[0]));
const CURVE_NOTES = {
  gamma: 'Corrects the LEDs: about 2.2 to 2.8 for most pixels, 1 for none.',
  linear: 'Output follows the level exactly.',
  square: 'Slow start, like a square-law dimmer: fine control at the low end.',
  invsquare: 'Fast start: low levels come up quickly, the top end changes little.',
  scurve: 'Slow at both ends and quicker in the middle: smooth starts and finishes.',
};
// The curves with a Strength slider: 100 % is the classic curve, 0 % a straight line, 200 % a stronger one
const CURVE_STRENGTH = new Set(['square', 'invsquare', 'scurve']);
const fxBits = f => (f.bits === 16 ? 16 : 8);
// The curve a fixture uses: an 8-bit fixture always uses gamma
const fxCurve = f => (f.bits === 16 && CURVE_IDS.has(f.curve) ? f.curve : 'gamma');
// The setting that shapes it: the gamma for gamma, the strength (0–2) for the others
const curveParam = f => (fxCurve(f) === 'gamma' ? f.gamma : f.strength);
const DEFAULT_SETTINGS = {
  compW: 1000, compH: 640, fps: 40, gamma: 1, master: 1, whiteMode: 'off',
  artSync: false, grid: 10, bridgeUrl: '', transition: 0.5, fade: 2,
  sacnPriority: 100, sacnMulticast: false,   // sACN's priority, and unicast or multicast (each controller has its protocol)
  sceneShots: true,   // a picture of the scene on each one stored or updated (new projects: on)
};
// Blend modes, in the order the mixer shader numbers them
const BLENDS = [['alpha', 'Alpha'], ['add', 'Add'], ['screen', 'Screen'], ['multiply', 'Multiply'], ['subtract', 'Subtract'], ['lighten', 'Lighten'], ['darken', 'Darken'], ['difference', 'Difference']];
const BLEND_IDX = Object.fromEntries(BLENDS.map(([k], i) => [k, i]));
// as the layer list shows them, short, so the layer's name keeps its room
const BLEND_SHORT = { multiply: 'Mult', subtract: 'Sub', lighten: 'Light', darken: 'Dark', difference: 'Diff' };
const BLEND_NOTES = {
  alpha: 'Covers the layers below as far as its opacity (and the source\'s own transparency) goes.',
  add: 'Adds its light to the layers below; black is invisible. Good for chases, comets and sparkles on top.',
  screen: 'Like Add, but brightens more gently where both are already bright.',
  multiply: 'White keeps what is below, black hides it. Put a Shape mask here to show the layers below only inside a shape.',
  subtract: 'Takes its light away from the layers below.',
  lighten: 'Keeps whichever is brighter: this layer or the layers below.',
  darken: 'Keeps whichever is darker: this layer or the layers below.',
  difference: 'Inverts the layers below where this layer is bright.',
};
let project = null;
const ui = {
  sel: new Set(), tool: 'select', view: { zoom: 1, x: 0, y: 0 }, fitted: false,
  outputOn: false, blackout: false, outputMode: 'content', hlMode: 'trace', pickPx: null, zone: null, layer: null, hoverSrc: null,
  showContent: true, contentOp: 0.35, showGuide: true, guideOp: 0.5, showGrid: true, snap: true, showLabels: true, showWiring: false, showZones: true,
  dockTab: 'patch', rightTab: 'inspector', rightHidden: false, leftHidden: false, scanOff: [], selCtrl: null, monitorKey: null, dockH: 250, dockCollapsed: false,
  // the cue lists' panel: the list shown, the cue picked (its editor open); the side column's tab (scenes or cues)
  cueList: null, cueSel: null,
  // the timeline shown, how wide a second is on it (px), the clip picked
  sceneSize: { bottom: 'm', left: 'm', right: 'm', window: 'm' }, tlId: null, tlZoom: 40, tlRowH: 50, tlAudioFold: false, tlZFold: [], tlSel: null, tlOpen: [],
  // where the bottom panel's Scenes, Cue list and Timeline are: 'bottom', or a tab of the 'left' or 'right' panel; the
  // moved tab open on each side (null: the side's own), and each side's width while one is open
  places: { scenes: 'bottom', cues: 'bottom', timeline: 'bottom' }, sideOpen: { left: null, right: null }, sideW: { left: 480, right: 520 },
  srcH: 0.42,   // the share of the left column the sources take (dragged on their top edge)
  hoverFx: null, hoverGroup: null, hoverPx: null, cursor: null, colorMode: 'wheel',
  // the Scenes panel's playlists: which one each zone shows open (zone id -> playlist id), the step being edited,
  // the zone whose + Add list is open, the playlist being renamed
  playlistOpen: {}, playlistRename: null,
  curveZoom: 'full',   // the fixture's dimming curve graph: 'full', or 'low' (the first 10 %)
  // MIDI on this computer: whether it is on, the ports switched off (by name), whether the MIDI window shows its
  // monitor and its virtual controller
  midiOn: false, midiOff: [], midiMon: false, midiVc: false, midiView: 'list', bayOpen: [],
  vcMode: 'midi', vcSet: null,   // what the virtual controller sends, and each fader's and pad's address (ui-midi.js)
  // OSC and DMX in on this computer (ctlin.js): on, the UDP port OSC listens on; on, Art-Net or sACN, the universe
  // a desk sends on (as nouPix counts it: sACN's shown one higher); which inputs the Control window shows ('all', 'midi'…: All at every start, kept
  // while nouPix runs, so a filter left on never makes controls look lost)
  oscOn: false, oscPort: 8000, dmxInOn: false, dmxInProto: 'artnet', dmxInUni: 0, ctlShow: 'all',
  // the parts of the macros opened ('color1', 'color2', 'shared'; 'links': what an effect follows, in its Parameters)
  macroOpen: [],
  theme: 'dark',   // the interface: 'dark' (black) or 'light' (white), on this computer
  autosave: false,   // every change written to the project's file too (project-io.js)
  updates: true, updateAt: 0, updateSkip: '',   // looking for a new version once a day; when it last looked; a version not to tell of (app.js)
};
const UI_PREFS = ['recDir', 'recOut', 'recExport', 'recTrig', 'patchHelped', 'tapSpace', 'hlMode', 'contentOp', 'showContent', 'guideOp', 'showGuide', 'showGrid', 'snap', 'showLabels', 'showWiring', 'showZones', 'dockTab', 'rightTab', 'dockH', 'dockCollapsed', 'places', 'sideOpen', 'sideW', 'sceneSize', 'tlZoom', 'tlRowH', 'tlAudioFold', 'srcH', 'rightHidden', 'leftHidden', 'scanOff', 'discFilter', 'colorMode', 'midiOn', 'midiOff', 'midiMon', 'midiVc', 'midiView', 'bayOpen', 'macroOpen', 'theme', 'autosave', 'updates', 'updateAt', 'updateSkip', 'tlZFold', 'vcMode', 'vcSet', 'oscOn', 'oscPort', 'dmxInOn', 'dmxInProto', 'dmxInUni', 'supportFirst', 'supportDays', 'supportLast', 'supportNext', 'supportNever',
  'tempoSrc', 'tempoIn', 'tempoTrim', 'tempoBpb', 'tempoOn', 'tempoBpm', 'tempoLo', 'tempoHi'];
let geomDirty = true, patchDirty = true;
const markGeom = () => { geomDirty = true; };
const markPatch = () => { patchDirty = true; };
function blankProject(name = 'Untitled') {
  // a new project gives RGBW fixtures their white from the colour (W = min(RGB), taken off RGB); a file without the
  // setting keeps it off (DEFAULT_SETTINGS), as it was made
  const settings = Object.assign(JSON.parse(JSON.stringify(DEFAULT_SETTINGS)), { whiteMode: 'sub' });
  return {
    format: 'noupix-project', version: 4, name, settings,
    fixtures: [], groups: [], controllers: [], sources: builtinSources(), zones: [newZone({ w: settings.compW, h: settings.compH, layers: [newLayer('b-rainbow')] })], guide: null,
    midi: { maps: [], order: [] }, macros: defaultMacros(), macroLinks: {},
    xfade: { on: false, a: '', b: '', x: 0, mode: 'mix', phone: false, own: true },
    cueLists: [], timelines: [], palettes: [], masters: { cues: 1, tl: 1 },
  };
}
// A MIDI mapping (midi.js): a control (key: midi:<port>:<channel>:cc|note:<number>) drives a target (to: master,
// blackout, xf (the crossfader), z:<zone>, sc:<zone>:<scene>, nx:<zone>, pl:<zone>:<playlist>, m:<macro>, p:<source>:<control>).
// takeover: pickup or jump, for a fader; mode: toggle or hold, for something that is on or off.
const MIDI_KEY = /^midi:(.*):(\d{1,2}):(cc|note):(\d{1,3})$/;
// Controls from OSC and DMX in go into the same mappings (ctlin.js): an OSC address (osc:/fader/3) or a channel of the
// universe DMX comes in on (dmx:<universe as nouPix counts it>:<channel 1–512>). The kind of a key is its protocol.
const OSC_KEY = /^osc:(\/[^\s#*,?[\]{}]{0,250})$/;
const DMX_KEY = /^dmx:(\d{1,5}):(\d{1,3})$/;
const ctlKeyOk = k => typeof k === 'string' && (MIDI_KEY.test(k) || OSC_KEY.test(k) || (DMX_KEY.test(k) && +DMX_KEY.exec(k)[2] >= 1 && +DMX_KEY.exec(k)[2] <= 512));
const ctlProto = k => (k.startsWith('osc:') ? 'osc' : k.startsWith('dmx:') ? 'dmx' : 'midi');
const newMidiMap = (key, to) => ({ id: uid(), key, to, takeover: 'pickup', mode: 'toggle' });
// A group is a named set of fixtures. Its fixtures stay next to each other in the list (and so in drawing
// order), where its first one is. One level only: no groups inside groups.
const groupById = id => project.groups.find(g => g.id === id);
// A fixture's colour: its group's, if the group has one ('' when none)
const fxTag = f => { const g = f.group != null && groupById(f.group); return g && g.tag ? g.tag : ''; };
const membersOf = (g, p = project) => p.fixtures.filter(f => f.group === g.id);
function normalizeGroups(p = project) {
  const known = new Set(p.groups.map(g => g.id)), placed = new Set(), out = [];
  for (const f of p.fixtures) if (f.group != null && !known.has(f.group)) delete f.group;
  for (const f of p.fixtures) {
    if (f.group == null) { out.push(f); continue; }
    if (placed.has(f.group)) continue;
    placed.add(f.group);
    for (const x of p.fixtures) if (x.group === f.group) out.push(x);
  }
  p.fixtures = out;
  p.groups = p.groups.filter(g => placed.has(g.id));   // a group with no fixtures left is gone
}
const groupName = g => g.name.trim() || 'Group';
// A group's dimmer, 0 to 1, over its fixtures' own (the file has it only when it is down)
const groupLevel = g => (g && g.level != null ? g.level : 1);
function nextGroupName() { let n = 1; while (project.groups.some(g => g.name === 'Group ' + n)) n++; return 'Group ' + n; }
// Selected groups whose fixtures are all selected count as one unit; the other selected fixtures one each
function selUnits(sel = selected()) {
  const units = [], seen = new Set(), inSel = new Set(sel.map(f => f.id)), groups = new Map(project.groups.map(g => [g.id, g])), members = new Map();
  for (const f of project.fixtures) if (f.group != null) { const m = members.get(f.group); if (m) m.push(f); else members.set(f.group, [f]); }
  for (const f of sel) {
    const g = f.group != null && groups.get(f.group);
    if (g) {
      if (seen.has(g.id)) continue;
      const m = members.get(g.id);
      if (m.every(x => inSel.has(x.id))) { seen.add(g.id); units.push({ g, list: m }); continue; }
    }
    units.push({ g: null, list: [f] });
  }
  return units;
}
// Clicking a fixture on the stage selects its whole group, unless the selection is already inside that group
// (after a double-click on one of its fixtures): then just the fixture clicked
function stagePick(f) {
  const g = f.group != null ? groupById(f.group) : null;
  if (!g) return [f.id];
  const ids = membersOf(g).map(x => x.id), mine = new Set(ids), n = ids.filter(id => ui.sel.has(id)).length;
  const inside = n > 0 && n < ids.length && [...ui.sel].every(id => mine.has(id));
  return inside ? [f.id] : ids;
}
// The group, when the selection is exactly one whole group of two or more fixtures
function wholeGroup(sel = selected()) { const u = selUnits(sel); return u.length === 1 && u[0].g && u[0].list.length > 1 ? u[0].g : null; }
function builtinSources() {
  return BUILTINS.map(b => ({ id: 'b-' + b.id, kind: b.kind || 'isf', builtin: b.id, name: b.name }));
}
// A layer plays one source. Parameters are kept per source, so switching back restores them.
function newLayer(src = null) { return { id: uid(), src, params: {}, opacity: 1, blend: 'alpha', on: true }; }
const cloneLayers = layers => JSON.parse(JSON.stringify(layers));
// Colour palettes: the show's colours, by name (project.palettes: [{ id, name, colors: [{ id, name, hex }] }]). A
// colour control linked to one (L.pal[source][key] = its id; the key a control's name, or 'colors.<id>' for a fixture's
// or a group's colour in Fixture Colors) takes that colour, and takes it again whenever it changes (paletteRepaint).
// Macros still act on top of it as the layer draws; a colour picked by hand ends the link (setPalLink(…, null)).
const hexRgb = s => [1, 3, 5].map(i => parseInt(s.slice(i, i + 2), 16) / 255);
function palColor(id, p = project) {
  for (const P of p.palettes || []) { const c = P.colors.find(c => c.id === id); if (c) return { P, c }; }
  return null;
}
const palLink = (L, src, key) => (L && L.pal && L.pal[src] && L.pal[src][key]) || null;
function setPalLink(L, src, key, id) {
  if (id) { L.pal = L.pal || {}; (L.pal[src] = L.pal[src] || {})[key] = id; return; }
  if (!L.pal || !L.pal[src]) return;
  delete L.pal[src][key];
  if (!Object.keys(L.pal[src]).length) delete L.pal[src];
  if (!Object.keys(L.pal).length) delete L.pal;
}
// Writes a colour at a link's place in a layer, keeping that control's own alpha (a see-through one comes out solid)
function palValue(L, src, key, rgb) {
  const q = L.params[src] = Object.assign({}, L.params[src] || {});
  const k = key.startsWith('colors.') ? key.slice(7) : null;
  const was = k ? (q.colors || {})[k] : q[key];
  const v = [rgb[0], rgb[1], rgb[2], Array.isArray(was) && was[3] > 0 ? was[3] : 1];
  if (k) { q.colors = Object.assign({}, q.colors || {}); q.colors[k] = v; } else q[key] = v;
}
// every layer of the project: playing in its zone, and in its zone's scenes
const allLayers = (p = project) => p.zones.flatMap(z => z.layers.concat(...z.scenes.map(sc => sc.layers)));
const palKeys = L => Object.entries(L.pal || {}).flatMap(([src, keys]) => Object.entries(keys).map(([key, id]) => ({ src, key, id })));
// A palette colour changed: every control linked to it takes it. How many controls that was.
function paletteRepaint(id, p = project) {
  const hit = palColor(id, p);
  if (!hit) return 0;
  const rgb = hexRgb(hit.c.hex);
  let n = 0;
  for (const L of allLayers(p)) for (const k of palKeys(L)) if (k.id === id) { palValue(L, k.src, k.key, rgb); n++; }
  return n;
}
// Where a palette colour is used: the scenes that link to it, and the layers playing now that do
function paletteUses(id, p = project) {
  let scenes = 0, live = 0;
  for (const z of p.zones) {
    for (const sc of z.scenes) if (sc.layers.some(L => palKeys(L).some(k => k.id === id))) scenes++;
    for (const L of z.layers) live += palKeys(L).filter(k => k.id === id).length;
  }
  return { scenes, live };
}
// A palette colour removed: what linked to it keeps its colour and links to nothing
function paletteForget(id, p = project) { for (const L of allLayers(p)) for (const k of palKeys(L)) if (k.id === id) setPalLink(L, k.src, k.key, null); }
// A zone is a rectangle of the canvas with its own layers, scenes and playlists; content is drawn to fit it.
// Zones later in the list are higher up and cover the ones below, as far as their opacity goes.
function newZone(props = {}) { return Object.assign({ id: uid(), name: 'Zone 1', tag: '', x: 0, y: 0, w: 1000, h: 640, opacity: 1, layers: [], scenes: [], scene: null, playlists: [], macros: defaultMacros() }, props); }
// A playlist plays some of its zone's scenes in turn (playlists.js). A step's fade null follows the playlist's,
// and the playlist's null follows each scene's own. end: 'loop', 'stop', or the id of the playlist to play next.
function newPlaylist(props = {}) { return Object.assign({ id: uid(), name: 'Playlist 1', steps: [], fade: null, end: 'loop', autoplay: false }, props); }
const newStep = (scene, time = 30, fade = null) => ({ id: uid(), scene, time, fade });
// A cue list (cues.js) is the project's: its cues go one after the other, each by GO or after the one before. A cue
// has a number and a name, and actions on zones: each plays one of the zone's scenes (scene: its id, '' keeps what
// plays) and/or takes its level somewhere (level 0..1, null keeps it), over fade seconds. After it (then): 'wait' for
// GO, 'next' cue by itself, or 'goto' the cue target, those two after wait seconds.
function newCueList(props = {}) { return Object.assign({ id: uid(), name: 'Cue list 1', cues: [] }, props); }
function newCue(props = {}) { return Object.assign({ id: uid(), num: '1', name: '', actions: [], then: 'wait', wait: 0, target: '' }, props); }
// An action is of a kind: 'scene' (scene, level) or 'param', a control of an effect the zone plays (src, ctl) taken to
// value; the action's fade takes it there from where it is.
// A timeline (timeline.js) is the project's: a track per zone of clips, each one of the zone's scenes from start for dur
// seconds, its level rising over fadeIn (or crossfading from the clip just before) and falling over fadeOut (unless one
// follows at once); audio tracks playing with it (audios, newTlAudio); the ruler in seconds or bars (grid, bpm);
// a loop: 'off', 'all' or the region a..b.
// A zone's track has lanes (lanes[zone], 1 at first; clip.lane 0 the lowest): where clips overlap, the highest shows.
function newTimeline(props = {}) { return Object.assign({ id: uid(), name: 'Timeline 1', length: 60, audios: [], grid: 'sec', bpm: 120, beat0: 0, markers: [], loop: { mode: 'off', a: 0, b: 8 }, tracks: {}, lanes: {} }, props); }
// An audio track: a file of the media library (name, media) from start on the timeline, trim seconds cut from the
// file's start, dur seconds of it (at most to the file's end); its volume, mute, and the volume's keys (curves: the
// level, as a clip's, t from its start)
const newTlAudio = (props = {}) => Object.assign({ id: uid(), name: '', start: 0, trim: 0, dur: 60, vol: 1 }, props);
const newClip = (scene, start, dur, props = {}) => Object.assign({ id: uid(), scene, start, dur, fadeIn: 1, fadeOut: 1, lane: 0 }, props);
const newCueAction = (zone, props = {}) => Object.assign({ zone, kind: 'scene', scene: '', level: null, fade: 2 }, props);
function clampZone(z, s = project.settings) {
  z.w = clamp(Math.round(z.w) || 1, 1, s.compW); z.h = clamp(Math.round(z.h) || 1, 1, s.compH);
  z.x = clamp(Math.round(z.x) || 0, 0, s.compW - z.w); z.y = clamp(Math.round(z.y) || 0, 0, s.compH - z.h);
}
// When the composition is resized, zones that covered all of it keep covering all of it
function fitZonesToCanvas(oldW, oldH) {
  for (const z of project.zones) {
    if (z.x === 0 && z.y === 0 && z.w === oldW && z.h === oldH) { z.w = project.settings.compW; z.h = project.settings.compH; }
    clampZone(z);
  }
}
// The fields of each fixture type and their defaults
const FIXTURE_FIELDS = {
  line: { x1: 0, y1: 0, x2: 200, y2: 0, pixels: 20 },
  circle: { cx: 0, cy: 0, r: 60, pixels: 36, start: 0, sweep: 360, ccw: false },
  matrix: { cx: 0, cy: 0, w: 160, h: 160, rot: 0, cols: 16, rows: 16, start: 'TL', dir: 'H', snake: true },
  path: { pts: [0, 0, 100, 0], closed: false, pixels: 20 },
  dot: { cx: 0, cy: 0, size: 24 },   // one big pixel (a PAR, a big pixel module): size is how big it is drawn
};
function newFixture(type, props = {}) {
  const f = {
    id: uid(), type, name: nextName(type), enabled: true, locked: false,
    order: 'RGB', reverse: false, dimmer: 1, trim: [1, 1, 1, 1], gamma: clampGamma(project.settings.gamma),
    bits: 8, curve: 'gamma', strength: 1,
  };
  if (FIXTURE_FIELDS[type]) Object.assign(f, JSON.parse(JSON.stringify(FIXTURE_FIELDS[type])));
  return Object.assign(f, props);
}
// The name of a copy: a number at the end goes up to the next one not taken ("Matrix 1" → "Matrix 2",
// "Matrix 10" → "Matrix 11", past any already used, keeping leading zeros); a name without one gets " 2".
function nextCopyName(name, taken) {
  const m = /^(.*?)(\d{1,15})$/.exec(name);
  const base = m ? m[1] : (name.trim() ? name.trimEnd() + ' ' : '');
  const width = m && m[2].length > 1 && m[2][0] === '0' ? m[2].length : 0;
  const mk = k => base + String(k).padStart(width, '0');
  let n = m ? parseInt(m[2], 10) + 1 : 2;
  while (taken.has(mk(n))) n++;
  return mk(n);
}
function nextName(type) {
  const label = TYPE_LABEL[type] || 'Fixture';
  const names = new Set(project.fixtures.map(f => f.name));
  let n = 1;
  while (names.has(label + ' ' + n)) n++;
  return label + ' ' + n;
}
// The channels a pixel of a controller's output takes, in Pixels mode: mono, RGB, RGBW, 16-bit RGB, 16-bit RGBW
const CH_PER_PX = [1, 2, 3, 4, 6, 8];
// A controller: its protocol (Art-Net or sACN, as the last one added), and its outputs, either a number of universes
// each (mode 'universes', upo) or a number of pixels each (mode 'pixels': pxOut pixels of chPx channels), from its
// start universe and start channel
function newController(props = {}) {
  const n = project.controllers.length, last = project.controllers[n - 1];
  const c = { id: uid(), name: 'Controller ' + String.fromCharCode(65 + (n % 26)), ip: '10.0.0.' + (50 + n), enabled: true, protocol: last ? last.protocol : 'artnet',
    mode: 'universes', outputs: 4, upo: 4, pxOut: 680, chPx: 3, startUniverse: n * 16, startCh: 1, split: false, chains: [] };
  Object.assign(c, props);
  ensureChains(c);
  return c;
}
function ensureChains(c) {
  c.outputs = clamp(Math.round(c.outputs) || 1, 1, 128);
  c.upo = clamp(Math.round(c.upo) || 1, 1, 64);
  c.startUniverse = clamp(Math.round(c.startUniverse) || 0, 0, 32767);
  c.protocol = c.protocol === 'sacn' || c.protocol === 'ddp' ? c.protocol : 'artnet';
  c.mode = c.mode === 'pixels' || c.mode === 'manual' ? c.mode : 'universes';
  // DDP is one run of channels from 0: by pixels (or manual), none skipped, no universes to start on
  if (c.protocol === 'ddp') { if (c.mode !== 'manual') c.mode = 'pixels'; c.split = true; c.startUniverse = 0; }
  c.pxOut = clamp(Math.round(c.pxOut) || 680, 1, 10000);
  c.chPx = CH_PER_PX.includes(+c.chPx) ? +c.chPx : 3;
  c.startCh = clamp(Math.round(c.startCh) || 1, 1, 512);
  fixOutputPlan(c);
  if (!Array.isArray(c.chains)) c.chains = [];
  // Manual: one list of fixtures, each at its own address; switching back puts them all on OUT 1
  if (c.mode === 'manual') { if (c.chains.length !== 1) c.chains = [c.chains.flat()]; return; }
  while (c.chains.length < c.outputs) c.chains.push([]);
  if (c.chains.length > c.outputs) c.chains.length = c.outputs;
}
// How a controller's outputs are laid out, beyond one count for all (absent: as before 1.7, nothing changes):
// same false: each output its own count (upos: universes, pxOuts: pixels; kept past the outputs, for when they come back);
// uniPlace (Universes): 'order' each after the one before, 'start' its first universe typed (outStarts), 'each' every
// universe typed (outUnis); pxPlace (Pixels): 'channel' on from the channel the one before ends at, 'universe' on a
// new universe, 'typed' its start typed (outAt: { u, ch }); from1: the device shows universe 0 as 1 (only what is shown).
const UNI_PLACES = ['order', 'start'], PX_PLACES = ['channel', 'universe', 'typed'];
function fixOutputPlan(c) {
  const int = (v, lo, hi, d) => { const n = Math.round(Number(v)); return Number.isFinite(n) ? clamp(n, lo, hi) : d; };
  if (c.same === false || c.same === true) { if (c.same) delete c.same; } else delete c.same;
  if ('upos' in c) { if (Array.isArray(c.upos)) c.upos = c.upos.slice(0, 128).map(v => int(v, 1, 64, c.upo)); else delete c.upos; }
  if ('pxOuts' in c) { if (Array.isArray(c.pxOuts)) c.pxOuts = c.pxOuts.slice(0, 128).map(v => int(v, 1, 10000, c.pxOut)); else delete c.pxOuts; }
  if ('uniPlace' in c && !UNI_PLACES.includes(c.uniPlace)) delete c.uniPlace;
  if ('pxPlace' in c && !PX_PLACES.includes(c.pxPlace)) delete c.pxPlace;
  if ('outStarts' in c) { if (Array.isArray(c.outStarts)) c.outStarts = c.outStarts.slice(0, 128).map(v => int(v, 0, 32767, null)); else delete c.outStarts; }
  if ('outUnis' in c) {
    // a universe typed: kept as it is, or dropped when it isn't one
    if (Array.isArray(c.outUnis)) c.outUnis = c.outUnis.slice(0, 128).map(l => (Array.isArray(l) ? l.map(Number).filter(v => Number.isInteger(v) && v >= 0 && v <= 32767).slice(0, 64) : []));
    else delete c.outUnis;
  }
  if ('uniAt' in c) {
    if (Array.isArray(c.uniAt)) c.uniAt = c.uniAt.slice(0, 128).map(a => (a && typeof a === 'object' && Number.isFinite(Number(a.u)) ? { u: int(a.u, 0, 32767, 0), ch: int(a.ch, 1, 512, 1) } : null));
    else delete c.uniAt;
  }
  if ('outAt' in c) {
    if (Array.isArray(c.outAt)) c.outAt = c.outAt.slice(0, 128).map(a => (a && typeof a === 'object' && Number.isFinite(Number(a.u)) ? { u: int(a.u, 0, 32767, 0), ch: int(a.ch, 1, 512, 1) } : null));
    else delete c.outAt;
  }
  if (c.from1) c.from1 = true; else delete c.from1;
  // the maker Discovery found it to be (a WLED patches by pixels only)
  if (!['advatek', 'enttec', 'digidot', 'madrix', 'spinode', 'wled'].includes(c.maker)) delete c.maker;
  else if (c.maker === 'wled' && c.mode === 'universes') c.mode = 'pixels';
}
const fxById = id => project.fixtures.find(f => f.id === id);
const ctrlById = id => project.controllers.find(c => c.id === id);
const srcById = id => project.sources.find(s => s.id === id);
const selected = () => project.fixtures.filter(f => ui.sel.has(f.id));
const ctrlLetter = c => String.fromCharCode(65 + (project.controllers.indexOf(c) % 26));

/* ---------- gamma ---------- */
const clampGamma = v => clamp(numOr(v, 1), 1, 3);

/* ---------- look-ups ---------- */
const zoneById = id => project.zones.find(z => z.id === id);
// The crossfader (project.xfade): while it is on, x sets the levels of two zones, A at 1 - x and B at x, and nothing
// else does; phone: the Remote page shows it too. Its two zones, while it is on and both are there; null otherwise.
function xfZones() {
  const X = project.xfade;
  if (!X || !X.on || X.a === X.b) return null;
  const a = zoneById(X.a), b = zoneById(X.b);
  return a && b ? [a, b] : null;
}
const xfDriven = z => { const p = xfZones(); return !!p && p.includes(z); };
// A zone's level as it shows: its own (its slider, MIDI, a phone) and, for A and B while the X-Fader is on, times the
// fader's share for it, so each zone's slider is the most it can reach and the X-Fader mixes within that
function zoneLevel(z) {
  const own = clamp(numOr(z.opacity, 1), 0, 1) * zoneRun(z), p = xfZones(), i = p ? p.indexOf(z) : -1;
  return i < 0 ? own : own * xfLevels(project.xfade.x, project.xfade.mode)[i];
}
// What a zone's level is multiplied by while it runs: the master of the Scenes panel's Cue lists or Timelines row
// while one of those plays it (z._by: 'cues', 'tl'; never saved), and a stop fading it out (z._stopping, cues.js)
function zoneRun(z) {
  let k = z._by && project.masters ? clamp(numOr(project.masters[z._by], 1), 0, 1) : 1;
  if (z._stopping) k *= clamp(1 - (clockT - z._stopping.start) / z._stopping.dur, 0, 1);
  return k;
}
// Its modes: how A's and B's levels go as it moves; each with a small graph of them, A's level and B's,
// from the fader's left to its right
const XF_MODES = [
  ['mix', 'Mix', 'Mix: A fades into B; where they cover the same lights, as bright all the way', 'M2 3 L20 12', 'M2 12 L20 3'],
  ['dip', 'Dip', 'Dip: A fades to black by the middle, then B fades in', 'M2 3 L11 12', 'M11 12 L20 3'],
  ['cut', 'Cut', 'Cut: A until the middle, then B', 'M2 3 H10 V12', 'M12 12 V3 H20'],
];
// A's and B's levels with the fader at x
function xfLevels(x, mode) {
  if (mode === 'dip') return [Math.max(0, 1 - 2 * x), Math.max(0, 2 * x - 1)];
  if (mode === 'cut') return x < 0.5 ? [1, 0] : [0, 1];
  return [1 - x, x];
}
const selZone = () => zoneById(ui.zone) || project.zones[project.zones.length - 1] || null;
const selLayer = () => { const z = selZone(); return z ? z.layers.find(L => L.id === ui.layer) || z.layers[z.layers.length - 1] || null : null; };

/* ---------- preferences ---------- */
function savePrefs() { const o = {}; for (const k of UI_PREFS) o[k] = ui[k]; store.set('noupix.ui', o); }
