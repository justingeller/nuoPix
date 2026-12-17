// nouPix · js/ui-inspector.js
// The right panel: fixture, multi-selection, group and zone inspectors, the Content tab (zones, layers,
// parameters, video controls) and Settings.

/* ---------- right panel ---------- */
function renderRight() {
  binders = []; preview = null;
  // (none of its own lit while a tab moved there is open)
  $$('#rightTabs button[data-tab]').forEach(b => b.classList.toggle('on', b.dataset.tab === ui.rightTab && !sideOpen('right')));
  const body = $('#rightBody');
  const keep = body.scrollTop;
  body.replaceChildren();
  if (ui.rightTab === 'inspector') renderInspector(body);
  else if (ui.rightTab === 'content') renderContentTab(body);
  else renderSettings(body);
  if (mappingLocked() && ui.rightTab !== 'content') lockPanel(body);
  body.scrollTop = keep;
  replayFlip();
  updateMidiUI();
}
const geoIn = () => markGeom();
const geo = (extra = {}) => Object.assign({ onInput: geoIn, onCommit: commit }, extra);
function renderInspector(body) {
  if (ui.tool === 'zone') return renderZoneInspector(body);
  const sel = selected();
  if (!sel.length) {
    const px = project.fixtures.reduce((a, f) => a + pixelCount(f), 0);
    body.append(sec('Nothing selected',
      h('p', { class: 'note' }, `${project.fixtures.length} fixtures · ${fmtN(px)} pixels · ${project.controllers.length} controller${project.controllers.length === 1 ? '' : 's'}`)));
    return;
  }
  if (sel.length > 1) return renderMulti(body, sel);
  const f = sel[0], alone = f.group != null && groupById(f.group);
  if (alone && project.fixtures.filter(x => x.group === f.group).length === 1) body.append(groupSection(alone, [f]));   // a group of one
  const nameIn = textInput(f, 'name', { id: 'fxName', aria: 'Fixture name', onInput: () => renderFxList(), onCommit: commit });
  body.append(sec(null,
    h('h3', null, h('span', { class: 'ty', style: { display: 'flex', color: 'var(--text2)' } }, icon(f.type)), isOval(f) ? 'Oval' : TYPE_LABEL[f.type], h('span', { class: 'fill' }), h('span', { class: 'mono muted', style: { letterSpacing: 0, textTransform: 'none' } }, pixelCount(f) + ' px')),
    row('Name', nameIn),
    project.groups.length ? row('Group', selectEl([['', 'None'], ...project.groups.map(g => [g.id, groupName(g)])], f.group ?? '', v => setFixtureGroup(f, v), { aria: 'Group' })) : null,
    h('div', { style: { display: 'flex', gap: '16px' } }, checkRow('Enabled', f, 'enabled', () => { commit(); }), checkRow('Locked', f, 'locked', () => { commit(); renderRight(); }))));
  body.append(arrangeSection([f]));

  const G = [];
  if (f.type === 'line') {
    // Start, length and angle, and end, kept in step. A strip with its pitch locked snaps to whole pixels: typing its
    // start keeps its end, anything else keeps its start.
    const live = keep => () => { fitPitch(f, keep); markGeom(); syncInspector(); };
    const S = { get length() { return r3(fixtureLength(f)); }, set length(v) { setLineLength(f, v); },
      get angle() { return r3(lineAngle(f)); }, set angle(v) { setLineAngle(f, v); } };
    G.push(row('Start', numInput(f, 'x1', geo({ prefix: 'X', onInput: live('end') })), numInput(f, 'y1', geo({ prefix: 'Y', onInput: live('end') }))));
    G.push(numRow('Length', S, 'length', geo({ min: 0, step: 1, onInput: live('start') })));
    const ang = numRow('Angle °', S, 'angle', geo({ min: -360, max: 360, step: 1, onInput: live('start') }));
    ang.firstChild.dataset.tip = 'Angle|The strip\'s direction: 0° points right, and angles go clockwise. Typing one turns the strip around its start; Rotate turns it around its middle.';
    G.push(ang);
    G.push(row('End', numInput(f, 'x2', geo({ prefix: 'X', onInput: live('start') })), numInput(f, 'y2', geo({ prefix: 'Y', onInput: live('start') }))));
  } else if (f.type === 'circle') {
    G.push(row('Centre', numInput(f, 'cx', geo({ prefix: 'X' })), numInput(f, 'cy', geo({ prefix: 'Y' }))));
    const oval = isOval(f), R = { get ry() { return ryOf(f); }, set ry(v) { f.ry = v; } };
    const live = () => { fitPitch(f); markGeom(); syncInspector(); };   // a circle's Y follows its X; a locked one snaps
    G.push(tipRow(row('Radius', numInput(f, 'r', geo({ prefix: 'X', min: 1, step: 0.5, aria: 'Horizontal radius', onInput: live })),
      numInput(R, 'ry', geo({ prefix: 'Y', min: 1, step: 0.5, aria: 'Vertical radius', onInput: live, onCommit: () => { commit(); renderRight(); } }))), 'A different Y, or a side handle of its frame on the stage, stretches it into an oval.'));
    if (oval) G.push(numRow('Rotation °', f, 'rot', geo({ min: -180, max: 180, step: 1 })));
    if (oval) G.push(h('div', { class: 'actions' }, h('button', { class: 'btn', type: 'button', onclick: () => { f.start = numOr(f.start, 0) + numOr(f.rot, 0); delete f.rot; delete f.ry; fitPitch(f); markGeom(); commit(); renderRight(); } }, 'Make it round')));
    G.push(numRow('Start °', f, 'start', geo({ min: -360, max: 360, step: 1 })));
    G.push(numRow('Sweep °', f, 'sweep', geo({ min: 1, max: 360, step: 1, onInput: live })));
    G.push(row('Direction', seg([[false, 'Clockwise'], [true, 'Counter-CW']], f.ccw, v => { f.ccw = v === true || v === 'true'; markGeom(); commit(); })));
  } else if (f.type === 'matrix') {
    G.push(row('Centre', numInput(f, 'cx', geo({ prefix: 'X' })), numInput(f, 'cy', geo({ prefix: 'Y' }))));
    G.push(row('Size', numInput(f, 'w', geo({ prefix: 'W', min: 1 })), numInput(f, 'h', geo({ prefix: 'H', min: 1 }))));
    G.push(numRow('Rotation °', f, 'rot', geo({ min: -180, max: 180, step: 1 })));
    G.push(row('Pixels', numInput(f, 'cols', geo({ prefix: 'C', int: true, min: 1, max: 1024, aria: 'Columns' })), numInput(f, 'rows', geo({ prefix: 'R', int: true, min: 1, max: 1024, aria: 'Rows' }))));
    const wiring = h('div', { class: 'wiring' }, ['TL', 'TR', 'BL', 'BR'].map(k => h('button', { type: 'button', class: f.start === k ? 'on' : '', title: 'First pixel ' + { TL: 'top-left', TR: 'top-right', BL: 'bottom-left', BR: 'bottom-right' }[k], onclick: () => { f.start = k; markGeom(); commit(); renderRight(); } }, k)));
    G.push(row('First pixel', wiring));
    G.push(row('Runs along', seg([['H', 'Rows'], ['V', 'Columns']], f.dir, v => { f.dir = v; markGeom(); commit(); })));
    G.push(checkRow('Zigzag (snake) wiring', f, 'snake', () => { markGeom(); commit(); }));
  } else if (f.type === 'dot') {
    G.push(row('Centre', numInput(f, 'cx', geo({ prefix: 'X' })), numInput(f, 'cy', geo({ prefix: 'Y' }))));
    G.push(tipRow(numRow('Size', f, 'size', geo({ min: 1, max: 10000, step: 1 })), 'One pixel, drawn as big as the light it stands for: a PAR, a wall washer, a big pixel module. It takes the colour at its centre.'));
  } else if (f.type === 'path') {
    G.push(tipRow(row('Shape', h('span', { class: 'readonly' }, `${f.pts.length / 2} points${f.ctl ? ', curved' : ''}`)), 'Drag the points on the stage. Double-click a point to make it smooth or a corner; drag a handle to shape the curve, with Alt to move it on its own.'));
    G.push(checkRow('Closed loop', f, 'closed', () => { markGeom(); commit(); }));
  }
  // strips and round circles have the pitch as a field of its own (under Pixels), and a strip its length
  const pitched = f.type === 'line' || (f.type === 'circle' && !isOval(f));
  if (f.type !== 'line' && f.type !== 'dot') {
    const lenTxt = h('span', { class: 'readonly' });
    const upd = () => { lenTxt.textContent = f.type === 'matrix' ? `${f.cols} × ${f.rows} · pitch ${fmtV(fixturePitch(f))}` : `length ${fmtV(fixtureLength(f))}` + (pitched ? '' : ` · pitch ${fmtV(fixturePitch(f))}`); };
    upd(); binders.push(upd);
    G.push(row('Measure', lenTxt));
  }
  body.append(sec('Geometry', G));

  const P = [];
  // A locked fixture's pixel count sets its length; otherwise the pixels spread over the same length
  if (f.type !== 'matrix' && f.type !== 'dot') P.push(numRow('Pixels', f, 'pixels', geo({ int: true, min: 1, max: MAX_FX_PIXELS, onInput: v => { if (lockedPitch(f)) setPixelsAtPitch(f, v); markGeom(); syncInspector(); } })));
  if (pitched) P.push(...pitchRows(f));
  else if (f.pitchLock > 0 && f.type === 'circle') P.push(h('p', { class: 'note' }, 'Pitch lock: round circles only.'));
  P.push(row('Color order', selectEl(ORDERS.map(o => [o, orderLabel(o)]), f.order, v => { f.order = v; markPatch(); commit(); renderRight(); }, { aria: 'Color order' })));
  if (isTunable(f.order)) P.push(...tunableRows(f));
  P.push(...trimRows([f]));
  P.push(...dimmingRows([f]));
  if (f.type !== 'matrix' && f.type !== 'dot') P.push(checkRow('Reverse direction', f, 'reverse', () => { markGeom(); commit(); }));
  P.push(sliderRow('Dimmer', f, 'dimmer', { min: 0, max: 1, step: 0.01, fmt: pct, onCommit: commit }));
  body.append(sec('Pixels', P));

  body.append(outputSection([f]));
  body.append(sec(null, selectionActions()));
}
// The spacing between a strip's or a circle's pixels, and its lock. Typing a pitch keeps the pixel count and
// moves the strip's end (a ring's radius, an arc's sweep); locked, the length sets the pixel count.
function pitchRows(f) {
  const locked = f.pitchLock > 0;
  const Pt = { get pitch() { return r3(lockedPitch(f) || fixturePitch(f)); }, set pitch(v) { setPitch(f, v); } };
  const o = geo({ min: 0.01, step: 0.5, aria: 'Pitch', onInput: () => { markGeom(); syncInspector(); } });
  const lock = h('button', { class: 'btn icon pitchlock' + (locked ? ' on' : ''), type: 'button', 'aria-label': 'Lock the pitch', 'aria-pressed': String(locked),
    'data-tip': locked ? 'Pitch locked|More length means more pixels, at this spacing. Click to unlock.' : 'Lock the pitch|Keep this spacing: dragging or typing a longer length adds pixels, a shorter one removes them.',
    onclick: () => setPitchLock(f, !locked) }, icon(locked ? 'lock' : 'unlock'));
  // ▴ ▾ beside the field, and the arrow keys in it, step the pitch half a unit (Shift: five)
  const inp = numInput(Pt, 'pitch', o);
  const nudge = (n, done) => { setPitch(f, Math.max(0.01, notchFrom(Pt.pitch, n, 0.5))); inp.value = fmtV(Pt.pitch); markGeom(); syncInspector(); done(); };
  inp.addEventListener('keydown', e => {
    if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return;
    e.preventDefault();
    nudge((e.key === 'ArrowUp' ? 1 : -1) * (e.shiftKey ? 10 : 1), commitSoft);
  });
  const arrow = (n, txt, label) => h('button', { class: 'btn', type: 'button', 'aria-label': label, title: label + ' (Shift: ×10)', onclick: e => nudge(n * (e.shiftKey ? 10 : 1), commit) }, txt);
  const spin = h('div', { class: 'spin' }, arrow(1, '▴', 'Pitch up'), arrow(-1, '▾', 'Pitch down'));
  return [tipRow(row(scrub('Pitch', Pt, 'pitch', o), h('div', { class: 'pitchrow' }, inp, spin, lock)), 'The space between pixels. Locked, the length sets how many pixels there are.')];
}
// Red, green and blue trims (and white, for colour orders with W) scale that colour of the fixture's output, to
// match fixtures that look different. With several fixtures, moving a slider sets it for all of them.
// Gamma suits the LED type: about 2.2 to 2.8 for most addressable pixels, 1 for none. With several fixtures the
// slider sets it for all of them.
// onChange runs as it moves (the curve graph follows it).
function gammaRow(list, onChange) {
  const one = list.length === 1, tmp = { gamma: list[0].gamma }, mixed = !one && list.some(f => f.gamma !== list[0].gamma);
  return sliderRow('Gamma', one ? list[0] : tmp, 'gamma', { min: 1, max: 3, step: 0.05, fmt: v => v.toFixed(2) + (mixed && v === list[0].gamma ? ' (mixed)' : ''),
    onInput: v => { if (!one) list.forEach(f => { f.gamma = v; }); if (onChange) onChange(v); }, onCommit: commit });
}
// The strength of a square law, inverse square or S curve: 100 % the classic curve, 0 % a straight line, up to 200 %
// stronger. Like gamma, it sets all the fixtures in the list, and onChange runs as it moves.
function strengthRow(list, onChange) {
  const one = list.length === 1, tmp = { strength: list[0].strength }, mixed = !one && list.some(f => f.strength !== list[0].strength);
  return sliderRow('Strength', one ? list[0] : tmp, 'strength', { min: 0, max: 2, step: 0.01, fmt: v => pct(v) + (mixed && v === list[0].strength ? ' (mixed)' : ''),
    onInput: v => { if (!one) list.forEach(f => { f.strength = v; }); if (onChange) onChange(v); }, onCommit: commit });
}
// Resolution and dimming curve. An 8-bit fixture has one channel per colour and uses gamma; a 16-bit one has two
// (coarse, then fine) and can use the other curves too. With one fixture, a graph shows its curve.
function dimmingRows(list) {
  const one = list.length === 1, f = list[0], all16 = list.every(x => x.bits === 16);
  const bitsMixed = list.some(x => fxBits(x) !== fxBits(f)), curveMixed = list.some(x => fxCurve(x) !== fxCurve(f));
  const out = [tipRow(row('Resolution', seg([[8, '8-bit'], [16, '16-bit']], bitsMixed ? '' : fxBits(f), v => { list.forEach(x => { x.bits = +v; }); markPatch(); commit(); renderRight(); })),
    '16-bit sends two channels per colour, coarse then fine, for smoother dimming. Only for fixtures and controllers that take it.')];
  const curve = selectEl([...(curveMixed ? [['', 'Mixed / keep']] : []), ...CURVES], curveMixed ? '' : fxCurve(f),
    v => { if (!v) return; list.forEach(x => { x.curve = v; }); commit(); renderRight(); }, { aria: 'Dimming curve' });
  if (!all16) { curve.disabled = true; curve.title = 'Gamma only: the other curves need 16-bit'; }
  out.push(tipRow(row('Curve', curve), !all16 ? 'The curves other than gamma need 16-bit.'
    : curveMixed ? 'How the light follows the level.' : CURVE_NOTES[fxCurve(f)] + (CURVE_STRENGTH.has(fxCurve(f)) ? ' Strength: 100\u00a0% is the classic curve, 0\u00a0% a straight line.' : '')));
  const graph = one ? curveGraph(f) : null, redraw = () => graph && graph._draw();
  if (list.some(x => fxCurve(x) === 'gamma')) out.push(gammaRow(list.filter(x => fxCurve(x) === 'gamma'), redraw));
  if (list.some(x => CURVE_STRENGTH.has(fxCurve(x)))) out.push(strengthRow(list.filter(x => CURVE_STRENGTH.has(fxCurve(x))), redraw));
  if (graph) out.push(graph);
  return out;
}
// The dimming curve as a graph: the level coming in (left to right) against the output (bottom to top). Low end
// shows the first 10 %, where 8 bits have only a few steps and 16 bits hundreds. draw() draws it from the fixture as
// it is now, so it follows the gamma or strength slider while it moves.
function curveGraph(f) {
  const W = 240, H = 132, low = ui.curveZoom === 'low', xmax = low ? 0.1 : 1;
  const grid = [0.25, 0.5, 0.75].map(t => `<path class="gl" d="M${(t * W).toFixed(1)} 0V${H}M0 ${(H - t * H).toFixed(1)}H${W}"/>`).join('');
  const svg = svgEl(`<svg class="cgraph" viewBox="-1 -1 ${W + 2} ${H + 2}" role="img" aria-label="Dimming curve">${grid}<path class="ax" d="M0 0V${H}H${W}"/><path class="cv"/></svg>`);
  const cv = svg.querySelector('.cv'), ylab = h('span', { class: 'cgy' }), cap = h('p', { class: 'note' });
  const draw = () => {
    const curve = fxCurve(f), k = curveParam(f), bits = fxBits(f), lut = gammaLUT(f.gamma);
    // the output at level x, 0–1, as the fixture sends it
    const out = x => (bits === 8 ? lut[Math.round(x * 255)] / 255 : Math.round(curveValue(curve, k, x) * 65535) / 65535);
    const ymax = low ? Math.max(1e-4, out(xmax)) * 1.08 : 1;
    const X = x => (x / xmax * W).toFixed(2), Y = y => (H - Math.min(1, y / ymax) * H).toFixed(2);
    let d = '';
    if (bits === 8) {   // 256 steps in, 256 out: a staircase
      for (let i = 0; i <= Math.round(xmax * 255); i++) { const x0 = i / 255, x1 = Math.min(xmax, (i + 1) / 255), y = out(x0); d += (i ? 'L' : 'M') + X(x0) + ' ' + Y(y) + 'L' + X(x1) + ' ' + Y(y); }
    } else for (let i = 0; i <= 240; i++) { const x = i / 240 * xmax; d += (i ? 'L' : 'M') + X(x) + ' ' + Y(out(x)); }
    cv.setAttribute('d', d);
    ylab.textContent = low ? fmtV(Math.round(ymax / 1.08 * 1000) / 10) + ' %' : '100 %';
    // how many different output values the bottom 10 % of the level has, with this curve at 8 and at 16 bits: what
    // 16-bit is for
    const steps8 = new Set();
    for (let i = 0; i <= 25; i++) steps8.add(Math.round(curveValue(curve, k, i / 255) * 255));
    const steps16 = fmtN(Math.round(curveValue(curve, k, 0.1) * 65535) + 1), n8 = `${steps8.size} step${steps8.size === 1 ? '' : 's'}`;
    cap.textContent = bits === 16 ? `Lowest 10 %: ${steps16} steps (8-bit: ${n8})` : `Lowest 10 %: ${n8} (16-bit: ${steps16} steps)`;
  };
  draw();
  const zoom = seg([['full', 'Full range'], ['low', 'Low end (0–10 %)']], low ? 'low' : 'full', v => { ui.curveZoom = v; renderRight(); });
  const el = h('div', { class: 'cgwrap' },
    h('div', { class: 'cghead' }, h('span', { class: 'lbl' }, 'Graph'), zoom),
    h('div', { class: 'cgbox' }, svg, ylab, h('span', { class: 'cgx' }, low ? 'level 10 %' : 'level 100 %')),
    cap);
  el._draw = draw;
  return el;
}
// Tunable white: which channel is which (the colour order), how the two mix on white, and the balance between them
function tunableRows(f) {
  const redo = () => { commit(); renderRight(); };
  const bal = sliderRow('Balance', { get v() { return f.twBias || 0; }, set v(x) { if (Math.abs(x) < 0.02) delete f.twBias; else f.twBias = x; } }, 'v',
    { min: -1, max: 1, step: 0.01, fmt: v => (Math.abs(v) < 0.02 ? 'even' : `${Math.round(Math.abs(v) * 100)}% ${v < 0 ? 'warmer' : 'colder'}`), onCommit: commit });
  return [
    tipRow(row('Channels', seg([['WC', 'Warm, Cold'], ['CW', 'Cold, Warm']], f.order, v => { f.order = v; markPatch(); redo(); })), 'Which channel comes first on the wire: the warm white or the cold one.'),
    tipRow(row('On white', seg([['max', 'Both full'], ['even', 'Shared']], f.twMix === 'even' ? 'even' : 'max', v => { if (v === 'even') f.twMix = 'even'; else delete f.twMix; redo(); })),
      'Reds and oranges light the warm channel, teals and blues the cold one. On white both light: both full (the brightest), or sharing one level (the same brightness whatever the colour).'),
    tipRow(bal, 'Moves every colour towards the warm or the cold channel.')
  ];
}
function trimRows(list) {
  const one = list.length === 1, tmp = list[0].trim.slice();
  // tunable white: a trim for the warm channel and one for the cold
  if (list.every(f => isTunable(f.order))) return [['Warm trim', 0], ['Cold trim', 1]].map(([label, i]) =>
    sliderRow(label, one ? list[0].trim : tmp, i, { min: 0, max: 1, step: 0.01, fmt: pct, onInput: v => { if (!one) list.forEach(f => { f.trim[i] = v; }); }, onCommit: commit }));
  const hasW = list.some(f => f.order.includes('W') && !isTunable(f.order));
  return [['Red trim', 0], ['Green trim', 1], ['Blue trim', 2], ['White trim', 3]].filter(([, i]) => i < 3 || hasW).map(([label, i]) =>
    sliderRow(label, one ? list[0].trim : tmp, i, { min: 0, max: 1, step: 0.01, fmt: pct, onInput: v => { if (!one) list.forEach(f => { f.trim[i] = v; }); }, onCommit: commit }));
}
function outputSection(list) {
  const f = list[0];
  // one fixture, or several all on the same output: show where they are
  const cur = f._patch && list.every(x => x._patch && x._patch.ctrl === f._patch.ctrl && x._patch.out === f._patch.out) ? f._patch : null;
  const ctrlOpts = [['', 'Not patched'], ...project.controllers.map(c => [c.id, `${ctrlLetter(c)} · ${c.name}`])];
  let ctrlId = cur ? cur.ctrl.id : (list.length > 1 && project.controllers[0] ? '' : '');
  const outSel = h('select', { 'aria-label': 'Output' });
  const fillOuts = () => {
    const c = ctrlById(ctrlId);
    outSel.replaceChildren(...(c ? c.chains.map((_, i) => h('option', { value: String(i) }, 'OUT ' + (i + 1))) : [h('option', { value: '' }, '—')]));
    outSel.disabled = !c;
    if (cur && c === cur.ctrl) outSel.value = String(cur.out);
  };
  const apply = () => {
    const c = ctrlById(ctrlId);
    if (!c) { list.forEach(x => unassign(x.id)); markPatch(); commit(); renderRight(); return; }
    const o = +outSel.value || 0;
    list.forEach(x => assign(x.id, c, o));
    commit(); renderRight();
    pixelTypeCheck(list.map(x => x.id), c);
  };
  const cs = selectEl(ctrlOpts, ctrlId, v => { ctrlId = v; fillOuts(); if (list.length === 1 || !v) apply(); }, { aria: 'Controller' });
  fillOuts();
  outSel.addEventListener('change', () => { if (list.length === 1) apply(); });
  const manual = cur ? cur.ctrl.mode === 'manual' : !!(ctrlById(ctrlId) && ctrlById(ctrlId).mode === 'manual');
  const kids = [row('Controller', cs)];
  if (!manual) kids.push(row('Output', outSel));
  if (cur && manual && list.length > 1) {   // several on a manual controller: one after another from an address
    const c = cur.ctrl, off = uniOff(c), first = list.map(x => x.addr).find(Boolean) || { u: c.startUniverse, ch: 1 };
    const from = { u: first.u + off, ch: first.ch };
    kids.push(row('From', numInput(from, 'u', { int: true, min: off, max: 32767 + off, prefix: 'U', aria: 'From universe' }), numInput(from, 'ch', { int: true, min: 1, max: 512, prefix: 'ch', aria: 'From channel' })),
      h('div', { class: 'actions' }, h('button', { class: 'btn', type: 'button', title: 'One after another, in the order of the fixture list, from this address',
        onclick: () => { const order = project.fixtures.filter(x => list.includes(x)).map(x => x.id); addressInSequence(order, { u: from.u - off, ch: from.ch }); toast(`${order.length} fixtures one after another.`); } }, 'Address in sequence')));
  }
  if (cur && !manual) {   // the order on the output sets the addresses: move without dragging
    const chain = cur.ctrl.chains[cur.out], ids = list.map(x => x.id), pos = ids.map(id => chain.indexOf(id)).sort((a, b) => a - b);
    const first = pos[0], last = pos[pos.length - 1], b = (txt, title, fn, off) => h('button', { class: 'btn', type: 'button', title, disabled: off, onclick: fn }, txt);
    kids.push(row('Order', h('span', { class: 'readonly' }, list.length === 1 ? `#${first + 1} of ${chain.length} on OUT ${cur.out + 1}` : `#${first + 1}–${last + 1} of ${chain.length} on OUT ${cur.out + 1}`)),
      h('div', { class: 'actions' },
        b('↑ Earlier', 'One place earlier on the output (Alt ↑)', () => moveOnOutput(ids, -1), first === 0),
        b('↓ Later', 'One place later on the output (Alt ↓)', () => moveOnOutput(ids, 1), last === chain.length - 1),
        b('To start', 'First on the output', () => moveToOutputEdge(ids, false), first === 0 && last === ids.length - 1),
        b('To end', 'Last on the output', () => moveToOutputEdge(ids, true), last === chain.length - 1 && first === chain.length - ids.length)));
  }
  if (list.length > 1) kids.push(h('div', { class: 'actions' }, h('button', { class: 'btn', type: 'button', onclick: apply }, `Patch ${list.length} fixtures in list order`)));
  if (list.length === 1) {
    const box = h('div', { class: 'addr' });
    const upd = () => {
      const p = f._patch;
      box.className = 'addr';
      if (!project.controllers.length) { box.className = 'addr warn'; box.textContent = 'Add a controller in the Patch panel first.'; return; }
      if (!p) { box.className = 'addr warn'; box.textContent = 'Not patched. Choose a controller and output, or drag the fixture onto an output in the Patch panel.'; return; }
      const lines = [p.ctrl.mode === 'manual' ? `${p.ctrl.name} · ${p.ctrl.ip} · manual` : `${p.ctrl.name} · ${p.ctrl.ip} · OUT ${p.out + 1} · #${p.pos + 1} in chain`];
      if (p.first >= 0) lines.push(addrText(p));
      if (p.overflow) { box.className = 'addr err'; lines.push(`${p.overflow} pixels don't fit on this output and are not sent.`); }
      if (p.overlap) { box.className = 'addr warn'; lines.push('Its set start overlaps the channels of the fixture before it on this output.'); }
      if (p.outside) { box.className = 'addr warn'; lines.push(`Its set start, ${chLabel(f.addr, p.ctrl, ' ')}, is outside this output's ${isDdp(p.ctrl) ? 'channels' : 'universes'}, so it is not used.`); }
      if (f._clash) { box.className = 'addr warn'; lines.push(`It shares channels with ${f._clash.name}.`); }
      box.textContent = lines.join('\n');
      box.style.whiteSpace = 'pre-wrap';
    };
    upd(); binders.push(upd);
    kids.push(box);
    if (f._patch) kids.push(...advancedPatch(f));
  }
  return sec('Output', kids);
}
// Advanced patch: the fixture starts at a universe and channel set by hand, inside its output's universes, for
// example to leave a gap of channels on purpose. The fixtures after it on the output follow on from its end.
function advancedPatch(f) {
  const p = f._patch, c = p.ctrl, L = ctrlOuts(c)[p.out], base = L.base, on = { v: !!f.addr };
  const redo = () => { markPatch(); commit(); renderRight(); };
  // Manual: its address is always its own, with the next free one a click away
  if (c.mode === 'manual') {
    // where it is now: its own address, or (none yet) where it landed; typing sets its own
    const cur = () => f.addr || (p.first >= 0 ? addrOf(p, p.first) : { u: c.startUniverse, ch: 1 });
    const own = () => { manualPin(c); return (f.addr = f.addr || Object.assign({}, cur())); };
    const off = uniOff(c), next = () => { const a = manualNextFree(c, f); f.addr = a; redo(); toast(`${f.name} at ${chLabel(a, c, ' ')}, the next free address.`); };
    const res = [];
    if (isDdp(c)) {
      const run = { get v() { return cur().u * 512 + cur().ch; }, set v(x) { own(); f.addr.u = Math.floor((x - 1) / 512); f.addr.ch = (x - 1) % 512 + 1; } };
      res.push(numRow('Channel', run, 'v', { int: true, min: 1, max: 1 << 24, onCommit: redo }));
    } else {
      const u = { get v() { return cur().u + off; }, set v(x) { own().u = x - off; } }, ch = { get v() { return cur().ch; }, set v(x) { own().ch = x; } };
      res.push(row('Starts at', numInput(u, 'v', { int: true, min: off, max: 32767 + off, prefix: 'U', aria: 'Universe', onCommit: redo }),
        numInput(ch, 'v', { int: true, min: 1, max: 512, prefix: 'ch', aria: 'Channel', onCommit: redo })));
    }
    res.push(h('div', { class: 'actions' }, h('button', { class: 'btn', type: 'button', title: 'After the last channel the other fixtures on this controller use', onclick: next }, 'Next free')));
    return res;
  }
  const out = [tipRow(checkRow(isDdp(c) ? 'Set its channel' : 'Set universe and channel', on, 'v', v => {
    if (v) { const a = p.first >= 0 ? addrOf(p, p.first) : { u: base, ch: 1 }; f.addr = { u: a.u, ch: a.ch }; } else delete f.addr;
    redo();
  }), 'Where it starts, instead of right after the fixture before it. The ones after it follow on.')];
  if (f.addr && isDdp(c)) {
    // DDP: one channel number in the controller's run, from 1 (kept inside as a universe of 512 and a channel)
    const run = { get v() { return f.addr.u * 512 + f.addr.ch; }, set v(x) { f.addr.u = Math.floor((x - 1) / 512); f.addr.ch = (x - 1) % 512 + 1; } };
    out.push(numRow('Channel', run, 'v', { int: true, min: base * 512 + 1, max: (base + L.upo) * 512, onCommit: redo }));
    out.push(h('p', { class: 'note' }, `OUT ${p.out + 1}: ${uniRange(c, L)}`));
  } else if (f.addr) {
    const us = Array.from({ length: L.upo }, (_, i) => [String(uniAt(L, i)), 'U ' + uniLabel(uniAt(L, i), c)]);
    out.push(row('Universe', selectEl(us, String(f.addr.u), v => { f.addr.u = +v; redo(); }, { aria: 'Start universe' })));
    out.push(numRow('Channel', f.addr, 'ch', { int: true, min: 1, max: 512, onCommit: redo }));
    out.push(h('p', { class: 'note' }, `OUT ${p.out + 1}: ${uniRange(c, L)}`));
  }
  return out;
}
function groupSection(g, sel) {
  const px = sel.reduce((a, f) => a + pixelCount(f), 0);
  const nameIn = textInput(g, 'name', { id: 'grpName', aria: 'Group name', onInput: () => renderFxList(), onCommit: commit });
  const sw = tagSwatches(g, 'Group colour');
  // its dimmer, over the fixtures' own: a MIDI fader can drive it
  const lv = { get v() { return groupLevel(g); }, set v(x) { setGroupLevel(g, x, dim.querySelector('input[type=range]')); } };
  const dim = sliderRow('Dimmer', lv, 'v', { fmt: pct, onInput: () => remoteChanged(), onCommit: commit, midi: 'gr:' + g.id });
  dim.querySelector('input[type=range]').dataset.groupLv = g.id;
  dim.querySelector('.sval').dataset.groupPct = g.id;
  dim.title = `Dims every fixture of ${groupName(g)}, over each one's own dimmer and under the master`;
  return sec(null,
    h('h3', null, h('span', { class: 'ty', style: { display: 'flex', color: g.tag || 'var(--text2)' } }, icon('group')), 'Group'),
    row('Name', nameIn), row('Colour', sw), dim,
    h('p', { class: 'note' }, `${sel.length} fixture${sel.length === 1 ? '' : 's'} · ${fmtN(px)} pixels`));
}
function renderMulti(body, sel) {
  const px = sel.reduce((a, f) => a + pixelCount(f), 0), g = wholeGroup(sel);
  const strung = f => f.type !== 'matrix' && f.type !== 'dot';   // fixtures with a pixel count and a direction
  const tmp = { pixels: sel.find(strung) ? sel.find(strung).pixels : 0, order: sel[0].order };
  const pxIn = numInput(tmp, 'pixels', { int: true, min: 1, max: 20000, aria: 'Pixels for all', onCommit: () => { sel.forEach(f => { if (!strung(f)) return; if (lockedPitch(f)) setPixelsAtPitch(f, tmp.pixels); else f.pixels = tmp.pixels; }); markGeom(); commit(); renderRight(); } });
  body.append(...[
    g ? groupSection(g, sel) : null,
    sec(null,
      g ? h('h3', null, `All ${sel.length} fixtures`)
        : h('h3', null, `${sel.length} fixtures selected`),
      h('p', { class: 'note' }, `${fmtN(px)} pixels`),
      sel.some(strung) ? row('Pixels each', pxIn) : null,
      row('Color order', selectEl([['', 'Mixed / keep'], ...ORDERS.map(o => [o, orderLabel(o)])], sel.every(f => f.order === sel[0].order) ? sel[0].order : '', v => { if (!v) return; sel.forEach(f => { f.order = v; }); markPatch(); commit(); renderRight(); }, { aria: 'Color order for all' })),
      ...trimRows(sel),
      ...dimmingRows(sel),
      h('div', { class: 'actions' },
        h('button', { class: 'btn', type: 'button', onclick: () => { sel.forEach(f => { f.enabled = true; }); commit(); } }, 'Enable all'),
        h('button', { class: 'btn', type: 'button', onclick: () => { sel.forEach(f => { f.enabled = false; }); commit(); } }, 'Disable all'),
        h('button', { class: 'btn', type: 'button', onclick: () => { sel.forEach(f => { if (strung(f)) f.reverse = !f.reverse; }); markGeom(); commit(); } }, 'Flip direction'),
        h('button', { class: 'btn', type: 'button', title: `${MOD}L, or the lock button above the fixture list`, onclick: toggleLockSel }, lockAction(sel) === 'unlock' ? (g ? 'Unlock group' : 'Unlock all') : (g ? 'Lock group' : 'Lock all')))),
    arrangeSection(sel),
    outputSection(sel),
    sec(null, selectionActions())].filter(Boolean));
}

