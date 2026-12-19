// nouPix · js/record.js
// Recording the output: every universe, frame by frame, as it goes out, into a file (.npxrec) the bridge writes
// (recording.py), for Player mode to play without drawing anything, and for Falcon Player (.fseq). Three ways:
//   live     what plays, from Start to Stop
//   video    one video from its first frame to its last: it plays, is recorded, and the recording ends with it
//   render   a look at a fixed frame rate and length, each frame drawn in its own time, however slow the computer,
//            its end blended into its start so it loops without a jump, or, for a perfect loop, first drawn without
//            recording until it comes back to its first frames (loopFinder), then recorded for exactly that long
// What the window shows of it is in ui-record.js. One recording at a time (the bridge's rule too).

const REC_RATES = [20, 25, 40, 50];   // whole milliseconds a frame, which .fseq needs
const rec = { mode: '', name: '', fps: 0, frames: 0, bytes: 0, total: 0, offline: false, stopping: false, sent: false, back: null, video: null, trig: false, turn: null, finding: -1, said: '' };
const recOn = () => !!rec.mode;
const TRIG_LOW = 700;   // milliseconds the trigger is 0 before it goes on

// The pixel map a recording is made for: where each fixture's pixels are on the canvas, and their channels in a frame
// (the universes that go out one after another, all 512 channels of each, or those in use with DDP). Its fingerprint
// tells a show patched or laid out otherwise.
function recMap() {
  if (geomDirty) rebuildGeometry();
  ensurePatch();
  const list = universes.filter(U => U.enabled), at = new Map();
  let size = 0;
  for (const U of list) { at.set(U, size); size += U.ddp ? U.used : 512; }
  const fixtures = project.fixtures.map(f => {
    const o = f._out, ch = [];
    for (let i = 0; i < f._n; i++) { const lin = o ? o.lin[i] : -1, U = lin >= 0 ? o.unis[lin >> 9] : null; ch.push(U && at.has(U) ? at.get(U) + (lin & 511) : -1); }
    return { id: f.id, name: f.name, type: f.type, order: f.order, bits: f.bits === 16 ? 16 : 8, gamma: f.bits === 16 ? 1 : f.gamma, points: Array.from(f._pts, v => Math.round(v * 10) / 10), ch };
  });
  const unis = list.map(U => [U.ip, U.uni, U.sacn ? 's' : U.ddp ? 'd' : 'a', U.ddp ? U.used : 512]);
  return { controllers: list.map(U => U.ctrl.name), unis, fixtures, outputs: recOutputs(at), size, patch: recHash(JSON.stringify([unis, fixtures.map(f => [f.id, f.order, f.bits, f.points, f.ch])])) };
}
// Each controller's outputs: where in a frame each pixel starts, in the order they hang on the output, as a PixLite's
// scene wants them. Channels left free before a fixture are pixels too (-1, black); the last two of a universe aren't.
function recOutputs(at) {
  return project.controllers.filter(c => c.enabled).map(c => {
    const on = project.fixtures.filter(f => f._patch && f._patch.ctrl === c && f._patch.first >= 0), px = Array.from({ length: c.mode === 'manual' ? 0 : c.outputs }, () => []);
    const odd = on.find(f => f.order.length !== 3 || f.bits === 16);
    const bad = c.mode === 'manual' ? 'This controller is patched by address (Man), so which output a pixel is on isn’t known. Patch it by universes or pixels.'
      : odd ? `${odd.name} isn’t 8-bit RGB. Scene files are made for RGB pixels only.` : '';
    if (!bad) for (const f of on) {
      const { lin, unis } = f._out, start = ctrlOuts(c)[f._patch.out].start, out = px[f._patch.out];
      for (const l of lin) {
        if (l < 0) continue;
        const k = l >> 9, j = l & 511, U = unis[k];
        const i = c.split ? Math.floor((l - start) / 3) : k === 0 ? Math.floor((j - start) / 3) : Math.floor((512 - start) / 3) + (k - 1) * 170 + Math.floor(j / 3);
        while (out.length < i) out.push(-1);
        out[i] = at.has(U) ? at.get(U) + j : -1;
      }
    }
    return { name: c.name, outputs: c.outputs, bad, px };
  });
}
function recHash(s) {   // cyrb53: 53 bits are plenty to notice a change
  let a = 0xdeadbeef, b = 0x41c6ce57;
  for (let i = 0; i < s.length; i++) { const c = s.charCodeAt(i); a = Math.imul(a ^ c, 2654435761); b = Math.imul(b ^ c, 1597334677); }
  a = Math.imul(a ^ (a >>> 16), 2246822507) ^ Math.imul(b ^ (b >>> 13), 3266489909); b = Math.imul(b ^ (b >>> 16), 2246822507) ^ Math.imul(a ^ (a >>> 13), 3266489909);
  return (4294967296 * (2097151 & b) + (a >>> 0)).toString(36);
}
// Why nothing can be recorded now, or ''
function recRefused() {
  if (recOn()) return 'A recording is running.';
  if (!bridge.connected) return 'JGPix isn’t connected to its bridge (noupix.py), which writes the recordings.';
  ensurePatch();
  if (!universes.some(U => U.enabled && U.used)) return 'No fixture is patched to a controller yet, so nothing goes out to record. Add a controller in the Patch tab and put your fixtures on it.';
  if (ui.outputMode !== 'content') return 'Highlight is on. Turn it off first, or it is what gets recorded.';
  if (ui.blackout) return 'Blackout is on. Turn it off first, or the recording is dark.';
  return '';
}
function recStart(mode, o) {
  const m = recMap();
  Object.assign(rec, { mode, name: o.name, fps: o.fps, frames: 0, bytes: 0, total: o.frames || 0, offline: mode === 'render', stopping: false, finding: -1 });
  rec.sent = true;
  bridgeSend({ t: 'rec', op: 'start', dir: o.dir || '', mode: mode === 'render' ? 'each' : 'timed', frames: o.frames || 0,
    header: { name: o.name, fps: o.fps, show: project.name, controllers: m.controllers, fixtures: m.fixtures, outputs: m.outputs, patch: m.patch, priority: project.settings.sacnPriority } });
  if (mode !== 'render') startClock();   // at the recording's frame rate meanwhile (output.js), so each frame is one of its own
  updateRecUI();
}
// whole: a video came to its end, or the last frame is rendered; stopped by hand, what there is until then is kept
function recStop(keep = true, whole = false) {
  if (!recOn() || rec.stopping) return;
  if (!rec.sent) { recEnded(); return; }   // a video still getting ready
  trigOff(whole ? 2000 / (rec.fps || 40) : 0);   // (its last picture goes out a frame or two later)
  rec.stopping = true;
  bridgeSend({ t: 'rec', op: keep ? 'stop' : 'cancel', whole });
  updateRecUI();
}
// The recording is over, or never began: everything as it was before it
function recEnded() {
  if (!recOn()) return;
  trigOff();
  const back = rec.back, live = !rec.offline;
  Object.assign(rec, { mode: '', fps: 0, offline: false, stopping: false, sent: false, back: null, video: null, finding: -1 });
  if (live) startClock();
  if (back) { try { back(); } catch (e) { report('after recording', e); } }
  updateRecUI();
}
function recMessage(m) {
  if (!recOn()) return;
  if (m.op === 'progress') { rec.frames = m.frames; rec.bytes = m.bytes; updateRecUI(); return; }
  if (m.op === 'started') { if (rec.ready) rec.ready(true); return; }
  if (rec.ready) rec.ready(false);
  recEnded();
  if (m.op === 'done') recDone(m);
  else if (m.op === 'error') toast(m.msg, 'err');
}
// A frame for the recording alone: the output is off, or it is rendered. (As sendFrame's, marked 2 instead of 1.)
function recFrame() {
  if (!bridge.connected || !outFrame) return;
  const b = outFrame.u8.slice();
  b[0] = 2; b[1] = frameFlags();
  bridge.ws.send(b);
}

