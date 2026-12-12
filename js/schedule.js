// nouPix · js/schedule.js
// Player mode's schedule editor, on the player's own screen: the preset of every night, the exceptions to it, and a
// month of what plays. It edits a copy of the rules in schedule.csv: the bridge (player.py) works out the nights and
// finds the mistakes, so the editor and the player can't disagree, and nothing changes on the lights until Save.
// No window.confirm or alert here: they would stop the page, and the output with it.

const SCHED_MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const SCHED_HOLIDAYS = { 'new-year': 'New Year’s Day', 'mlk-day': 'MLK Day', 'valentines-day': 'Valentine’s Day', 'presidents-day': 'Presidents’ Day', 'st-patricks-day': 'St. Patrick’s Day',
  'mothers-day': 'Mother’s Day', 'fathers-day': 'Father’s Day', 'indigenous-peoples-day': 'Indigenous Peoples’ Day', 'new-years-eve': 'New Year’s Eve' };
const schedHoliday = n => SCHED_HOLIDAYS[n] || n.split('-').map(w => w[0].toUpperCase() + w.slice(1)).join(' ');
// Dates are counted in UTC, so no time zone or daylight saving moves them
const schedDate = iso => new Date(iso + 'T00:00:00Z'), schedIso = d => d.toISOString().slice(0, 10);
const schedAdd = (iso, n) => { const d = schedDate(iso); d.setUTCDate(d.getUTCDate() + n); return schedIso(d); };
const schedMonth = (iso, n) => { const d = schedDate(iso.slice(0, 7) + '-01'); d.setUTCMonth(d.getUTCMonth() + n); return schedIso(d); };
const schedClock = t => { const m = /^(\d\d):(\d\d)$/.exec(t || ''); return m ? `${m[1] % 12 || 12}:${m[2]} ${m[1] < 12 ? 'AM' : 'PM'}` : t || ''; };
const schedDay = iso => { const d = schedDate(iso); return `${STATUS_DAYS[d.getUTCDay()].slice(0, 3)}, ${STATUS_MONTHS[d.getUTCMonth()]} ${d.getUTCDate()}, ${d.getUTCFullYear()}`; };

// A day as a rule gives it ('2027-02-01', '*-12-01', 'thanksgiving+1') in the parts the editor shows, and back
function schedParse(text, holidays) {
  if (!text) return { kind: 'none' };
  const y = /^\*-(\d\d)-(\d\d)$/.exec(text);
  if (y) return { kind: 'yearly', month: +y[1], day: +y[2] };
  if (/^\d{4}-\d\d-\d\d$/.test(text)) return { kind: 'date', date: text };
  const name = holidays.includes(text) ? text : text.replace(/[+-]\d+$/, '');   // (july-4 is a name)
  const shift = +text.slice(name.length) || 0;
  return { kind: 'holiday', name, shift, before: shift < 0 };
}
const schedPad = n => String(n).padStart(2, '0');
const schedText = d => d.kind === 'date' ? d.date : d.kind === 'yearly' ? `*-${schedPad(d.month)}-${schedPad(d.day)}`
  : d.kind === 'holiday' ? d.name + (d.shift ? (d.shift > 0 ? '+' : '') + d.shift : '') : '';