/* ---------- zones ---------- */
function zoneOpacityInput(z, width) {
  const driven = xfDriven(z);   // on the X-Fader: the most it reaches
  const r = h('input', { type: 'range', min: 0, max: 1, step: 0.01, value: z.opacity, 'data-zone-op': z.id,
    title: driven ? z.name + ': the most it reaches; the X-Fader mixes within it' : z.name + ' opacity (its master)', 'aria-label': z.name + ' opacity' });
  r.addEventListener('input', () => setZoneOpacity(z, parseFloat(r.value), r));
  r.addEventListener('change', commitSoft);
  r.addEventListener('click', e => e.stopPropagation());
  return midiSlot(r, 'z:' + z.id, width);   // a MIDI fader can drive it
}
const zoneTag = z => h('span', { class: 'ztag', style: { borderColor: z.tag || 'var(--muted)' } });
function renderZoneInspector(body) {
  const z = selZone();
  if (!z) { body.append(sec('Zones', h('p', { class: 'note' }, 'No zones yet. Drag on the stage to draw one.'))); return; }
  const i = project.zones.indexOf(z);
  const sizeTxt = h('span', { class: 'mono muted', style: { letterSpacing: 0, textTransform: 'none' } });
  const upd = () => { sizeTxt.textContent = `${z.w} × ${z.h}`; };
  upd(); binders.push(upd);
  const g = o => Object.assign({ int: true, onInput: () => { clampZone(z); syncInspector(); }, onCommit: () => { clampZone(z); commit(); syncInspector(); } }, o);
  const sw = tagSwatches(z, 'Zone colour');
  body.append(sec(null,
    h('h3', null, h('span', { class: 'ty', style: { display: 'flex', color: 'var(--text2)' } }, icon('zone')), 'Zone', h('span', { class: 'fill' }), sizeTxt),
    row('Name', textInput(z, 'name', { id: 'zoneName', aria: 'Zone name', onInput: () => refreshScenes(), onCommit: () => { commit(); renderSrcList(); } })),
    row('Colour', sw),
    row('Opacity', h('div', { class: 'slider' }, zoneOpacityInput(z, 150), h('span', { class: 'mono', 'data-zone-pct': z.id }, pct(z.opacity))))));
  body.append(sec('Area',
    row('Position', numInput(z, 'x', g({ prefix: 'X', min: 0, aria: 'Zone X' })), numInput(z, 'y', g({ prefix: 'Y', min: 0, aria: 'Zone Y' }))),
    row('Size', numInput(z, 'w', g({ prefix: 'W', min: 1, aria: 'Zone width' })), numInput(z, 'h', g({ prefix: 'H', min: 1, aria: 'Zone height' }))),
    h('div', { class: 'actions' },
      h('button', { class: 'btn', type: 'button', disabled: !ui.sel.size, title: ui.sel.size ? '' : 'Select fixtures first (Select tool, V)', onclick: () => fitZone(z) }, 'Fit to selected fixtures'),
      h('button', { class: 'btn', type: 'button', onclick: () => { Object.assign(z, { x: 0, y: 0, w: project.settings.compW, h: project.settings.compH }); commit(); renderRight(); } }, 'Whole canvas'))));
  const inside = fixturesInZone(z), over = zoneAbove(i);
  body.append(sec('Lights in this zone',
    inside.list.length ? h('div', { class: 'chipsline' }, inside.list.map(f => h('span', { class: 'badge' }, f.name))) : h('p', { class: 'note' }, 'No fixtures inside this zone yet.'),
    over && inside.px ? h('p', { class: 'note' }, `${over.name} covers it at ${pct(over.opacity)}`) : null));
  body.append(sec('Content and order',
    h('div', { class: 'actions' },
      h('button', { class: 'btn', type: 'button', onclick: () => { ui.rightTab = 'content'; renderRight(); } }, 'Edit layers'),
      h('button', { class: 'btn', type: 'button', disabled: i === project.zones.length - 1, onclick: () => moveZone(z, 1) }, 'Move up'),
      h('button', { class: 'btn', type: 'button', disabled: i === 0, onclick: () => moveZone(z, -1) }, 'Move down')),
    h('div', { class: 'actions' },
      h('button', { class: 'btn', type: 'button', onclick: () => duplicateZone(z) }, 'Duplicate'),
      h('button', { class: 'btn danger-t', type: 'button', onclick: () => deleteZone(z) }, 'Delete zone'))));
}