/* ---------- a trigger for another recorder ---------- */
// An ENTTEC S-Play has no way to import a show: it records the Art-Net or sACN it hears, starting when a channel rises
// to a threshold and stopping when it falls. So while a video or what plays live is recorded, a channel of your choice
// (universe 31, the 32nd and last an S-Play takes, channel 1 at first) is held at a value, and is 0 before and after (the bridge sends it: Trigger in noupix.py). This computer's.
const REC_TRIG = { on: false, proto: 'artnet', ip: '', uni: 31, ch: 1, val: 255, lead: 0 };
function recTrig() {
  const t = Object.assign({}, REC_TRIG, isObj(ui.recTrig) ? ui.recTrig : {}), low = t.proto === 'sacn' ? 1 : 0, n = (k, a, b) => { t[k] = clamp(Math.round(numOr(t[k], REC_TRIG[k])), a, b); };
  if (t.proto !== 'sacn') t.proto = 'artnet';
  n('uni', low, low ? 63999 : 32767); n('ch', 1, 512); n('val', 1, 255);
  t.uni = Math.min(t.uni, 32767 + low);
  t.lead = clamp(numOr(t.lead, 0), 0, 10);
  t.ip = String(t.ip || '').trim();
  return t;
}
// What the bridge needs: the universe as it counts them, and where to. With no address, where the lights' frames go:
// the recorder hears those already.
function trigMessage(t = recTrig()) {
  ensurePatch();
  const sacn = t.proto === 'sacn', ips = t.ip ? [t.ip] : [...new Set(universes.filter(U => U.enabled).map(U => U.ipb.join('.')))];
  return { uni: t.uni - (sacn ? 1 : 0), ch: t.ch, val: t.val, sacn, ips, multicast: sacn && !t.ip && !!project.settings.sacnMulticast };
}
// Why it can't be sent as it is set, or ''
function trigRefused() {
  const t = recTrig();
  if (t.ip && !parseIP(t.ip)) return 'The trigger’s address isn’t an IP address, like 192.168.1.50.';
  const m = trigMessage(t), on = f => f._out && f._out.lin.some(l => { const U = l >= 0 && f._out.unis[l >> 9]; return U && U.enabled && !U.ddp && U.sacn === m.sacn && U.uni === m.uni && (l & 511) === m.ch - 1 && (m.multicast || m.ips.includes(U.ipb.join('.'))); });
  const f = project.fixtures.find(on);
  if (f) return `${f.name} uses the trigger’s channel. Choose a channel with no pixels on it.`;
  if (!ui.outputOn) return 'Sending is off, so the other recorder would get no light. Switch it on in Output settings.';
  return '';
}
function trigSend(op) { bridgeSend(Object.assign({ t: 'trigger', op }, trigMessage())); rec.trig = op !== 'test'; }
function trigOff(after = 0) { if (rec.trig) { rec.trig = false; bridgeSend({ t: 'trigger', op: 'off', after }); } }
const recWait = ms => new Promise(r => setTimeout(r, ms));