async function openSchedule(view, button) {
  button.disabled = true;
  const s = await playerAsk('/player/edit');
  button.disabled = false;
  if ($('#schedule')) return;
  const root = h('main', { class: 'pv pv-edit', id: 'schedule' });
  const close = () => { document.removeEventListener('keydown', onEsc, true); root.remove(); view.hidden = false; button.focus(); scrollTo(0, 0); };
  let leave = close;
  const onEsc = e => { if (e.key === 'Escape' && !e.isComposing) { e.preventDefault(); leave(); } };
  view.hidden = true;
  document.body.append(root);
  document.addEventListener('keydown', onEsc, true);
  if (!s.rows) {
    root.append(h('p', { class: 'bad' }, (s.errors || ['The schedule could not be opened.'])[0]), h('div', { class: 'pv-tools' }, h('button', { type: 'button', onclick: close }, 'Back')));
    return;
  }

  // ---- what is edited. The default is first; its place in the file never mattered
  const known = new Map();   // the show's presets by their lower case: zones may spell one differently, the first counts
  for (const p of s.presets) if (p.toLowerCase() !== 'off' && !known.has(p.toLowerCase())) known.set(p.toLowerCase(), p);
  const take = r => ({ ...r, preset: known.get(r.preset.toLowerCase()) || r.preset, on: schedClock(r.on), off: schedClock(r.off), from: schedParse(r.start, s.holidays), to: schedParse(r.end, s.holidays) });
  const base = take(s.rows.find(r => r.rule === 'default'));
  let rows = s.rows.filter(r => r.rule !== 'default').map(take);
  let month = schedMonth(s.today, 0), picked = null, marked = null, nights = null, seq = 0, timer = 0, dirty = false;
  const all = () => [base, ...rows];
  const sent = () => all().map(r => r === base ? { rule: 'default', preset: r.preset, on: r.on, off: r.off, note: r.note, above: r.above }
    : { rule: r.from.kind === 'holiday' ? 'holiday' : 'range', start: schedText(r.from), end: schedText(r.to), preset: r.preset, on: r.on, off: r.off, note: r.note, above: r.above });
  const missing = r => r !== base && !schedText(r.from) ? 'Choose the first date.' : r !== base && r.to.kind !== 'none' && !schedText(r.to) ? 'Choose the last date.' : !r.preset ? 'Choose a preset.' : '';
  const changed = () => { dirty = true; seq++; leaving(false); told(''); clearTimeout(timer); timer = setTimeout(preview, 200); };

  // ---- the parts of a row
  const pick = (label, value, options, on) => h('select', { 'aria-label': label, onchange: e => on(e.currentTarget.value) }, options.map(([v, t]) => h('option', { value: v, selected: String(v) === String(value) }, t)));
  const typed = (label, r, key, cls, hint) => h('input', { type: 'text', class: cls, 'aria-label': label, placeholder: hint || '', value: r[key] || '', maxlength: 200, oninput: e => { r[key] = e.currentTarget.value.trim(); if (r === base && key !== 'note') hints(); changed(); } });
  const field = (label, el) => h('label', { class: 'pv-field' }, h('span', { class: 'pv-label' }, label), el);
  function presetField(r) {
    const opts = [...known.values()].map(p => [p, p]);
    if (!r.preset) opts.unshift(['', 'Choose…']);
    else if (r.preset !== 'OFF' && !known.has(r.preset.toLowerCase())) opts.unshift([r.preset, s.show ? `${r.preset} (not in the show)` : r.preset]);
    opts.push(['OFF', 'Off (dark)']);
    return field('Preset', pick('Preset', r.preset, opts, v => { r.preset = v; draw(r); changed(); }));
  }
  const timeFields = r => ['on', 'off'].map(k => { const el = typed(k === 'on' ? 'On at' : 'Off at', r, k, 'pv-time'); el.disabled = r.preset === 'OFF' && r !== base; return field(k === 'on' ? 'On at' : 'Off at', el); });
  // An exception's empty times show the ones it takes from every night
  const hints = () => { for (const r of all()) for (const [i, k] of ['on', 'off'].entries()) { const el = r.el && r.el.querySelectorAll('.pv-time')[i]; if (el) el.placeholder = r === base ? 'All day' : base[k] || 'All day'; } };
  // A day of another kind keeps the date it had, as far as it can
  function toKind(d, kind, near) {
    const was = d.kind === 'none' ? near : d, at = was.kind === 'date' && was.date ? was.date : picked || s.today;
    if (kind === 'none') return { kind };
    if (kind === 'holiday') return { kind, name: was.kind === 'holiday' ? was.name : s.holidays[0], shift: 0 };
    if (kind === 'yearly') return was.kind === 'yearly' ? { ...was } : { kind, month: +at.slice(5, 7), day: +at.slice(8) };
    if (was.kind !== 'yearly') return { kind, date: at };
    const d1 = `${s.today.slice(0, 4)}-${schedPad(was.month)}-${schedPad(was.day)}`, next = d1 < s.today ? +s.today.slice(0, 4) + 1 : +s.today.slice(0, 4);
    return { kind, date: schedIso(new Date(Date.UTC(next, was.month - 1, was.day))) };
  }
  function dayField(r, key) {
    const d = r[key], first = key === 'from', again = () => { draw(r); changed(); };
    const kinds = first ? [['date', 'Date'], ['yearly', 'Every year'], ['holiday', 'Holiday']]
      : [['none', 'One night'], ...(r.from.kind === 'date' ? [['date', 'Date']] : []), ['yearly', r.from.kind === 'date' ? 'Day of the year' : 'Every year'], ['holiday', 'Holiday']];
    const name = first ? 'First night' : 'Last night', parts = [pick(name, d.kind, kinds, v => {
      r[key] = toKind(d, v, r.from);
      if (first && v !== 'date' && r.to.kind === 'date') r.to = toKind(r.to, 'yearly', r.from);   // every year can't end on one date
      again();
    })];
    if (d.kind === 'date') parts.push(h('input', { type: 'date', 'aria-label': `${name}: date`, value: d.date, min: '2000-01-01', max: '2200-12-31', onchange: e => { d.date = e.currentTarget.value; changed(); } }));
    if (d.kind === 'yearly') parts.push(
      pick(`${name}: month`, d.month, SCHED_MONTHS.map((m, i) => [i + 1, m]), v => { d.month = +v; d.day = Math.min(d.day, new Date(Date.UTC(2024, d.month, 0)).getUTCDate()); again(); }),
      pick(`${name}: day`, d.day, Array.from({ length: new Date(Date.UTC(2024, d.month, 0)).getUTCDate() }, (_, i) => [i + 1, i + 1]), v => { d.day = +v; changed(); }));
    if (d.kind === 'holiday') parts.push(
      pick(`${name}: holiday`, d.name, s.holidays.map(n => [n, schedHoliday(n)]), v => { d.name = v; changed(); }),
      h('span', { class: 'pv-shift' }, h('input', { type: 'number', min: 0, max: 60, step: 1, 'aria-label': `${name}: days`, value: Math.abs(d.shift), oninput: e => { const n = clamp(Math.round(+e.currentTarget.value) || 0, 0, 60); d.shift = d.before ? -n : n; changed(); } }),
        pick(`${name}: before or after`, d.before ? 'before' : 'after', [['before', 'days before'], ['after', 'days after']], v => { d.before = v === 'before'; d.shift = Math.abs(d.shift) * (d.before ? -1 : 1); changed(); })));
    return h('div', { class: 'pv-field', role: 'group', 'aria-label': name }, h('span', { class: 'pv-label' }, name), h('div', { class: 'pv-day' }, parts));
  }
  function draw(r) {
    const had = r.el && r.el.contains(document.activeElement) ? document.activeElement.getAttribute('aria-label') : null;
    const el = h('div', { class: 'pv-rule', onfocusin: () => mark(r), onpointerdown: () => mark(r) },
      r === base ? null : h('div', { class: 'pv-line' }, h('button', { type: 'button', class: 'pv-grip', 'aria-label': 'Move: drag, or the arrow keys', title: 'Drag to move, or use ↑ ↓', onpointerdown: e => drag(e, r), onkeydown: e => {
        const by = { ArrowUp: -1, ArrowDown: 1 }[e.key]; if (by) { e.preventDefault(); move(r, rows.indexOf(r) + by); r.el.querySelector('.pv-grip').focus(); } } }, '⠿'),
      dayField(r, 'from'), dayField(r, 'to'),
      h('button', { type: 'button', class: 'pv-del', 'aria-label': 'Delete this exception', title: 'Delete', onclick: () => { const i = rows.indexOf(r); rows.splice(i, 1); r.el.remove(); if (marked === r) marked = null; empty(); changed(); (rows[i] ? rows[i].el.querySelector('.pv-del') : addButton).focus(); } }, '×')),
      h('div', { class: 'pv-line' }, presetField(r), timeFields(r), field('Note', typed('Note', r, 'note', 'pv-note', 'Shown on the status page'))),
      h('div', { class: 'pv-said', role: 'status' }));
    if (r.el) r.el.replaceWith(el);
    r.el = el;
    el.classList.toggle('on', marked === r);
    if (had) { const f = [...el.querySelectorAll('[aria-label]')].find(x => x.getAttribute('aria-label') === had); if (f) f.focus(); }
    hints(); says();
    return el;
  }
  // ---- their order: the lowest row that covers a night decides it
  function move(r, to) {
    const from = rows.indexOf(r);
    to = clamp(to, 0, rows.length - 1);
    if (to === from) return;
    rows.splice(from, 1); rows.splice(to, 0, r);
    list.insertBefore(r.el, rows[to + 1] ? rows[to + 1].el : null);
    changed();
  }
  function drag(e, r) {
    if (e.button) return;
    e.preventDefault(); e.currentTarget.focus();
    r.el.classList.add('drag');
    const go = ev => {
      const i = rows.indexOf(r), up = rows[i - 1], down = rows[i + 1], mid = x => { const b = x.el.getBoundingClientRect(); return b.top + b.height / 2; };
      if (up && ev.clientY < mid(up)) move(r, i - 1); else if (down && ev.clientY > mid(down)) move(r, i + 1);
    };
    const end = () => { r.el.classList.remove('drag'); for (const [t, f] of [['pointermove', go], ['pointerup', end], ['pointercancel', end]]) window.removeEventListener(t, f); };
    for (const [t, f] of [['pointermove', go], ['pointerup', end], ['pointercancel', end]]) window.addEventListener(t, f);
  }
  function add() {
    const r = { rule: 'range', preset: '', on: '', off: '', note: '', above: [], from: { kind: 'date', date: picked || s.today }, to: { kind: 'none' } };
    rows.push(r); list.append(draw(r)); empty(); mark(r); changed();
    r.el.scrollIntoView({ block: 'nearest' }); r.el.querySelector('select[aria-label="Preset"]').focus();
  }

  // ---- what each row says, and the month
  let errors = new Map(), upcoming = null;
  function says() {
    for (const r of all()) {
      const el = r.el && r.el.querySelector('.pv-said');
      if (!el) continue;
      const bad = errors.get(r), i = all().indexOf(r), t = bad || (r === base || !upcoming ? '' : upcoming[i] ? `Next: ${schedDay(upcoming[i])}` : 'Decides no night in the next year: it is over, later, or under a row that covers the same nights.');
      el.textContent = t; el.classList.toggle('bad', !!bad); el.classList.toggle('warn', !bad && r !== base && !!upcoming && !upcoming[i]);
    }
  }
  function mark(r) {
    if (marked === r) return;
    marked = r;
    for (const x of all()) x.el.classList.toggle('on', x === r);
    for (const c of grid.children) c.classList.toggle('on', c._rule === r);
  }
  function wrong(found) {   // mistakes by row; what belongs to none goes by the buttons
    errors = new Map(); upcoming = null;
    for (const e of found) if (all()[e.row]) errors.set(all()[e.row], e.text);
    const rest = found.filter(e => !all()[e.row]).map(e => e.text || e);
    told(rest.join(' '), 'bad');
    grid.classList.add('old');
    says();
  }
  const lacking = () => all().map((r, row) => ({ row, text: missing(r) })).filter(e => e.text);
  async function preview() {
    const mine = ++seq, gaps = lacking();
    title.textContent = `${SCHED_MONTHS[+month.slice(5, 7) - 1]} ${month.slice(0, 4)}`;
    if (gaps.length) return wrong(gaps);
    const was = all(), from = schedAdd(month, -schedDate(month).getUTCDay());
    const r = await playerAsk('/player/preview', JSON.stringify({ rows: sent(), from }));
    if (mine !== seq || !root.isConnected) return;
    if (!r.ok) return wrong(r.errors || []);
    errors = new Map(); upcoming = r.next; nights = r.nights;
    grid.classList.remove('old');
    const had = grid.contains(document.activeElement);
    grid.replaceChildren(...nights.map(n => {
      const rule = was[n.row], times = !n.on ? '' : n.on === n.off ? 'All day' : `${schedClock(n.on)} – ${schedClock(n.off)}`;
      const c = h('button', { type: 'button', class: 'pv-night' + (n.date.slice(0, 7) === month.slice(0, 7) ? '' : ' out') + (n.date === s.today ? ' today' : '') + (rule !== base ? ' own' : '') + (n.preset === 'OFF' ? ' dark' : ''),
        'data-date': n.date, 'aria-label': `${schedDay(n.date)}: ${statusPreset(n.preset)}${times ? ', ' + times : ''}`, 'aria-pressed': String(n.date === picked), title: n.why,
        onclick: () => { picked = n.date; for (const x of grid.children) x.setAttribute('aria-pressed', String(x === c)); mark(rule); rule.el.scrollIntoView({ block: 'nearest' }); } },
      h('b', null, +n.date.slice(8)), h('span', null, statusPreset(n.preset)), times ? h('small', null, times) : null);
      c._rule = rule;
      c.classList.toggle('on', rule === marked);
      return c;
    }));
    if (had && picked) { const c = grid.querySelector(`[data-date="${picked}"]`); if (c) c.focus(); }
    says();
  }
  const turn = n => { month = n ? schedMonth(month, n) : schedMonth(s.today, 0); clearTimeout(timer); preview(); };

  // ---- saving and leaving
  async function save(over) {
    const gaps = lacking();
    if (gaps.length) { wrong(gaps); all()[gaps[0].row].el.scrollIntoView({ block: 'nearest' }); return; }
    saveButton.disabled = true;
    const r = await playerAsk('/player/save', JSON.stringify({ rows: sent(), tail: s.tail, revision: s.revision, over }));
    saveButton.disabled = false;
    if (r.ok) return close();
    if (!r.changed) { clearTimeout(timer); seq++; wrong(r.errors || []); const bad = all().find(x => errors.has(x)); if (bad) bad.el.scrollIntoView({ block: 'nearest' }); return; }
    told('schedule.csv was changed by hand while you were editing.', 'warn');
    said.append(' ', h('button', { type: 'button', onclick: () => save(true) }, 'Save mine over it'), ' ', h('button', { type: 'button', onclick: () => { close(); openSchedule(view, button); } }, 'Open the changed one'));
  }
  const said = h('div', { class: 'pv-told', role: 'status' });
  const told = (t, cls = '') => { said.className = 'pv-told ' + cls; said.replaceChildren(t); };
  const saveButton = h('button', { type: 'button', class: 'pv-main', onclick: () => save(false) }, 'Save');
  const cancel = h('button', { type: 'button', onclick: () => leave() }, 'Cancel');
  let asked = false;
  const leaving = on => { asked = on; cancel.textContent = on ? 'Discard my changes' : 'Cancel'; };
  leave = () => { if (!dirty || asked) return close(); leaving(true); told('Your changes are not saved.', 'warn'); cancel.focus(); };

  const list = h('div', { class: 'pv-rules' }), none = h('p', { class: 'pv-sub' }, 'None yet: every night is the same.');
  const empty = () => { none.hidden = rows.length > 0; };
  const addButton = h('button', { type: 'button', onclick: add }, '+ Exception');
  const title = h('h2', { 'aria-live': 'polite' }), grid = h('div', { class: 'pv-month' });
  root.append(
    h('header', { class: 'pv-top' }, h('h1', { class: 'pv-name', tabindex: -1 }, 'Edit schedule'), said, cancel, saveButton),
    s.broken ? h('p', { class: 'warn' }, 'schedule.csv is missing or has mistakes. Saving here replaces it.') : '',
    s.show ? '' : h('p', { class: 'warn' }, 'The show is not open, so its presets can’t be listed.'),
    h('div', { class: 'pv-cols' },
      h('div', { class: 'pv-left' },
        h('h2', null, 'Every night'), draw(base),
        h('h2', null, 'Exceptions'), h('p', { class: 'pv-sub' }, 'Where two cover the same night, the lower one plays. Empty times are the same as every night’s.'),
        none, list, h('div', { class: 'pv-tools' }, addButton)),
      h('div', { class: 'pv-right' },
        h('div', { class: 'pv-turn' }, title, h('button', { type: 'button', 'aria-label': 'The month before', onclick: () => turn(-1) }, '‹'), h('button', { type: 'button', onclick: () => turn(0) }, 'Today'), h('button', { type: 'button', 'aria-label': 'The month after', onclick: () => turn(1) }, '›')),
        h('div', { class: 'pv-week', 'aria-hidden': 'true' }, STATUS_DAYS.map(d => h('span', null, d.slice(0, 3)))), grid,
        h('p', { class: 'pv-sub' }, 'A night belongs to the date it starts on. Click one to see which row decides it, or to start an exception there.'))));
  list.append(...rows.map(draw));
  empty(); hints();
  root.querySelector('h1').focus();
  scrollTo(0, 0);
  preview();
}