/* ---------- content tab ---------- */
// A row's trash button: shown on the row pointed at or selected; Ctrl Z brings back what it removes
const trashBtn = (label, fn, cls = '') => h('button', { class: 'x del ' + cls, type: 'button', title: label, 'aria-label': label, onclick: e => { e.stopPropagation(); fn(); } }, icon('trash'));
function zonesSection() {
  const cur = selZone();
  const list = h('ul', { class: 'list zones' });
  for (const z of project.zones.slice().reverse()) {
    const names = z.layers.filter(L => L.on && L.src && srcById(L.src)).map(L => srcById(L.src).name);
    const li = h('li', { class: z === cur ? 'sel' : '', 'data-id': z.id, title: `${z.name} · ${z.w} × ${z.h} at ${z.x}, ${z.y}\nDrag to change the order: zones higher in the list cover the ones below`, onclick: () => selectZone(z) },
      zoneTag(z), h('span', { class: 'zn' }, h('span', { class: 'nm' }, z.name), h('span', { class: 'sub' }, names.join(' · ') || 'Empty')),
      zoneOpacityInput(z, 64), trashBtn(`Delete ${z.name}`, () => deleteZone(z), 'map-only'));
    reorderable(li, li, 'zone', () => [z.id], ([id], after) => moveZoneTo(id, z, after));
    onRightClick(li, e => zoneMenu(e, z));
    list.append(li);
  }
  if (!project.zones.length) list.append(emptyRow('No zones yet.'));
  return sec(null, h('h3', null, 'Zones', h('span', { class: 'fill' }),
    h('button', { class: 'btn sm map-only', type: 'button', title: 'Add a zone around the selected fixtures (or the whole canvas), under the others', onclick: newZoneFromUI }, '+ Zone')), list);
}
function layersSection(z) {
  const cur = selLayer();
  const list = h('ul', { class: 'list layers' });
  for (const L of z.layers.slice().reverse()) {
    const i = z.layers.indexOf(L) + 1, src = srcById(L.src);
    const op = h('input', { type: 'range', min: 0, max: 1, step: 0.01, value: L.opacity, title: 'Opacity', 'aria-label': `Layer ${i} opacity` });
    op.addEventListener('input', () => { L.opacity = parseFloat(op.value); syncInspector(); });
    op.addEventListener('change', lookEdited);
    op.addEventListener('click', e => e.stopPropagation());
    binders.push(() => { if (document.activeElement !== op) op.value = L.opacity; });
    const eye = h('button', { class: 'x eye', type: 'button', title: L.on ? 'Hide layer' : 'Show layer', 'aria-label': (L.on ? 'Hide' : 'Show') + ' layer ' + i,
      onclick: e => { e.stopPropagation(); L.on = !L.on; syncMedia(); commit(); renderRight(); renderSrcList(); } }, icon(L.on ? 'eye' : 'eyeOff'));
    const mv = (txt, d, off, label) => h('button', { type: 'button', disabled: off, title: label, 'aria-label': `${label}: layer ${i}`, onclick: e => { e.stopPropagation(); moveLayer(z, L, d); } }, txt);
    const li = h('li', { class: (L === cur ? 'sel ' : '') + (L.on ? '' : 'off ') + (src ? '' : 'nosrc'), 'data-id': L.id, title: `Drag, or ↑ ↓, to change the order: layers higher in the list cover the ones below. ${MOD}D duplicates the selected layer`, onclick: () => { ui.layer = L.id; renderRight(); renderSrcList(); } },
      h('span', { class: 'pgrip', 'aria-hidden': 'true' }), eye, h('span', { class: 'meta' }, i), h('span', { class: 'nm' }, src ? src.name : 'Empty'),
      h('span', { class: 'meta bl', title: L.blend === 'alpha' ? null : BLENDS[BLEND_IDX[L.blend]][1] }, L.blend === 'alpha' ? '' : BLEND_SHORT[L.blend] || BLENDS[BLEND_IDX[L.blend]][1]),
      h('span', { class: 'mv' }, mv('↑', 1, i === z.layers.length, 'Move up'), mv('↓', -1, i === 1, 'Move down')), op, trashBtn(`Remove layer ${i}`, () => removeLayer(z, L)));
    reorderable(li, li, 'layer', () => [L.id], ([id], after) => moveLayerTo(z, id, L, after));
    onRightClick(li, e => layerMenu(e, z, L));
    list.append(li);
  }
  if (!z.layers.length) list.append(emptyRow('No layers: click a source to play one.'));
  return sec(null, h('h3', null, 'Layers', h('span', { style: { color: z.tag || 'var(--text2)', letterSpacing: '.06em' } }, '· ' + z.name), h('span', { class: 'fill' }),
    h('button', { class: 'btn sm', type: 'button', title: 'Add an empty layer above the selected one', onclick: () => addLayer(z) }, '+ Layer')), list);
}
function renderContentTab(body) {
  if (!mixer.ok) body.append(sec('Content', h('div', { class: 'errbox' }, 'WebGL is off or unavailable in this browser, so content cannot be rendered. Use Chrome or Edge with hardware acceleration on.')));
  body.append(zonesSection());
  const z = selZone();
  if (!z) return;
  body.append(layersSection(z));
  const L = selLayer();
  if (!L) return;
  const n = z.layers.indexOf(L) + 1;
  const src = srcById(L.src);
  body.append(sec('Layer ' + n,
    row('Source', selectEl([['', 'Empty'], ...project.sources.map(s => [s.id, s.name])], L.src || '', v => { loadSource(v || null, L); commit(); renderRight(); renderSrcList(); }, { aria: 'Layer source' })),
    Object.assign(row('Blend', selectEl(BLENDS, L.blend, v => { L.blend = v; commit(); renderRight(); }, { aria: 'Blend mode' })), { title: BLEND_NOTES[L.blend] }),   // what the blend does, on pointing
    sliderRow('Opacity', L, 'opacity', { fmt: pct, onInput: () => syncInspector(), onCommit: lookEdited })));
  if (!src) { body.append(sec(null, h('p', { class: 'note' }, 'Empty: click a source to play it here.'))); return; }

  // live picture of this layer, in the zone's proportions
  const ar = z.w / z.h, ph = clamp(Math.round(276 / ar), 36, 110), pw = Math.min(276, Math.round(ph * ar));
  const pv = h('canvas', { class: 'lpreview', width: pw, height: ph, 'aria-label': 'Live preview of this layer' });
  preview = { layer: L, canvas: pv };
  const rt = src.kind === 'isf' ? runtimeOf(src) : null;
  const head = [pv];
  if (!src.builtin) head.push(row('Name', textInput(src, 'name', { aria: 'Source name', onInput: renderSrcList, onCommit: commit })));
  body.append(sec(src.name, head));

  if (rt && rt.error) body.append(sec('Shader error', h('div', { class: 'errbox' }, rt.error)));
  if (src.kind === 'isf' && rt && rt.R) {
    // (the macros act on stored scenes only: with none playing here, nothing follows them; the marks look as they sync)
    const ctl = [], roles = macroRolesOf(src, rt);
    for (const inp of isfInputs(src)) {
      if (!inputShown(inp, L, src)) continue;   // (the Rainbow's colours past how many it uses)
      const label = inp.LABEL || inp.NAME, t = `p:${src.id}:${inp.NAME}`, first = ctl.length;   // t: what a MIDI control drives through it
      // the layer's own value, read again on each sync (a MIDI control may have moved it)
      const set = v => setParam(L, src, inp.NAME, v);
      const holder = { get v() { return paramValue(L, src, inp); }, set v(x) { set(x); } };
      if (inp === rt.speed) {   // 0–100 % of the full speed, and a button for reverse
        let dir = holder.v < 0 ? -1 : 1;
        const M = speedTop(inp), sp = { get pct() { return Math.min(100, Math.abs(holder.v) / M * 100); }, set pct(x) { set(dir * x / 100 * M); } };
        const rev = h('button', { class: 'btn sm rev' + (dir < 0 ? ' on' : ''), type: 'button', title: 'Run it in reverse', 'aria-pressed': String(dir < 0), onclick: () => {
          dir = -dir; rev.classList.toggle('on', dir < 0); rev.setAttribute('aria-pressed', String(dir < 0)); set(dir * sp.pct / 100 * M); commit();
        } }, 'Reverse');
        const r = sliderRow('Speed', sp, 'pct', { min: 0, max: 100, step: 0.5, fmt: v => Math.round(v) + '%', onCommit: commit, midi: t });
        ctl.push(r, h('div', { class: 'row' }, h('span', { class: 'lbl' }), h('div', null, rev)));   // Reverse under the slider
      } else if (isAngle(inp)) {   // in degrees: whole degrees, notches of 5°, round the circle, and buttons every 45°
        const min = inp.MIN, max = inp.MAX;
        const pre = anglePresets(label, holder, min, max, v => { holder.v = v; set(v); syncInspector(); commit(); });
        ctl.push(sliderRow(label, holder, 'v', { min, max, step: 1, notch: 5, wrap: max - min === 360, fmt: v => fmtV(Math.round(v * 10) / 10) + '°', onInput: () => pre._sync(), onCommit: commit, midi: t }), pre);
      } else if (inp.TYPE === 'float' || inp.TYPE === 'int') {
        const min = inp.MIN ?? 0, max = inp.MAX ?? 1;
        ctl.push(sliderRow(label, holder, 'v', { min, max, step: inp.TYPE === 'int' ? 1 : (max - min) / 500, int: inp.TYPE === 'int', fmt: v => (Math.abs(v) >= 100 ? v.toFixed(0) : v.toFixed(2)), onCommit: commit, midi: t }));
      } else if (inp.TYPE === 'long') {
        const vals = inp.VALUES || [], labs = inp.LABELS || vals;
        // (a choice others are shown by draws the tab again, so they come and go)
        const shows = isfInputs(src).some(o => isObj(o.OLM_IF) && inp.NAME in o.OLM_IF);
        const sel = selectEl(vals.map((v, i) => [v, labs[i]]), holder.v, v => { set(parseInt(v, 10)); commit(); if (shows) renderRight(); }, { aria: label });
        binders.push(() => { if (document.activeElement !== sel) sel.value = String(holder.v); });
        ctl.push(row(label, midiSlot(sel, t)));
      } else if (inp.TYPE === 'bool') {
        ctl.push(midiButton(checkRow(label, holder, 'v', () => commit()), t));
      } else if (inp.TYPE === 'event') {
        ctl.push(row(label, midiButton(h('button', { class: 'btn', type: 'button', onclick: () => { set(true); setTimeout(() => set(false), 80); } }, 'Trigger'), t)));
      } else if (inp.TYPE === 'color') {
        // while it follows a colour macro that is on, it shows that colour (what goes out); a colour chosen here is this
        // layer's alone: it stops following the macro, the other layers keep following it, and "Follow … again" undoes it
        const via = () => (roles[inp.NAME] && zoneFollows(z) && macroActive(roles[inp.NAME], macrosOf(z)) && !ownsCtl(L, src.id, inp.NAME) ? roles[inp.NAME] : null);
        const get = () => (via() ? macroRgb(macrosOf(z)[via()]).concat(1) : paramValue(L, src, inp));
        const put = c => {
          if (via()) setOwnCtl(L, src.id, inp.NAME, true);
          set(c);
        };
        const cr = colorRow(label, get, put, () => commit(), `${L.id}:${src.id}:${inp.NAME}`, palLinker(L, src.id, inp.NAME));
        const sw = cr.querySelector('.cswatch');
        binders.push(() => sw._show(get()));
        ctl.push(cr);
        if (roles[inp.NAME]) macroMark(cr, roles[inp.NAME], { L, src, name: inp.NAME }, z);
      } else if (inp.TYPE === 'point2D') {
        const pt = { x: holder.v[0], y: holder.v[1] };
        const up = () => set([pt.x, pt.y]);
        ctl.push(row(label, numInput(pt, 'x', { prefix: 'X', step: 0.01, onInput: up, onCommit: commit }), numInput(pt, 'y', { prefix: 'Y', step: 0.01, onInput: up, onCommit: commit })));
      }
      // the macro it follows, marked on its name (the first of its rows with one: Speed's Reverse comes after it)
      if (roles[inp.NAME] && inp.TYPE !== 'color') macroMark(ctl.slice(first).find(e => isEl(e) && ((e.querySelector('.lbl') || {}).textContent || (e.classList.contains('checkrow') && e.textContent))), roles[inp.NAME], null, z);
    }
    ctl.push(...macroLinksFold(src, rt));
    ctl.push(h('div', { class: 'actions' }, h('button', { class: 'btn sm', type: 'button', onclick: () => { delete L.params[src.id]; commit(); renderRight(); } }, 'Reset to defaults')));
    if (rt.audio && rt.audio.length) ctl.unshift(tempoNote(rt.audio.some(i => i.NAME.startsWith('audio'))));   // it follows the music
    if (rt.touch && rt.touch.length) ctl.unshift(touchNote(selZone()));   // it follows a finger
    body.append(sec('Parameters', ctl));
  }
  if (src.kind === 'chase') body.append(chaseSection(L, src));
  if (src.kind === 'ambilight') body.append(ambilightSection(L, src));   // ui-videoin.js
  if (src.kind === 'paint') body.append(paintSection(selZone(), L, src));   // ui-touch.js
  if (src.kind === 'fxcolor') body.append(fxColorSection(L, src));   // ui-tempo.js
  if (isDeviceSource(src)) body.append(...deviceSections(src));
  if (src.kind === 'image' || src.kind === 'video') {
    const el = mediaEls.get(src.id);
    const k = [];
    if (!el) k.push(h('p', { class: 'note warn' }, 'Not loaded: load the file again.'));
    k.push(h('div', { class: 'actions' }, h('button', { class: 'btn', type: 'button', onclick: () => pickMedia(src) }, el ? 'Replace file…' : 'Load file…')));
    k.push(row('Fit', seg(FIT_OPTIONS, src.fit || 'fit', v => { src.fit = v; markThumb(src); commit(); })));
    if (src.kind === 'video') k.push(...videoControls(src, el));
    body.append(sec('Media', k));
  }
  if (src.kind === 'screen') {
    const el = mediaEls.get(src.id);
    body.append(sec('Screen capture',
      h('div', { class: 'actions' }, el ? h('button', { class: 'btn', type: 'button', onclick: () => stopCapture(src) }, 'Stop capture') : h('button', { class: 'btn primary', type: 'button', onclick: () => startCapture(src) }, 'Choose window…')),
      row('Fit', seg(FIT_OPTIONS, src.fit || 'stretch', v => { src.fit = v; commit(); }))));
  }
  if (isStream(src)) {
    const st = streamState(src), shared = isShared(src), size = (streams.status[streamKey(src)] || {}).size;
    const say = { ok: `Receiving${size ? `, ${size[0]} × ${size[1]}` : ''}.`, connecting: 'Connecting…',
      waiting: 'No picture from it for a moment: is the program sending?', error: shareForeign(src) ? `${STREAM_PROTOS[src.proto]} is for ${src.proto === 'syphon' ? 'Macs' : 'Windows'}.${shareProto() ? ` Choose a ${STREAM_PROTOS[shareProto()]} source here instead.` : ''}` : (streams.info && streams.info[src.proto] && streams.info[src.proto].note) || 'Can’t connect to it.',
      off: REMOTE_CLIENT ? 'It plays on the main computer.' : 'JGPix isn’t connected to its bridge (noupix.py), which receives the streams.' }[st];
    body.append(sec(STREAM_PROTOS[src.proto] + (shared ? '' : ' stream'),
      row('Source', h('span', { class: 'vname', title: src.stream }, src.stream || 'None')),
      h('p', { class: 'note' + (st === 'ok' ? '' : ' warn') }, say),
      REMOTE_CLIENT ? null : h('div', { class: 'actions' }, h('button', { class: 'btn', type: 'button', onclick: () => streamPicker(src) }, 'Choose source…')),
      shared ? tipRow(row('Quality', seg([[0, 'Light'], [1, '720p'], [2, '1080p']], src.hq, v => setStreamQuality(src, +v))),
        'Light is 640 pixels wide, plenty for most fixtures. 720p is 1,280 wide. 1080p is 1,920 wide, at 30 pictures a second, and works the computer hardest.')
      : row('Quality', seg([['light', 'Light'], ['full', 'Full']],
        src.hq ? 'full' : 'light', v => setStreamQuality(src, v === 'full'))),
      row('Fit', seg(FIT_OPTIONS, src.fit || 'fit', v => { src.fit = v; markThumb(src); commit(); }))));
    if (shared) body.append(videoProcSection(src));
  }
  body.append(sec('Transition', tipRow(sliderRow('Crossfade', project.settings, 'transition', { min: 0, max: 5, step: 0.1, fmt: v => v.toFixed(1) + ' s', onCommit: commit }),
    'The fade when you click a source to play it in a layer. Scenes have their own.')));
}
// A shader control that is an angle in degrees: a float named or labelled angle or rotation, with a range of 45° to 360°
// (one in radians, 0 to 6.28, stays a plain slider)
const isAngle = inp => inp.TYPE === 'float' && /angle|rotat/i.test(inp.NAME + ' ' + (inp.LABEL || '')) && isFinite(inp.MIN) && isFinite(inp.MAX) && inp.MAX - inp.MIN >= 45 && inp.MAX - inp.MIN <= 360;
// Buttons for the angles every 45° in the control's range, under its slider; the one it is at is lit
function anglePresets(label, holder, min, max, pick) {
  const vals = [];
  for (let a = Math.ceil(min / 45) * 45; a <= max && a < min + 360; a += 45) vals.push(a);
  const same = (v, a) => Math.abs(v - a) < 1e-6 || (max - min === 360 && Math.abs(Math.abs(v - a) - 360) < 1e-6);
  const btns = vals.map(a => h('button', { type: 'button', title: `Set ${label.toLowerCase()} to ${a}°`, onclick: () => pick(a) }, a + '°'));
  const sync = () => btns.forEach((b, i) => { const on = same(holder.v, vals[i]); b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); });
  sync();
  binders.push(sync);
  const el = h('div', { class: 'seg angles', role: 'group', 'aria-label': label + ': quick angles' }, btns);
  el._sync = sync;
  return el;
}
// The video options in the Content tab: a timeline with the trim, how it plays, speed and sound
function videoControls(src, el) {
  fixVideoOptions(src);
  const apply = () => applyVideoOptions(src, el);
  const changed = () => { apply(); commit(); renderRight(); };
  const k = [];
  const dur = el && isFinite(el.duration) ? el.duration : 0;
  if (el) k.push(h('p', { class: 'note mono' }, `${el.videoWidth} × ${el.videoHeight} · ${dur ? fmtDur(dur) : '…'}`));
  // timeline: the whole video, the trimmed part lit, the playhead. Click or drag on it to go to a moment; drag the
  // handles at the ends of the lit part to trim the start and the end.
  const span = h('i', { class: 'span' }), head = h('i', { class: 'head' });
  const hIn = h('i', { class: 'trim in', title: 'Drag to trim the start' }), hOut = h('i', { class: 'trim out', title: 'Drag to trim the end' });
  const tl = h('div', { class: 'vtl', title: 'Click or drag to go to a moment' }, span, head, hIn, hOut);
  const place = () => {
    if (!tl.isConnected) return;
    const d = el && isFinite(el.duration) ? el.duration : 0;
    if (d) {
      const [a, b] = videoSpan(src, el), e = Math.min(b, d);
      span.style.left = hIn.style.left = (a / d * 100) + '%'; span.style.width = ((e - a) / d * 100) + '%'; hOut.style.left = (e / d * 100) + '%';
      head.style.left = (el.currentTime / d * 100) + '%';
      pos.textContent = trimming ? `${trimming === 'in' ? 'Start' : 'End'} ${fmtDur(trimming === 'in' ? a : e)}` : `${fmtDur(el.currentTime)} / ${fmtDur(d)}`;
    }
    requestAnimationFrame(place);
  };
  const pos = h('span', { class: 'mono muted' }, '');
  let trimming = null;
  const timeAt = e => { const r = tl.getBoundingClientRect(); return clamp((e.clientX - r.left) / r.width, 0, 1) * el.duration; };
  const go = t => { el.currentTime = t; el._done = false; };
  const seek = e => { if (el && dur) go(timeAt(e)); };
  // Dragging a handle moves that end of the trim (at least 0.1 s of video stays) and shows the frame there
  const trim = e => {
    const t = Math.round(timeAt(e) * 100) / 100, [a, b] = videoSpan(src, el), end = Math.min(b, el.duration);
    if (trimming === 'in') { src.trimIn = clamp(t, 0, Math.max(0, end - 0.1)); go(src.trimIn); }
    else { const v = clamp(t, a + 0.1, el.duration); src.trimOut = v >= el.duration - 0.05 ? 0 : v; go(Math.min(v, el.duration - 0.01)); }
    apply();
  };
  tl.addEventListener('pointerdown', e => {
    if (!el || !dur) return;
    tl.setPointerCapture(e.pointerId);
    if (e.target !== hIn && e.target !== hOut) { seek(e); tl.onpointermove = seek; return; }
    tl.classList.add('trimming');
    // Handles on top of each other: dragging left moves the start, dragging right the end
    const x0 = e.clientX, close = Math.abs(hIn.getBoundingClientRect().left - hOut.getBoundingClientRect().left) < 12;
    trimming = close ? null : e.target === hIn ? 'in' : 'out';
    if (trimming) trim(e);
    tl.onpointermove = ev => { if (!trimming) { if (ev.clientX === x0) return; trimming = ev.clientX < x0 ? 'in' : 'out'; } trim(ev); };
  });
  tl.addEventListener('pointerup', () => { tl.onpointermove = null; if (tl.classList.contains('trimming')) { const did = trimming; trimming = null; tl.classList.remove('trimming'); if (did) { commit(); renderRight(); } } });
  if (el) { k.push(tl, h('div', { class: 'vtlpos' }, pos)); requestAnimationFrame(place); }
  // Restart, Play, Pause; a pause is for now only, it isn't saved
  const playing = el && !el.paused && !el._held && !el._done;
  const tb = (label, name, on, title, onclick) => h('button', { class: 'btn sm' + (on ? ' on' : ''), type: 'button', disabled: !el, title, 'aria-label': label, 'aria-pressed': on ? 'true' : 'false', onclick }, icon(name));
  k.push(h('div', { class: 'transport', role: 'group', 'aria-label': 'Play the video' },
    tb('Restart', 'restart', false, 'Restart: play again from its start', () => { el._held = false; restartVideo(src, el); renderRight(); }),
    tb('Play', 'play', playing, 'Play', () => { el._held = false; if (el._done) restartVideo(src, el); else playVideo(src, el); renderRight(); }),
    tb('Pause', 'pause', el && !playing, 'Pause here', () => { el._held = true; el.pause(); renderRight(); })));
  if (!REMOTE_CLIENT) k.push(tipRow(h('div', { class: 'actions' }, h('button', { class: 'btn sm rec', type: 'button', disabled: !el || recOn(), onclick: () => recordDialog({ video: src.id }) }, h('i'), 'Record this video…')),
    'Plays it once from its start and records the lights, stopping by itself when it ends: for Player mode, or Falcon Player.'));
  // End shows the real end time; at (or past) the video's end it means "to the end" (0)
  const out = { v: src.trimOut || dur };
  const trimIn = numInput(src, 'trimIn', { min: 0, max: dur || 1e6, step: 0.1, aria: 'Start of the video, in seconds', onCommit: changed });
  const trimOut = numInput(out, 'v', { min: 0, max: dur || 1e6, step: 0.1, aria: 'End of the video, in seconds', onCommit: () => { src.trimOut = dur && out.v >= dur - 0.05 ? 0 : out.v; changed(); } });
  k.push(row('Start (s)', trimIn), row('End (s)', trimOut));
  k.push(h('div', { class: 'actions' },
    h('button', { class: 'btn sm', type: 'button', disabled: !el, title: 'The video starts here', onclick: () => { src.trimIn = Math.round(el.currentTime * 10) / 10; if (src.trimOut && src.trimOut <= src.trimIn) src.trimOut = 0; changed(); } }, 'Start here'),
    h('button', { class: 'btn sm', type: 'button', disabled: !el, title: 'The video ends here', onclick: () => { const t = Math.round(el.currentTime * 10) / 10; if (t > src.trimIn) { src.trimOut = t; changed(); } } }, 'End here'),
    h('button', { class: 'btn sm', type: 'button', disabled: !(src.trimIn || src.trimOut), onclick: () => { src.trimIn = 0; src.trimOut = 0; changed(); } }, 'Whole video')));
  k.push(row('Play', seg([[true, 'Loop'], [false, 'Once']], src.loop !== false, v => { src.loop = v === true || v === 'true'; if (src.loop && el) { el._done = false; playVideo(src, el); } changed(); })));
  if (src.loop === false) k.push(row('At the end', seg([[true, 'Last frame'], [false, 'Black']], src.endHold !== false, v => { src.endHold = v === true || v === 'true'; changed(); })));
  k.push(checkRow('Restart each time it is shown', src, 'restart', () => commit()));
  k.push(sliderRow('Speed', src, 'rate', { min: 0.1, max: 4, step: 0.05, fmt: v => v.toFixed(2) + '×', onInput: v => { if (el) el.playbackRate = v; }, onCommit: commit }));
  k.push(checkRow('Play its sound', src, 'audio', () => { apply(); if (el && src.audio && !el.paused) playVideo(src, el); commit(); renderRight(); }));
  if (src.audio) k.push(sliderRow('Volume', src, 'volume', { min: 0, max: 1, step: 0.01, fmt: pct, onInput: apply, onCommit: commit }),
    tipRow(checkRow('Volume follows its zone’s level', src, 'volFollow', () => { apply(); commit(); }), 'Fading the zone (its fader, the X-Fader) or the layer fades the sound with the picture.'));
  if (el && el._done) k.push(h('p', { class: 'note' }, src.endHold !== false ? 'Ended: holding its last frame.' : 'Ended: black.'));
  return k;
}