/* ---------- live ---------- */
async function recordLive(o) {
  if (!recTrig().on) { recStart('live', o); return; }
  const me = {};
  Object.assign(rec, { mode: 'live', name: o.name, turn: me });
  updateRecUI();
  trigSend('ready');
  await recWait(TRIG_LOW);
  if (rec.turn !== me || !recOn()) return;
  trigSend('on');
  await recWait(recTrig().lead * 1000);
  if (rec.turn === me && recOn()) recStart('live', o);
}

/* ---------- one video, start to end ---------- */
const recVideos = () => project.sources.filter(s => s.kind === 'video');
const videoPlaying = id => project.zones.some((z, i) => !hiddenZone(i) && z.layers.some(L => L.on && L.src === id && L.opacity > 0));
// How long it plays, from its trim's start to its end at its own rate
function videoSeconds(src) {
  const el = mediaEls.get(src.id);
  if (!el || !isFinite(el.duration)) return 0;
  const [a, b] = videoSpan(src, el);
  return (b - a) / (src.rate || 1);
}
const seekTo = (el, t) => new Promise(done => {
  const end = () => { clearTimeout(timer); el.removeEventListener('seeked', end); done(); };
  const timer = setTimeout(end, 3000);
  el.addEventListener('seeked', end);
  el.currentTime = t;
});
async function recordVideo(src, o) {
  const el = mediaEls.get(src.id), seconds = videoSeconds(src);
  if (!el || !seconds) { toast(`${src.name} isn’t loaded, so it can’t be recorded. Relink it first.`, 'err'); return; }
  let z = null, was = null;
  if (!videoPlaying(src.id)) {   // it shows nowhere: the selected zone plays it meanwhile
    z = selZone();
    was = { layers: z.layers, scene: z.scene, play: z._play };
    startFade(z, 0, null);
    Object.assign(z, { layers: [newLayer(src.id)], scene: null, _play: null });
  }
  const [a] = videoSpan(src, el), held = el._held;
  const me = {}, trig = recTrig();
  Object.assign(rec, { mode: 'video', name: o.name, video: null, turn: me });
  updateRecUI();
  const low = performance.now() + (trig.on ? TRIG_LOW : 0);
  if (trig.on) trigSend('ready');
  rec.back = () => {
    if (z && project.zones.includes(z)) Object.assign(z, { layers: was.layers, scene: was.scene, _play: was.play });
    el._held = held;
    applyVideoOptions(src, el);
    if (z) { syncMedia(); refreshScenes(); } else if (!held) restartVideo(src, el);
  };
  syncMedia();
  el._held = true; el._done = false; el.loop = false;
  el.pause();
  await seekTo(el, a);
  // its first frame is in the lights before the recording starts: the colours come a frame after the picture
  const from = frameIndex;
  while (frameIndex < from + 4) await new Promise(r => setTimeout(r, 10));
  const gone = () => rec.turn !== me || rec.mode !== 'video' || rec.stopping;
  if (gone()) return;
  if (trig.on) {
    await recWait(Math.max(0, low - performance.now()));
    if (gone()) return;
    if (trig.lead) { trigSend('on'); await recWait(trig.lead * 1000); if (gone()) return; }
  }
  const back = rec.back, ok = new Promise(r => { rec.ready = r; });
  recStart('video', Object.assign({}, o, { frames: Math.round(seconds * o.fps) }));
  rec.back = back;
  const went = await ok;
  rec.ready = null;
  if (!went) return;
  rec.video = { src, el };
  if (trig.on && !trig.lead) trigSend('on');
  el._held = false;
  playVideo(src, el);
}
// Each output frame, before the videos loop (videoTick): the one recorded has come to its end
function recordTick() {
  const v = rec.video;
  if (!v || rec.stopping) return;
  const [, b] = videoSpan(v.src, v.el);
  if (v.el.ended || v.el.currentTime >= b - 0.01) { v.el._held = true; v.el.pause(); recStop(true, true); }
}

