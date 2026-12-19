// nouPix · js/ui-record.js
// Recording in the interface: the top bar's button (a red dot; the time and Stop while one is made), the Record window
// (what to record, its name, frame rate and folder, how big it gets, and the recordings already there: export as
// Falcon Player's .fseq, download, delete), opened from the top bar, the Project menu, a scene's and a video's menu.

const recForm = { kind: 'video', name: '', video: '', look: '', seconds: 30, blend: 2, loop: 'find', min: 10, max: 120, fps: 40, dir: null };
const recTime = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
let recWindow = null;   // { redraw, list } while it is open

function updateRecUI() {
  const b = $('#btnRec');
  if (!b) return;
  b.hidden = REMOTE_CLIENT || PLAYER;
  b.classList.toggle('on', recOn());
  const t = rec.frames / (rec.fps || 1), n = rec.total ? `${recTime(t)} of ${recTime(rec.total / (rec.fps || 1))}` : recTime(t);
  b.querySelector('span').textContent = !recOn() ? 'Rec' : rec.stopping ? 'Saving…' : rec.finding >= 0 ? `Finding the loop… ${recTime(rec.finding)} · Stop` : rec.sent ? `${n} · Stop` : 'Getting ready…';
  b.setAttribute('aria-label', recOn() ? 'Stop recording' : 'Record');
}
function recDone(m) {
  toast(`Recorded ${m.file}: ${recTime(m.seconds)}, ${fmtBytes(m.bytes)}.${m.note ? ' ' + m.note : ''}${rec.said ? ' ' + rec.said : ''}`, m.note ? 'warn' : '');
  rec.said = '';
  if (recWindow) recWindow.list();
}
async function recAsk(path, body) {
  try { return await (await fetch(path, body ? { method: 'POST', body: JSON.stringify(body) } : { cache: 'no-store' })).json(); }
  catch (e) { return { error: 'The bridge did not answer.' }; }
}
// given: { video: source id }, { look: name } or nothing
function recordDialog(given = {}) {
  if (recWindow) recWindow.close();
  const o = recForm, vids = recVideos(), looks = recLooks();
  if (given.video) Object.assign(o, { kind: 'video', video: given.video, name: '' });
  if (given.look) Object.assign(o, { kind: 'render', look: given.look, name: '' });
  if (!vids.some(v => v.id === o.video)) o.video = (vids.find(v => videoPlaying(v.id)) || vids[0] || {}).id || '';
  if (!looks.includes(o.look)) o.look = looks[0] || '';
  if (!given.video && !given.look && o.kind === 'video' && !vids.length) o.kind = 'live';
  if (o.dir === null) o.dir = ui.recDir || '';
  if (o.out == null) o.out = ui.recOut || '';
  const own = { name: o.name };   // a name typed stays; until then it follows what is recorded
  const suggested = () => (o.kind === 'video' ? (srcById(o.video) || {}).name || '' : o.kind === 'render' ? o.look : project.zones.map(z => (z.scenes.find(s => s.id === z.scene) || {}).name).find(Boolean) || 'Recording').replace(/\.(mp4|m4v|mov|webm|mkv|ogv)$/i, '').trim();
  const field = (label, ...el) => h('div', { class: 'recrow' }, h('label', null, label), ...el);
  const top = h('div', { class: 'recform' }), shelf = h('div', { class: 'reclist' });
  const go = h('button', { class: 'btn primary', type: 'button' }, 'Record');
  let files = [], dir = '', outDir = '', mapNow = null;
  // the folder button: the computer's own window for choosing a folder (the bridge opens it), for recordings or exports
  const folderBtn = (what, after) => {
    const b = gbtn({ icon: 'folder', cls: 'recpick', label: what === 'out' ? 'Choose the exports folder' : 'Choose the recordings folder', title: 'Choose a folder', onclick: async () => {
      b.disabled = true;
      const r = await recAsk('/recordings/choose', { what, start: what === 'out' ? o.out || outDir : o.dir || dir });
      b.disabled = false;
      if (r.error) { toast(r.error, 'err'); return; }
      if (!r.dir) return;
      if (what === 'out') { o.out = ui.recOut = r.dir; } else { o.dir = ui.recDir = r.dir; }
      savePrefs();
      after();
    } });
    return b;
  };

  const close = () => { D.removeEventListener('keydown', key, true); bg.remove(); recWindow = null; };
  const key = e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); } };
  const seconds = () => (o.kind === 'video' ? videoSeconds(srcById(o.video) || {}) : o.kind === 'render' && o.loop !== 'find' ? o.seconds : 0);
  const name = () => (own.name || suggested()).trim() || 'Recording';

  const draw = () => {
    const why = recRefused(), says = [];
    const nameIn = h('input', { type: 'text', value: own.name, placeholder: suggested(), spellcheck: 'false', 'aria-label': 'Name', oninput: e => { own.name = e.currentTarget.value; tell(); } });
    const dirIn = h('input', { type: 'text', value: o.dir, placeholder: dir, spellcheck: 'false', 'aria-label': 'Folder', onchange: e => { o.dir = e.currentTarget.value.trim(); ui.recDir = o.dir; savePrefs(); list(); } });
    const parts = [seg([['video', 'A video'], ['live', 'Live'], ['render', 'Render']], o.kind, v => { o.kind = v; draw(); })];
    if (o.kind === 'video') {
      parts.push(h('p', { class: 'note' }, 'Plays the video from its first frame, records the lights with it, and stops when it ends.'));
      if (vids.length) parts.push(field('Video', selectEl(vids.map(v => [v.id, v.name]), o.video, v => { o.video = v; draw(); }, { aria: 'Video' })));
      else says.push('There is no video in this project. Add one under Sources, + Add.');
      if (vids.length && !videoPlaying(o.video)) parts.push(h('p', { class: 'note' }, `It isn’t playing now: ${(selZone() || {}).name || 'the zone'} shows it while it is recorded, then goes back to what it played.`));
    } else if (o.kind === 'live') {
      parts.push(h('p', { class: 'note' }, 'Records what goes out, whatever you do meanwhile, until you press Stop in the top bar.'));
    } else {
      parts.push(h('p', { class: 'note' }, 'Draws every frame in its own time, so nothing is dropped on a slow computer. The lights hold still until it is done.'));
      if (looks.length) {
        const len = h('input', { type: 'number', min: 1, max: 3600, step: 'any', value: +o.seconds.toFixed(2), 'aria-label': 'Length in seconds', oninput: e => { o.seconds = clamp(numOr(parseFloat(e.currentTarget.value), 30), 0.1, 3600); tell(); } });
        const v = recLookSeconds(o.look);
        const secs = (k, label, min, max) => h('input', { type: 'number', min, max, step: 'any', value: o[k], 'aria-label': label, oninput: e => { o[k] = clamp(numOr(parseFloat(e.currentTarget.value), recForm[k]), min, max); tell(); } }), unit = () => h('span', { class: 'unit' }, 's');
        parts.push(field('Scene', selectEl(looks.map(n => [n, n]), o.look, n => { o.look = n; draw(); }, { aria: 'Scene' })),
          field('Loop', seg([['find', 'Find the perfect loop'], ['set', 'Set the length']], o.loop, k => { o.loop = k; draw(); })));
        if (o.loop === 'find') parts.push(
          tipRow(field('At least', secs('min', 'At least, in seconds', 0.5, 3600), unit()), 'The shortest the recording may be. From there on, it ends where the look comes back to its first frame.'),
          tipRow(field('Look up to', secs('max', 'Look up to, in seconds', 1, 3600), unit()), 'How far to look. A look that never comes back by then gets the closest place, with its end faded into its start.'));
        else parts.push(
          field('Length', len, unit(), v ? h('button', { class: 'btn sm', type: 'button', onclick: () => { o.seconds = v; o.blend = 0; draw(); } }, 'As its video') : null),
          tipRow(field('Loop blend', h('input', { type: 'number', min: 0, max: 30, step: 0.5, value: o.blend, 'aria-label': 'Loop blend in seconds', oninput: e => { o.blend = clamp(numOr(parseFloat(e.currentTarget.value), 0), 0, 30); } }), unit()),
            'Its last seconds fade into its first ones, so it loops without a jump. 0 for a look that already loops.'));
        const only = recLiveOnly(o.look);
        if (only.length) says.push(`${only.join(', ')} ${only.length === 1 ? 'follows' : 'follow'} something live (music, a camera, a stream or touch). Record this one live instead.`);
      } else says.push('There is no scene yet. Store one first.');
    }
    parts.push(field('Name', nameIn), field('Frame rate', seg(REC_RATES.map(r => [r, String(r)]), o.fps, v => { o.fps = v; tell(); }), h('span', { class: 'unit' }, 'a second')), field('Folder', dirIn, folderBtn('dir', () => { dirIn.value = o.dir; list(); })));
    if (o.kind !== 'render') {
      parts.push(...trigRows(draw));
      const no = recTrig().on && trigRefused();
      if (no) says.push(no);
    }
    const told = h('p', { class: 'note', 'data-told': '' });
    parts.push(told);
    if (why) says.unshift(why);
    parts.push(...says.map(s => h('p', { class: 'note warn' }, s)));
    top.replaceChildren(...parts);
    go.disabled = !!says.length;
    tell();
  };
  // how big it gets, and what to know before it starts
  const tell = () => {
    const el = top.querySelector('[data-told]');
    if (!el) return;
    const size = mapNow.size, s = seconds(), t = [];
    if (size) t.push(`${mapNow.unis.length} universe${mapNow.unis.length === 1 ? '' : 's'}${s ? `, ${recTime(s)}` : ''}: at most ${fmtBytes(size * o.fps * (s || 60))}${s ? '' : ' a minute'}, usually much less.`);
    if (o.kind === 'render' && o.loop === 'find') t.push('It draws the scene once to find the loop, then once more to record it.');
    if (o.kind === 'live') t.push('It ends by itself after an hour.');
    if (project.settings.master < 1) t.push(`Master is at ${pct(project.settings.master)}, and the recording keeps that.`);
    if (files.some(f => f.file.toLowerCase() === (name().replace(/[\\/:*?"<>|]/g, '-') + '.npxrec').toLowerCase())) t.push('It replaces the recording with that name.');
    el.textContent = t.join(' ');
    el.hidden = !t.length;
  };
  const list = async () => {
    const r = await recAsk('/recordings?' + new URLSearchParams({ dir: o.dir || '', out: o.out || '' }));
    if (!bg.isConnected) return;
    files = r.files || []; dir = r.dir || dir; outDir = r.out || outDir;
    const d = top.querySelector('[aria-label="Folder"]');
    if (d) d.placeholder = dir;
    shelf.replaceChildren(h('h4', null, 'Recordings'),
      ...(r.error ? [h('p', { class: 'note warn' }, r.error)] : files.length ? files.map(one) : [h('p', { class: 'note' }, 'None in this folder yet.')]));
    tell();
  };
  const at = file => ({ dir: o.dir || '', out: o.out || '', file });
  // what is open under a recording: its preview or its export, one at a time in the whole list; pressed again, closed
  const open = (more, what, fill) => {
    const shut = !more.hidden && more.dataset.what === what;
    for (const m of shelf.querySelectorAll('.recmore')) { m.hidden = true; m.replaceChildren(); }
    if (shut) return;
    more.hidden = false; more.dataset.what = what; fill();
    more.scrollIntoView({ block: 'nearest' });
  };
  const one = f => {
    const more = h('div', { class: 'recmore', hidden: true });
    const del = () => confirmBox('Delete recording', `Delete ${f.file}? This can’t be undone.`, 'Delete', async () => { const r = await recAsk('/recordings/delete', at(f.file)); if (r.error) toast(r.error, 'err'); list(); });
    if (f.error) return h('div', { class: 'recone' }, h('span', { class: 'nm', title: f.error }, f.file), h('span', { class: 'meta warn' }, 'can’t be read'), h('button', { class: 'btn sm', type: 'button', onclick: del }, 'Delete'));
    if (!f.whole) return h('div', { class: 'recone' }, h('span', { class: 'nm' }, f.name || f.file), h('span', { class: 'meta warn' }, `cut short at ${recTime(f.seconds)}`),
      h('button', { class: 'btn sm', type: 'button', onclick: async () => { const r = await recAsk('/recordings/recover', at(f.file)); toast(r.error || `Recovered as ${r.file}.`, r.error ? 'err' : ''); list(); } }, 'Recover'), h('button', { class: 'btn sm', type: 'button', onclick: del }, 'Delete'));
    return h('div', { class: 'recone' }, h('span', { class: 'nm', title: f.file }, f.file.replace(/\.npxrec$/i, '')), h('span', { class: 'meta' }, `${recTime(f.seconds)} · ${f.fps} fps · ${fmtBytes(f.bytes)}`),
      h('button', { class: 'btn sm', type: 'button', onclick: () => open(more, 'play', () => recPreview(more, f, at(f.file))) }, 'Play'),
      h('button', { class: 'btn sm', type: 'button', onclick: () => open(more, 'export', () => exportBox(more, f)) }, 'Export'),
      h('a', { class: 'btn sm', href: '/recordings/get?' + new URLSearchParams(at(f.file)), download: f.file }, 'Download'),
      h('button', { class: 'btn sm', type: 'button', onclick: del }, 'Delete'),
      f.patch && mapNow.patch !== f.patch ? h('p', { class: 'note warn' }, 'Made for another patch or layout than this project has now.') : null, more);
  };
  const exportBox = (box, f) => {
    const body = h('div', { class: 'recexp' }), show = k => { ui.recExport = k; savePrefs(); (k === 'scn' ? scn : fseq)(body, f); };
    const kind = ui.recExport === 'scn' ? 'scn' : 'fseq';
    // where exports go: Documents/JGPix/Exports at first, typed or chosen with the folder button
    const outIn = h('input', { type: 'text', value: o.out, placeholder: outDir, spellcheck: 'false', 'aria-label': 'Exports folder', onchange: e => { o.out = ui.recOut = e.currentTarget.value.trim(); savePrefs(); } });
    const where = h('div', { class: 'recrow' }, h('label', null, 'Exports to'), outIn, folderBtn('out', () => { outIn.value = o.out; }));
    box.replaceChildren(seg([['fseq', 'Falcon Player (.fseq)'], ['scn', 'PixLite (.scn)']], kind, show), where, body);
    show(kind);
  };
  // An Advatek PixLite Mk3: one controller's outputs, as a SHOWTime scene for its card
  const scn = async (box, f) => {
    box.replaceChildren(h('p', { class: 'note' }, 'Opening…'));
    const a = await recAsk('/recordings/about?' + new URLSearchParams(at(f.file)));
    if (!box.isConnected || ui.recExport !== 'scn') return;
    // one made before outputs were kept in recordings: this project's, when its patch is the one it was made with
    const outs = a.outputs && a.outputs.length ? a.outputs : mapNow.patch === f.patch ? mapNow.outputs : [];
    if (!outs.length) { box.replaceChildren(h('p', { class: 'note warn' }, a.error || 'This recording doesn’t say which output each pixel is on. Open the project it was made with and try again, or record it again.')); return; }
    let pick = Math.max(0, outs.findIndex(c => !c.bad && c.px.some(p => p.length)));
    const say = h('p', { class: 'note' }), b = h('button', { class: 'btn primary sm', type: 'button', onclick: async () => {
      b.disabled = true; say.className = 'note'; say.textContent = 'Exporting…';
      const r = await recAsk('/recordings/scn', Object.assign(at(f.file), { controller: pick, outputs: outs }));
      b.disabled = false;
      say.classList.toggle('warn', !!r.error);
      say.textContent = r.error || `Saved ${r.file} in ${r.dir}: ${r.frames} frames, ${fmtBytes(r.bytes)}. Upload it on the PixLite’s own page.`;
    } }, 'Export');
    const tell = () => {
      const c = outs[pick], on = c.px.map((p, i) => p.length && `OUT ${i + 1}: ${p.length} px`).filter(Boolean);
      say.className = 'note' + (c.bad || !on.length ? ' warn' : ''); b.disabled = !!c.bad || !on.length;
      say.textContent = c.bad || (on.length ? `For SHOWTime on a PixLite Mk3 with the same outputs. ${on.join(', ')}.` : 'No fixture is on this controller.');
    };
    box.replaceChildren(...(outs.length > 1 ? [h('div', { class: 'recrow' }, h('label', null, 'Controller'), selectEl(outs.map((c, i) => [i, c.name]), pick, v => { pick = +v; tell(); }, { aria: 'Controller' }))] : []), say, b);
    tell();
  };
  // Falcon Player: 512 channels a universe, the controllers ticked one after another from channel 1
  const fseq = (box, f) => {
    const on = Object.fromEntries(f.controllers.map(c => [c, true])), opt = { compress: false };
    const say = h('p', { class: 'note' }, 'For Falcon Player. Each universe takes 512 channels, from channel 1. A table of them is saved next to it.');
    const b = h('button', { class: 'btn primary sm', type: 'button', onclick: async () => {
      b.disabled = true; say.className = 'note'; say.textContent = 'Exporting…';
      const r = await recAsk('/recordings/fseq', Object.assign(at(f.file), { controllers: f.controllers.filter(c => on[c]), compress: opt.compress }));
      b.disabled = false;
      say.classList.toggle('warn', !!r.error);
      say.textContent = r.error || `Saved ${r.file} and ${r.table} in ${r.dir}: ${r.channels} channels, ${r.frames} frames, ${fmtBytes(r.bytes)}. ${r.note}`;
    } }, 'Export');
    box.replaceChildren(...(f.controllers.length > 1 ? f.controllers.map(c => checkRow(c, on, c)) : []), tipRow(checkRow('Compress', opt, 'compress'), 'A smaller file (zlib). Leave it off if your FPP doesn’t play the file.'), b, say);
  };
  go.onclick = async () => {
    const all = { name: name(), fps: o.fps, dir: o.dir };
    close();
    if (o.kind === 'video') await recordVideo(srcById(o.video), all);
    else if (o.kind === 'live') recordLive(all);
    else await recordRender(o.look, Object.assign(all, o.loop === 'find' ? { find: { min: o.min, max: Math.max(o.min, o.max) } } : { seconds: o.seconds, blend: o.blend }));
  };
  const D = uiDocNow();
  const bg = h('div', { class: 'modal-bg', onclick: e => { if (e.target === bg) close(); } },
    h('div', { class: 'modal wide recmodal', role: 'dialog', 'aria-label': 'Record' }, h('header', null, 'Record'), h('div', { class: 'mb' }, top, shelf),
      h('footer', null, h('button', { class: 'btn', type: 'button', onclick: close }, 'Close'), go)));
  mapNow = recMap();
  D.body.append(bg);
  D.addEventListener('keydown', key, true);
  recWindow = { close, list };
  draw(); list();
}
// The trigger that starts and stops another recorder (record.js), redrawn with the window
function trigRows(draw) {
  const t = recTrig(), set = patch => { ui.recTrig = Object.assign(recTrig(), patch); savePrefs(); draw(); };
  const on = { on: t.on }, num = (k, label, min, max, step = 1) => h('input', { type: 'number', min, max, step, value: t[k], 'aria-label': label, onchange: e => set({ [k]: numOr(parseFloat(e.currentTarget.value), REC_TRIG[k]) }) });
  const rows = [tipRow(checkRow('Trigger another recorder', on, 'on', v => set({ on: v })), 'Holds a DMX channel at a value while this records, and at 0 before and after. An ENTTEC S-Play starts and stops its own recording with it.')];
  if (!t.on) return rows;
  const sacn = t.proto === 'sacn', unit = s => h('span', { class: 'unit' }, s);
  const field = (label, tip, ...el) => tipRow(h('div', { class: 'recrow' }, h('label', null, label), ...el), tip);
  return rows.concat(
    field('Send as', 'The protocol the other recorder listens to for its trigger.', seg([['artnet', 'Art-Net'], ['sacn', 'sACN']], t.proto, v => set({ proto: v, uni: t.uni + (v === t.proto ? 0 : v === 'sacn' ? 1 : -1) }))),
    field('Trigger', `Set the same universe and channel on the other recorder. ${sacn ? 'sACN counts universes from 1.' : 'Art-Net counts universes from 0; some devices show them one higher.'}`, unit('Universe'), num('uni', 'Trigger universe', sacn ? 1 : 0, sacn ? 32768 : 32767), unit('Channel'), num('ch', 'Trigger channel', 1, 512)),
    field('Value', 'What the channel goes to while recording. It is 0 the rest of the time.', num('val', 'Trigger value', 1, 255),
      h('button', { class: 'btn sm', type: 'button', disabled: recOn() || !bridge.connected || (t.ip && !parseIP(t.ip)), onclick: () => { trigSend('test'); toast(`Trigger: 0 for a second, ${t.val} for a second, then 0.`); } }, 'Test')),
    field('Start early', 'Seconds the trigger goes out before the video plays, its first picture held meanwhile. Use it if the other recorder misses the beginning.', num('lead', 'Start early in seconds', 0, 10, 0.1), unit('s')),
    field('To', 'The other recorder’s address. Empty: the same addresses as your controllers.', h('input', { type: 'text', value: t.ip, placeholder: 'Same as the controllers', spellcheck: 'false', 'aria-label': 'Trigger address', onchange: e => set({ ip: e.currentTarget.value.trim() }) })));
}
// A recording played on the screen only: one universe's pixels, a square each in the order of their channels, in the
// colours they get. The bridge gives a second of that universe at a time (/recordings/universe).
async function recPreview(box, f, where) {
  box.replaceChildren(h('p', { class: 'note' }, 'Opening…'));
  const q = more => new URLSearchParams({ ...where, ...more }), r = await recAsk('/recordings/about?' + q({}));
  if (!box.isConnected || box.hidden || box.dataset.what !== 'play') return;
  if (r.error) { box.replaceChildren(h('p', { class: 'note warn' }, r.error)); return; }
  const pixels = r.unis.map(u => r.map.flatMap(m => m.ch.map(c => ({ m, at: c - u.offset }))).filter(p => p.at >= 0 && p.at < u.channels).sort((a, b) => a.at - b.at));
  const label = (u, i) => `${u.controller || u.ip} · universe ${u.universe + (u.protocol === 'sacn' ? 1 : 0)} · ${pixels[i].length} px`;
  let uni = Math.max(0, pixels.findIndex(p => p.length)), frame = 0, going = true, last = performance.now(), parts = new Map(), shown = '';
  const cv = h('canvas', { class: 'recpic', 'aria-label': 'The universe’s pixels' }), g = cv.getContext('2d'), say = h('span', { class: 'meta' }), bad = h('p', { class: 'note warn', hidden: true });
  const play = h('button', { class: 'btn sm', type: 'button', onclick: () => { going = !going; play.textContent = going ? 'Pause' : 'Play'; } }, 'Pause');
  const pos = h('input', { type: 'range', min: 0, max: r.frames - 1, step: 1, value: 0, 'aria-label': 'Place in the recording', oninput: () => { frame = +pos.value; } });
  box.replaceChildren(h('div', { class: 'recrow' }, h('label', null, 'Universe'), selectEl(r.unis.map((u, i) => [i, label(u, i)]), uni, v => { uni = +v; parts = new Map(); shown = ''; size(); }, { aria: 'Universe' })),
    cv, h('div', { class: 'recrow' }, play, pos, say), bad);
  // squares as big as fit in the width, at most 22 to a side, and in a few rows
  let cols = 1, side = 10;
  const count = () => pixels[uni].length || r.unis[uni].channels;
  const size = () => {
    const w = Math.max(100, box.clientWidth), n = count();
    side = clamp(Math.floor(Math.sqrt(w * 120 / n)), 6, 22); cols = Math.max(1, Math.floor(w / side));
    const k = devicePixelRatio || 1;
    cv.width = w * k; cv.height = Math.ceil(n / cols) * side * k; cv.style.height = cv.height / k + 'px';
    g.setTransform(k, 0, 0, k, 0, 0);
  };
  const part = i => {
    if (parts.has(i)) return parts.get(i);
    const mine = parts;
    mine.set(i, null);
    if (mine.size > 12) for (const old of [...mine.keys()].slice(0, 6)) if (old !== i) mine.delete(old);
    fetch('/recordings/universe?' + q({ u: uni, block: i })).then(async a => {
      if (!a.ok) throw new Error((await a.json()).error);
      mine.set(i, new Uint8Array(await a.arrayBuffer()));
    }).catch(e => { bad.hidden = false; bad.textContent = e.message || 'The bridge did not answer.'; going = false; play.textContent = 'Play'; });
    return null;
  };
  const rgb = [0, 0, 0], blocks = Math.ceil(r.frames / r.block);
  const draw = now => {
    if (!cv.isConnected || box.hidden) return;
    requestAnimationFrame(draw);
    const i = Math.floor(Math.floor(frame) / r.block), data = part(i);
    if (going && data) { part((i + 1) % blocks); frame = (frame + Math.min(0.25, (now - last) / 1000) * r.fps) % r.frames; }
    last = now;
    const at = Math.floor(frame), here = part(Math.floor(at / r.block)), key = uni + ' ' + at;
    if (!here || key === shown) return;
    shown = key;
    const n = r.unis[uni].channels, u8 = here.subarray((at % r.block) * n, (at % r.block + 1) * n), px = pixels[uni];
    for (let k = 0; k < count(); k++) {
      if (px.length) recColor(u8, px[k].at, px[k].m, rgb, 0); else rgb.fill(u8[k]);   // no pixel map: each channel as a grey
      g.fillStyle = `rgb(${rgb.map(v => Math.min(255, Math.round(v))).join()})`;
      g.fillRect((k % cols) * side, Math.floor(k / cols) * side, side - 1, side - 1);
    }
    pos.value = at;
    say.textContent = `${recTime(at / r.fps)} of ${recTime(r.seconds)}`;
  };
  size();
  requestAnimationFrame(draw);
}
function initRecUI() {
  const b = $('#btnRec');
  b.addEventListener('click', () => { if (recOn()) recStop(); else recordDialog(); });
  updateRecUI();
}