/* ---------- settings tab ---------- */
// The options of what goes out, for the Output settings window: ArtSync for the controllers on Art-Net, the priority
// and multicast for those on sACN (each controller has its protocol, in the Patch tab)
function protocolRows(s) {
  const changed = () => { markPatch(); commit(); updateBridgeUI(); openOutputSettings(true); };
  const rows = [h('h4', null, h('span', { class: 'pname' }, 'Art-Net')),
    tipRow(checkRow('Send ArtSync after each frame', s, 'artSync', commit), 'Nodes that support it update all universes at the same moment. Leave it off otherwise: some stop outputting while they wait for a sync.'),
    h('h4', null, h('span', { class: 'pname' }, 'sACN')),
    tipRow(numRow('Priority', s, 'sacnPriority', { min: 0, max: 200, step: 1, int: true, onCommit: commit }), '0 to 200, 100 by default. A receiver getting a universe from two sources takes the higher priority: give a desk more to let it take over.'),
    tipRow(row('Send to', seg([['unicast', 'Unicast'], ['multicast', 'Multicast']], s.sacnMulticast ? 'multicast' : 'unicast', v => { s.sacnMulticast = v === 'multicast'; changed(); })),
      'Unicast: to each controller\'s address. Multicast: to the universe\'s group (239.255.x.x), so each universe can be used by one controller only.')];
  // how each Art-Net device numbers its universes (Advatek shows 0 as 1): only what nouPix shows changes
  const an = project.controllers.filter(c => !isSacn(c) && !isDdp(c));
  if (an.length) {
    rows.push(h('h4', null, h('span', { class: 'pname' }, 'Universe numbers')),
      h('p', { class: 'note' }, 'How each Art-Net device numbers its universes. Some show universe 0 as 1. Only the numbers JGPix shows change.'));
    for (const c of an) rows.push(h('div', { class: 'unum' }, row(c.name, seg([['0', 'From 0'], ['1', 'From 1']], c.from1 ? '1' : '0', v => {
      if (v === '1') c.from1 = true; else delete c.from1; markPatch(); commit(); renderRight(); openOutputSettings(true); }))));
  }
  if (usesSacn() && bridge.hello && !(bridge.hello.protocols || []).includes('mixed'))
    rows.push(h('p', { class: 'note warn' }, 'This computer\'s JGPix is older: update it to send sACN and Art-Net together.'));
  return rows;
}
// Settings in six sections: the first five are saved with the project, the last one is this computer's
function renderSettings(body) {
  const s = project.settings;
  let before = [s.compW, s.compH];
  const onSize = () => { fitZonesToCanvas(...before); before = [s.compW, s.compH]; markGeom(); commit(); };
  body.append(sendSection(s));
  body.append(sec('Pixels',
    tipRow(sliderRow('Gamma', s, 'gamma', { min: 1, max: 3, step: 0.05, fmt: v => v.toFixed(2), onCommit: commit }),
      'For new fixtures. Each fixture has its own (Inspector → Pixels), as LED types differ; Apply to all sets it on every one.'),
    h('div', { class: 'actions' }, h('button', { class: 'btn', type: 'button', disabled: !project.fixtures.length, onclick: () => {
      project.fixtures.forEach(f => { f.gamma = s.gamma; }); commit(); toast(`Gamma ${s.gamma.toFixed(2)} set on all ${project.fixtures.length} fixtures. ${MOD}Z undoes.`); } }, 'Apply to all fixtures')),
    tipRow(row('White', selectEl([['off', 'Off: W stays 0'], ['sub', 'W = min(RGB), subtract'], ['add', 'W = min(RGB), keep RGB']], s.whiteMode, v => { s.whiteMode = v; commit(); }, { aria: 'White channel mode' })),
      'For RGBW fixtures: how the white channel is made from the colour.')));
  body.append(sec('Canvas',
    tipRow(row('Size', numInput(s, 'compW', { prefix: 'W', int: true, min: 16, max: 8192, onCommit: onSize }), numInput(s, 'compH', { prefix: 'H', int: true, min: 16, max: 8192, onCommit: onSize })),
      'Content is drawn at this size and sampled at each pixel. Fixture positions are in these units.'),
    numRow('Grid', s, 'grid', { min: 1, max: 500, step: 1, onCommit: commit }),
    tipRow(checkRow('Snap to grid', ui, 'snap', () => { $('#vSnap').checked = ui.snap; savePrefs(); }), 'Hold Alt while dragging to place freely.'),
    h('div', { class: 'actions' },
      h('button', { class: 'btn', type: 'button', title: 'An image (your layout SVG, a plan) drawn over the stage, to trace fixtures on', onclick: () => $('#fileGuide').click() }, 'Load guide image…'),
      project.guide ? h('button', { class: 'btn', type: 'button', onclick: () => { project.guide = null; guideImg = null; commit(); renderRight(); } }, 'Remove guide') : null),
    project.guide ? sliderRow('Guide opacity', ui, 'guideOp', { fmt: pct, onInput: savePrefs }) : null));
  body.append(sec('Scenes',
    tipRow(numRow('Default fade', s, 'fade', { min: 0, max: 60, step: 0.1, onCommit: commit }), 'The fade new scenes get, in seconds (0 cuts). Each scene keeps its own, on its button.'),
    tipRow(checkRow('Auto snapshot', s, 'sceneShots', () => commit()), 'Storing or updating a scene also takes its snapshot.')));
  if (REMOTE_CLIENT) return;
  body.append(tempoSection());
  body.append(remoteSection());
  // this computer's: not in the project
  const parts = [row('Look', seg([['dark', 'Black'], ['light', 'White']], ui.theme === 'light' ? 'light' : 'dark', v => setTheme(v)))];
  const box = h('input', { type: 'checkbox', checked: isStartupProject(), disabled: !bridge.connected, onchange: e => { setStartupProject(e.target.checked); renderRight(); } });
  const other = bridge.hello && bridge.hello.startup && !isStartupProject() ? bridge.hello.startup.name : '';
  parts.push(tipRow(h('label', { class: 'checkrow' }, box, 'Open this project when JGPix starts'),
    'For a computer that starts JGPix by itself: it opens this project, playing its scenes and playlists set to play on open.'));
  if (other) parts.push(h('p', { class: 'note' }, `Now ${other} opens at start.`));
  if (libraryOk()) {
    const info = h('span', { class: 'readonly' }, '…');
    parts.push(tipRow(row('Media library', info), 'Images and videos are copied here once, so projects open with them on this computer. Export package (Project menu) takes them to another.'),
      h('div', { class: 'actions' }, h('button', { class: 'btn', type: 'button', title: 'Remove the files this project doesn’t use from the library', onclick: () => cleanLibraryDialog() }, 'Clean up…')));
    fetch('/media-info').then(r => r.json()).then(r => { info.textContent = fmtBytes(r.library); info.title = r.dir; }).catch(() => {});
  }
  parts.push(tipRow(checkRow('Look for new nouPix versions', ui, 'updates', savePrefs), 'When JGPix starts and once a day, it asks GitHub for the latest release of nouPix, which JGPix is based on, and tells you if there is a newer one. It downloads and installs nothing.'),
    h('div', { class: 'actions' }, h('button', { class: 'btn', type: 'button', onclick: () => checkUpdates(true) }, 'Check now')));
  body.append(sec('This computer', parts));
  // Supporting nouPix: always here, never pushed; the occasional question (app.js, supportAsk) can be turned off
  if (!REMOTE_CLIENT) {
    const ask = h('input', { type: 'checkbox', id: 'supportAsk', checked: !ui.supportNever, onchange: e => { ui.supportNever = !e.target.checked; savePrefs(); } });
    body.append(sec('Support nouPix',
      h('p', { class: 'note' }, 'JGPix is built on nouPix, which is free and open source. If it helps your work, you can support its makers.'),
      h('div', { class: 'actions' }, h('button', { class: 'btn', type: 'button', onclick: openSponsor }, 'Sponsor on GitHub')),
      h('label', { class: 'checkrow', for: 'supportAsk' }, ask, 'Ask me now and then')));
  }
}
// What goes out to the lights: sending on or off, the protocol and its options, the frame rate, and, only when the
// page can't find noupix.py by itself, its address; the app always uses its own. Output is on from the start. A device sees the protocol
// only.
function sendSection(s) {
  const fps = frameRateRow(s);
  if (REMOTE_CLIENT) return sec('Output', fps);
  // the bridge's address only when it can't be found by itself: the page opened from disk, or no connection
  const app = /Electron/.test(navigator.userAgent), auto = bridgeUrl(), lost = !app && (location.protocol === 'file:' || !bridge.connected);
  return sec('Output',
    fps,
    lost ? h('p', { class: 'note warn' }, 'JGPix can’t reach noupix.py. Start it, or give its address:') : null,
    lost ? row('Address', textInput(s, 'bridgeUrl', { placeholder: auto || 'ws://127.0.0.1:8080/ws', aria: 'Output connection address', onCommit: () => { commit(); connectBridge(); } })) : null,
    lost ? h('div', { class: 'actions' }, h('button', { class: 'btn', type: 'button', onclick: connectBridge }, 'Reconnect')) : null);
}
// The frame rate, the same value in Settings and in the Output settings window
const frameRateRow = s => tipRow(sliderRow('Frame rate', s, 'fps', { min: 1, max: 100, step: 1, int: true, fmt: v => v + ' fps', onCommit: () => { startClock(); commit(); } }),
  '40 by default. Above 44, some DMX nodes skip frames; pixel controllers take them.');