/* ---------- rendered ---------- */
// The looks a recording can be rendered from are the player's presets: one name over every zone (playPreset)
const recLooks = () => [...new Map(project.zones.flatMap(z => [...z.scenes, ...z.playlists.filter(p => p.steps.length)].map(s => [presetName(s.name), s.name.trim()]))).values()];
// What a look shows that only happens as it plays, so it can't be rendered: these are recorded live
function recLiveOnly(name) {
  const out = new Set();
  for (const z of project.zones) {
    const { sc, pl } = presetIn(z, name), scenes = sc ? [sc] : pl ? pl.steps.map(st => z.scenes.find(s => s.id === st.scene)).filter(Boolean) : [];
    for (const L of scenes.flatMap(s => s.layers)) {
      let src = L.on && srcById(L.src);
      if (src && src.kind === 'ambilight') src = srcById(ambiParams(L, src).from) || src;
      if (!src) continue;
      if (src.kind === 'paint' || src.kind === 'chase' || src.kind === 'screen' || isStream(src) || isDeviceSource(src) || isTouchSource(src) || (src.kind === 'isf' && followsMusic(src))) out.add(src.name);
    }
  }
  return [...out];
}
function followsMusic(src) { const H = headerOf(src); return !!H && (H.INPUTS || []).some(i => isAudioInput(i)); }
// The longest video in a look, for its length
function recLookSeconds(name) {
  let t = 0;
  for (const z of project.zones) { const { sc } = presetIn(z, name); for (const L of sc ? sc.layers : []) { const s = srcById(L.src); if (L.on && s && s.kind === 'video') t = Math.max(t, videoSeconds(s)); } }
  return t;
}
/* ---------- the perfect loop ---------- */
// Where a look comes back to its start. Given its frames in turn (every pixel's colours, 0 to 255), it answers once the
// frames from some frame on go as the first ones did: { n: how many frames the loop has, shift: the part of a frame
// its real length differs by (-0.5 to 0.5), perfect }. One frame alike isn't enough (a pulse shows every colour on its
// way up and again on its way down), so `span` frames in a row are compared, each colour having to be where the first
// ones were at that moment, give or take a frame and a little rounding. Nothing before `min`; past `max` the closest
// it came, not perfect, or, when nothing ever moved, min and `still`. No browser in it.
const LOOP_NEAR = 3;   // of 255: rounding, never seen
function loopFinder(min, max, span) {
  const first = [], dd = new Float64Array(max + 2), dv = new Float64Array(max + 2), off = new Uint32Array(max + 2), vv = [];
  let count = 0, left = false, leaving = false, run = null, since = 0, best = null;
  const compare = (F, k, N) => {
    const P = first[k - 1], A = first[k], B = first[k + 1];
    let d2 = 0, dw = 0, out = 0;
    for (let j = 0; j < F.length; j++) {
      const p = P[j], a = A[j], b = B[j], x = F[j], d = x - a;
      d2 += d * d; dw += d * (b - p) / 2;
      if (x < Math.min(p, a, b) - LOOP_NEAR || x > Math.max(p, a, b) + LOOP_NEAR) out++;
    }
    dd[N] += d2; dv[N] += dw; off[N] += out;
  };
  const judge = N => {   // every frame of the span is compared
    if (off[N]) left = true;
    if (N < min) return null;
    const alike = left && !off[N];
    if (off[N] && best && dd[N] > best.worst) return run;   // given up on early (below)
    const V = vv.reduce((a, b) => a + b, 0), shift = V ? clamp(-dv[N] / V, -0.5, 0.5) : 0, rest = dd[N] + 2 * shift * dv[N] + shift * shift * V;
    if (left && (!best || rest < best.rest)) best = { n: N, shift: 0, rest, worst: dd[N] };
    if (!alike) { leaving = false; return run; }
    // still leaving a match that came before min: the next one counts
    if (N === min && min > 1 && !off[N - 1] && dd[N - 1] < dd[N]) leaving = true;
    if (leaving) return null;
    if (!run || rest < run.rest) { run = { n: N, shift, rest }; since = 0; return null; }
    return ++since >= span / 8 ? run : null;
  };
  return {
    add(frame) {
      const i = count++;
      if (i < span) {
        first.push(frame.slice());
        if (i >= 2) { let v = 0; for (let j = 0; j < frame.length; j++) { const w = (frame[j] - first[i - 2][j]) / 2; v += w * w; } vv.push(v); }
      }
      for (let k = 1; k <= Math.min(span - 2, i - 1); k++) {
        const N = i - k;
        if (N > max || (off[N] && (N < min || (best && dd[N] > best.worst)))) continue;   // it can't be the one
        compare(frame, k, N);
      }
      const N = i - span + 2, got = N >= 1 && N <= max ? judge(N) : null;
      if (got) return { n: got.n, shift: got.shift, perfect: true };
      if (N < max) return null;
      if (run) return { n: run.n, shift: run.shift, perfect: true };
      return left && best ? { n: best.n, shift: 0, perfect: false } : { n: min, shift: 0, perfect: true, still: true };
    },
  };
}
const LOOP_SPAN = 2, LOOP_BLEND = 1;   // seconds: how much of the start it has to repeat; the blend of one that never does
// What a look shows needs before its frames repeat: a playlist's first step starts with no fade, and fades in the next
// time round; a shader that draws over its own last frame starts from nothing.
function recLead() {
  let t = 0;
  for (const z of project.zones) {
    const pl = z._play && playlistOf(z, z._play.list);
    for (const st of pl ? pl.steps : []) t = Math.max(t, stepFade(z, pl, st).v);
    for (const L of z.layers) { const src = L.on && srcById(L.src), H = src && src.kind === 'isf' && headerOf(src); if (H && (H.PASSES || []).some(p => p.PERSISTENT)) t = Math.max(t, 2); }
  }
  return t;
}