// The Output settings window (its button at the right of the Patch tab): sending on or off, each protocol's options and the
// frame rate. again: drawn anew in place, when it is open.
let outSetEl = null;
function openOutputSettings(again) {
  if (again && !(outSetEl && outSetEl.isConnected)) return;
  const s = project.settings;
  const sw = h('input', { type: 'checkbox', id: 'outputOn', checked: ui.outputOn });
  sw.addEventListener('change', () => { setOutput(sw.checked); sw.checked = ui.outputOn; });
  const rows = [tipRow(h('label', { class: 'checkrow', for: 'outputOn' }, sw, 'Art-Net/sACN enabled'), 'On every time JGPix opens. Switch it off while another console drives the lights.'),
    frameRateRow(s), ...protocolRows(s)];
  if (outSetEl && outSetEl.isConnected) { outSetEl.replaceChildren(...rows); return; }
  const close = () => { bg.remove(); outSetEl = null; if (ui.rightTab === 'settings') renderRight(); };
  outSetEl = h('div', { class: 'mb outset' }, rows);
  const bg = h('div', { class: 'modal-bg', onclick: e => { if (e.target === bg) close(); } },
    h('div', { class: 'modal', role: 'dialog', 'aria-label': 'Output settings' },
      h('header', null, 'Output settings'), outSetEl,
      h('footer', null, h('button', { class: 'btn', type: 'button', onclick: close }, 'Done'))));
  uiDocNow().body.append(bg);
}