const recBreath = (() => { const c = new MessageChannel(); let go = null; c.port1.onmessage = () => { const f = go; go = null; if (f) f(); }; return () => new Promise(r => { go = r; c.port2.postMessage(0); }); })();
// o: { name, fps, dir } and either seconds and blend, or find: { min, max }, seconds too
async function recordRender(look, o) {
  // the zones as they are, given back after it; what ran on the clock meanwhile is moved along
  const was = project.zones.map(z => ({ z, layers: z.layers, scene: z.scene, play: z._play, fade: z._fade })), t0 = clockT, plays = tl.playing, me = {};
  const clocks = [...speedClocks].map(([k, c]) => [k, { tau: c.tau, t: c.t }]), vids = new Map();
  if (plays) tlPause();
  rec.turn = me; rec.said = '';
  rec.back = () => {
    const on = clockT - t0;
    for (const w of was) if (project.zones.includes(w.z)) { if (w.play) w.play.start += on; if (w.fade) w.fade.start += on; Object.assign(w.z, { layers: w.layers, scene: w.scene, _play: w.play, _fade: w.fade }); }
    for (const [el, v] of vids) { el._held = v.held; applyVideoOptions(v.src, el); if (!v.held && el._shown) playVideo(v.src, el); }
    if (plays) tlPlay(tlOf(tl.id));
    lastTick = performance.now();
    syncMedia(); refreshScenes();
  };
  const going = () => rec.turn === me && rec.offline && !rec.stopping && bridge.connected;
  // The look from its start: the same every time, as the clocks begin where they did, so what is found in one go is
  // there in the next. each(i) gets every frame once its colours are in f._col, until it returns true.
  const draw = async (dt, each) => {
    clockT = t0; speedClocks.clear(); for (const [k, c] of clocks) speedClocks.set(k, { tau: c.tau, t: c.t });
    for (const v of vids.values()) v.from = null;
    playPreset(look);
    for (const z of project.zones) z._fade = null;
    const lead = o.find ? Math.ceil(recLead() / dt) : 0;
    let breath = performance.now();
    for (let i = 0; going(); i++) {
      clockDT = dt; clockT += dt; frameIndex++;
      playlistTick();
      // each video stands at this frame's moment, looping within its length
      const used = new Set(project.zones.flatMap(z => z.layers.concat(z._fade && z._fade.from || []).filter(L => L.on).map(L => L.src))), seeks = [];
      ambiUses(used);
      for (const id of used) {
        const src = srcById(id), el = mediaEls.get(id);
        if (!src || src.kind !== 'video' || !(el instanceof HTMLVideoElement)) continue;
        if (!vids.has(el)) { vids.set(el, { src, held: el._held, from: null }); el._held = true; el._done = false; el.loop = false; el.pause(); }
        const v = vids.get(el); v.from = v.from ?? i;
        const [a, b] = videoSpan(src, el), len = b - a, t = (i - v.from) * dt * (src.rate || 1), to = a + (src.loop === false ? Math.min(t, len - 0.001) : t % len);
        if (Math.abs(el.currentTime - to) > 1e-4) seeks.push(seekTo(el, to));
      }
      if (seeks.length) await Promise.all(seeks);
      renderContent();
      sampleMix();   // the colours read now are the frame before's (mixer.sample): read again, they are this one's
      if (i >= lead && each(i - lead)) return true;
      while (bridge.connected && bridge.ws.bufferedAmount > 4e6) await new Promise(r => setTimeout(r, 5));
      if (performance.now() - breath > 30) { await recBreath(); breath = performance.now(); }
    }
    return false;
  };
  let ended = false;
  try {
    let N = Math.max(2, Math.round((o.seconds || 0) * o.fps)), X = Math.min(Math.round((o.blend || 0) * o.fps), N >> 1), dt = 1 / o.fps;
    if (o.find) {
      Object.assign(rec, { mode: 'render', name: o.name, fps: o.fps, frames: 0, bytes: 0, total: 0, offline: true, stopping: false, sent: false, finding: 0 });
      updateRecUI();
      if (geomDirty) rebuildGeometry();
      ensurePatch();
      const min = Math.max(2, Math.ceil(o.find.min * o.fps - 1e-6)), max = Math.max(min, Math.round(o.find.max * o.fps));
      const finder = loopFinder(min, max, Math.round(LOOP_SPAN * o.fps)), all = new Uint8ClampedArray(project.fixtures.reduce((n, f) => n + f._col.length, 0));
      let found = null;
      await draw(dt, i => {
        let at = 0;
        for (const f of project.fixtures) { all.set(f._col, at); at += f._col.length; }
        found = finder.add(all);
        if (Math.floor(i / o.fps) !== rec.finding) { rec.finding = Math.floor(i / o.fps); updateRecUI(); }
        return !!found;
      });
      if (!found) { if (rec.turn === me && recOn()) recEnded(); return; }
      N = found.n; X = found.perfect ? 0 : Math.min(Math.round(LOOP_BLEND * o.fps), N >> 1);
      // A loop is rarely a whole number of frames. Run that bit faster or slower (under half a frame in all), it is.
      // (Not with a playlist: its steps end on whole frames as it is.)
      if (Math.abs(found.shift) > 0.01 && !project.zones.some(z => z._play)) dt *= (N + found.shift) / N;
      const long = `${+(N / o.fps).toFixed(2)} s`;
      rec.said = found.still ? 'Nothing in it moved, so any length loops.' : found.perfect ? `A perfect loop: it comes back to its first frame after ${long}.`
        : `It never came back to its start exactly within ${recTime(o.find.max)}. This is the closest, ${long}, with its end faded into its start.`;
    }
    const ready = new Promise(r => { rec.ready = r; });
    recStart('render', Object.assign({}, o, { frames: N }));
    const went = await ready;
    rec.ready = null;
    if (!went) return;
    const first = [];
    ended = await draw(dt, i => {
      // The loop: the first X frames are kept back, and at the end the ones after the last blend into them. It starts
      // at frame X, so its last frame leads straight into its first.
      if (i < X) first.push(project.fixtures.map(f => f._col.slice()));
      else {
        if (i >= N) { const k = (i - N + 1) / (X + 1), c = first[i - N]; project.fixtures.forEach((f, q) => { const A = f._col, B = c[q]; for (let j = 0; j < A.length; j++) A[j] = A[j] + (B[j] - A[j]) * k; }); }
        buildOutput();
        recFrame();
      }
      return i === N + X - 1;
    });
  } catch (e) { report('rendering', e); }
  if (rec.turn !== me || !recOn()) return;
  if (!rec.sent) recEnded(); else if (ended) recStop(true, true); else if (!rec.stopping) recStop(false);
}