/* ---------- selection ---------- */
// The right panel (Inspector, Content, Settings) can be hidden to give the stage more room
function showRight(on) {
  ui.rightHidden = !on;
  $('.workspace').classList.toggle('noright', ui.rightHidden);
  $('#btnRight').classList.toggle('on', !ui.rightHidden);
  $('#btnRight').setAttribute('aria-pressed', String(!ui.rightHidden));
  savePrefs();
  updateMidiUI();
  if (project && !ui.rightHidden && sideOpen('right')) renderSides();   // a panel moved there, drawn as it shows
}
// The left column (fixtures and sources) too, from its « or the stage bar's button (Shift H)
function showLeft(on) {
  ui.leftHidden = !on;
  $('.workspace').classList.toggle('noleft', ui.leftHidden);
  $('#btnLeft').classList.toggle('on', !ui.leftHidden);
  $('#btnLeft').setAttribute('aria-pressed', String(!ui.leftHidden));
  savePrefs();
  if (project && !ui.leftHidden && sideOpen('left')) renderSides();
}
// Rename: open the Inspector (showing the panel if it is hidden) with the name selected
function focusName(id) { if (ui.rightHidden) showRight(true); ui.rightTab = 'inspector'; renderRight(); const i = $('#' + id); if (i) { i.focus(); i.select(); } }
function onSelection() {
  unfoldForSelection();
  renderFxList();
  // (the Content tab on Fixture Colors stays: selecting fixtures there is to colour them)
  const L = selLayer(), coloring = ui.rightTab === 'content' && L && (srcById(L.src) || {}).kind === 'fxcolor';
  if (ui.sel.size && ui.rightTab !== 'inspector' && !coloring) ui.rightTab = 'inspector';
  renderRight();
  if (ui.dockTab === 'patch') { renderDock(); revealInPatch(); }
}
// A fixture selected on its own inside a folded group: unfold the group, so that its row shows
function unfoldForSelection() {
  if (!ui.sel.size || project.groups.every(g => g.open)) return;
  const c = new Map();
  for (const f of project.fixtures) if (f.group != null) { const a = c.get(f.group) || [0, 0]; a[1]++; if (ui.sel.has(f.id)) a[0]++; c.set(f.group, a); }
  for (const g of project.groups) { const a = c.get(g.id); if (!g.open && a && a[0] && a[0] < a[1]) g.open = true; }
}