/* ---------- looking at one ---------- */
// The colour a recorded pixel's channels make, from channel at (-1: unpatched, black), into out from j. m: its fixture
// in the recording's pixel map. Used for the Record window's preview and the player's picture of the lights.
function recColor(u8, at, m, out, j) {
  const up = gammaUp(m.gamma), step = m.bits === 16 ? 2 : 1;
  let r = 0, g = 0, b = 0;
  if (at >= 0) for (let k = 0; k < m.order.length; k++) {
    const v = up[u8[at + k * step]] || 0, c = m.order[k];
    if (c === 'R') r += v; else if (c === 'G') g += v; else if (c === 'B') b += v;
    else { const w = isTunable(m.order) ? (c === 'W' ? TW_WARM : TW_COLD) : [255, 255, 255]; r += v * w[0] / 255; g += v * w[1] / 255; b += v * w[2] / 255; }
  }
  out[j] = r; out[j + 1] = g; out[j + 2] = b;
}
// Channels back to the colours before gamma, as the editor's stage shows them
const gammaUps = new Map();
function gammaUp(g) {
  if (!gammaUps.has(g)) gammaUps.set(g, Float32Array.from({ length: 256 }, (_, v) => 255 * (v / 255) ** (1 / (g > 0 ? g : 1))));
  return gammaUps.get(g);
}