/* ---------- arrange rows ---------- */
function rotateRow(sel) {
  const off = !sel.some(f => !f.locked), tmp = { deg: 45 };
  const b = ([ic, txt], deg, title) => h('button', { class: 'btn rotb', type: 'button', title, disabled: off, onclick: () => rotateSel(deg) }, icon(ic), txt);
  const inp = numInput(tmp, 'deg', { min: -360, max: 360, step: 1, aria: 'Angle to rotate by, in degrees (clockwise)' });
  inp.style.width = '64px';
  inp.addEventListener('keydown', e => { if (e.key === 'Enter') rotateSel(numOr(tmp.deg, 0)); });
  return [
    row('Rotate', h('div', { class: 'rotbtns' }, b(['rotL', '90°'], -90, 'Turn 90° counter-clockwise (Shift R)'), b(['rotL', '15°'], -15, 'Turn 15° counter-clockwise'), b(['rotR', '15°'], 15, 'Turn 15° clockwise'), b(['rotR', '90°'], 90, 'Turn 90° clockwise (R)'))),
    row('By', h('div', { class: 'rotbtns' }, inp, h('span', { class: 'muted', style: { alignSelf: 'center' } }, '°'), h('button', { class: 'btn', type: 'button', disabled: off, onclick: () => rotateSel(numOr(tmp.deg, 0)) }, 'Rotate'))),
    ...sizeRows(sel)];
}
// Several fixtures: their size together, along their frame. With Keep proportions, one value sets both.
function sizeRows(sel) {
  const list = sel.filter(f => !f.locked);
  if (!list.length || (list.length === 1 && list[0].type !== 'path')) return [];   // a circle has its radii, a line and a matrix their own sizes
  const F = selFrame(list), tmp = { w: r3(F.w), h: r3(F.h) };
  const apply = which => {
    let { w, h: hh } = tmp;
    if (ui.keepRatio !== false) { const k = which === 'w' ? (F.w > 1e-6 ? w / F.w : 1) : (F.h > 1e-6 ? hh / F.h : 1); w = F.w * k; hh = F.h * k; }
    resizeSel(w, hh);
  };
  const sw = numInput(tmp, 'w', { prefix: 'W', min: 0.1, step: 1, aria: 'Width of the selection', onCommit: () => apply('w') });
  const sh = numInput(tmp, 'h', { prefix: 'H', min: 0.1, step: 1, aria: 'Height of the selection', onCommit: () => apply('h') });
  if (ui.keepRatio == null) ui.keepRatio = true;
  return [row('Size', sw, sh), checkRow('Keep proportions', ui, 'keepRatio')];
}
function arrangeSection(sel) {
  const units = arrangeUnits(sel), free = units.filter(u => !u.locked).length, many = units.length > 1;
  const b = (ic, title, fn, off) => h('button', { class: 'btn icon', type: 'button', title, 'aria-label': title, disabled: !free || !!off, onclick: fn }, icon(ic));
  const align = [
    h('div', { class: 'grp' }, b('alignL', 'Align left', () => alignSel('l')), b('alignCX', 'Align centres horizontally', () => alignSel('cx')), b('alignR', 'Align right', () => alignSel('r'))),
    h('div', { class: 'grp' }, b('alignT', 'Align top', () => alignSel('t')), b('alignCY', 'Align centres vertically', () => alignSel('cy')), b('alignB', 'Align bottom', () => alignSel('b')))];
  const centre = h('div', { class: 'grp' }, b('centre', many ? 'Centre them together on the canvas' : 'Centre on the canvas', centreSel));
  const note = !free ? (many ? 'All locked.' : 'Locked.') : '';   // only what stops the buttons; they say what they do on pointing
  return sec('Arrange',
    ...(sel.length === 1 && sel[0].type === 'dot' ? [] : rotateRow(sel)),   // one dot has nothing to turn
    many ? [h('div', { class: 'arrange' }, align),   // aligning on the first row, spacing and centring on the second
      h('div', { class: 'arrange' }, h('div', { class: 'grp' },
        b('distH', 'Distribute horizontally: the same spacing between centres', () => distributeSel('x'), free < 3),
        b('distV', 'Distribute vertically: the same spacing between centres', () => distributeSel('y'), free < 3)), centre)]
      : h('div', { class: 'arrange' }, align, centre),
    note ? h('p', { class: 'note' }, note) : null);
}
