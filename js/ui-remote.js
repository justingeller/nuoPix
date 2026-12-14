// nouPix · js/ui-remote.js
// Remote control in the interface: the top-bar button and its menu, the Remote control section of Settings, the
// screen a device shows while it waits for the main computer, and how the mapping is shown locked to operators.

const ROLE_NAMES = { programmer: 'Programmer', operator: 'Operator', remote: 'Remote (phone)' };

/* ---------- the top-bar button ---------- */
function updateRemoteUI() {
  const b = $('#btnRemote');
  if (!b) return;
  const badge = $('#remoteCount');
  if (REMOTE_CLIENT) {
    const ok = bridge.connected && remote.hostOn;
    b.classList.toggle('on', ok); b.classList.toggle('warn', !ok);
    b.title = (ROLE_NAMES[remote.role] || 'Remote') + (ok ? ': connected to the main computer' : ': not connected to the main computer');
    badge.textContent = remote.role ? ROLE_NAMES[remote.role] : '';
    badge.hidden = !remote.role;
    return;
  }
  const st = remote.status, on = !!(st && st.on), n = remote.clients.size;
  b.classList.toggle('on', on); b.classList.remove('warn');
  b.title = on ? `Remote control on: ${n} device${n === 1 ? '' : 's'} connected. Click for the address.` : 'Remote control: let phones, tablets and other computers use JGPix';
  badge.textContent = n; badge.hidden = !on || !n;
}
function remoteMenu(anchor) {
  if (REMOTE_CLIENT) {
    return menu(anchor, [
      { head: `${ROLE_NAMES[remote.role] || 'Remote'} · ${remote.hostOn ? 'connected' : 'waiting for the main computer'}` },
      ['Log in as someone else', remoteLogout],
    ]);
  }
  const st = remote.status, on = !!(st && st.on);
  const copy = u => () => navigator.clipboard.writeText(u).then(() => toast('Copied ' + u), () => toast(u));
  menu(anchor, [
    { head: on ? `Remote control on · ${remote.clients.size} connected` : 'Remote control off' },
    ...(on ? st.urls.map(u => [u, copy(u), { title: 'Open this address on a phone, tablet or computer on the same network. Click to copy it.' }]) : []),
    ...(on ? [...remote.clients.values()].map(c => ({ head: `${ROLE_NAMES[c.role] || c.role} · ${c.addr}` })) : []),
    '-',
    [on ? 'Switch remote control off' : 'Switch remote control on', () => { remote.cfg.on = !on; remoteConfigure(); if (ui.rightTab === 'settings') renderRight(); }, { disabled: !bridge.connected }],
    [(remote.cfg.http ? '✓ ' : '') + 'HTTP triggers…', httpDialog, { title: 'Play scenes and set levels from show control software with a plain GET' }],
    ['Remote control settings…', () => { showRight(true); ui.rightTab = 'settings'; renderRight(); const s = $('#remoteSec'); if (s) s.scrollIntoView({ block: 'start' }); }],
  ]);
}

/* ---------- Settings: the Remote control section (on the main computer) ---------- */
function remoteSection() {
  const cfg = remote.cfg, st = remote.status, on = !!(st && st.on);
  const apply = () => { remoteConfigure(); renderRight(); };
  const pw = h('input', { type: 'password', value: cfg.password, placeholder: 'For programmers', autocomplete: 'new-password', 'aria-label': 'Programmer password' });
  pw.addEventListener('change', () => { cfg.password = pw.value; if (cfg.on) remoteConfigure(); else remoteSaveCfg(); renderRight(); });
  const show = h('label', { class: 'checkrow' }, h('input', { type: 'checkbox', onchange: e => { pw.type = e.target.checked ? 'text' : 'password'; } }), 'Show');
  const port = { v: cfg.port };
  const parts = [
    tipRow(h('div', { class: 'row' }, h('span', { class: 'lbl' }, 'Remote'),
      h('button', { class: 'onsw' + (cfg.on ? ' on' : ''), type: 'button', role: 'switch', 'aria-checked': String(cfg.on), disabled: !bridge.connected,
        title: bridge.connected ? '' : 'Needs JGPix running on this computer (the app, or noupix.py)',
        onclick: () => { cfg.on = !cfg.on; apply(); } }, h('i'), cfg.on ? 'ON' : 'OFF')),
      'Phones, tablets and computers on the same network open the address below and log in as Programmer (everything, with the password), Operator (the content; the mapping is locked) or Remote (the phone page: scenes and zone levels).'),
    row('Port', numInput(port, 'v', { int: true, min: 1024, max: 65535, aria: 'Remote control port', onCommit: () => { cfg.port = port.v; if (cfg.on) remoteConfigure(); else remoteSaveCfg(); renderRight(); } })),
    tipRow(row('Password', h('div', { class: 'pwrow' }, pw, show)), 'For programmers. Without one, nobody can log in as a programmer.'),
    h('div', { class: 'checkline' }, tipRow(checkRow('HTTP triggers', cfg, 'http', () => { if (cfg.on) remoteConfigure(); else remoteSaveCfg(); renderRight(); }),
      'Show control software, a Stream Deck or a script on the network play scenes and set levels, the master and blackout with a plain GET.'),
      h('button', { class: 'btn sm', type: 'button', onclick: httpDialog }, 'Triggers…')),
    tipRow(checkRow('X-Fader on the Remote page', project.xfade, 'phone', () => commit()), 'The phones show the X-Fader above the zones, and can move it while it is on.'),
  ];
  if (on) {
    parts.push(h('div', { class: 'rurls', title: /Mac/.test(navigator.platform) ? 'If macOS asks whether JGPix may accept incoming connections, allow it.' : '' }, st.urls.map(u => h('div', { class: 'rurl' }, h('span', { class: 'mono' }, u),
      h('button', { class: 'btn sm', type: 'button', onclick: () => navigator.clipboard.writeText(u).then(() => toast('Copied ' + u), () => toast(u)) }, 'Copy')))));
    const list = [...remote.clients.values()];
    parts.push(h('p', { class: 'note' }, list.length ? 'Connected: ' + list.map(c => `${ROLE_NAMES[c.role] || c.role} (${c.addr})`).join(', ') : 'No device connected.'));
  } else if (st && st.error) parts.push(h('p', { class: 'note err' }, st.error));
  const s = sec('Remote control', parts);
  s.id = 'remoteSec';
  return s;
}

/* ---------- HTTP triggers: the window that lists them ---------- */
function httpDialog() {
  const D = uiDocNow(), cfg = remote.cfg;
  const close = () => bg.remove();
  const base = () => { const st = remote.status; return (st && st.on && st.urls[0] ? st.urls[0] : `http://<this computer>:${cfg.port}/`).replace(/\/$/, ''); };
  const copy = t => navigator.clipboard.writeText(t).then(() => toast('Copied ' + (t.includes('\n') ? 'the list' : t)), () => toast(t));
  const body = h('div', { class: 'mb' });
  const draw = () => {
    const st = remote.status, live = !!(st && st.on), list = httpTriggers();
    const set = on => { cfg.http = on; if (cfg.on) remoteConfigure(); else remoteSaveCfg(); draw(); if (ui.rightTab === 'settings') renderRight(); };
    body.replaceChildren(...[
      h('div', { class: 'row' }, h('span', { class: 'lbl' }, 'HTTP triggers'),
        h('button', { class: 'onsw' + (cfg.http ? ' on' : ''), type: 'button', role: 'switch', 'aria-checked': String(cfg.http), onclick: () => set(!cfg.http) }, h('i'), cfg.http ? 'ON' : 'OFF')),
      h('p', { class: 'note' }, 'A GET on an address plays a scene or sets a level (any number from 0 to 100). Zones and scenes go by name.'),
      !live ? h('p', { class: 'note err' }, 'Remote control is off: the triggers answer once it is on. ',
        h('button', { class: 'btn sm', type: 'button', disabled: !bridge.connected, onclick: () => { cfg.on = true; remoteConfigure(); setTimeout(draw, 400); } }, 'Switch it on')) : null,
      !cfg.http ? null : h('div', { class: 'rurls htrig' }, list.map(t => h('div', { class: 'rurl' },
        h('span', null, h('span', { class: 'mono' }, base() + t.path), h('small', null, t.does)),
        h('button', { class: 'btn sm', type: 'button', onclick: () => copy(base() + t.path) }, 'Copy'))))].filter(Boolean));
  };
  const bg = h('div', { class: 'modal-bg', onclick: e => { if (e.target === bg) close(); } },
    h('div', { class: 'modal wide', role: 'dialog', 'aria-label': 'HTTP triggers' },
      h('header', null, 'HTTP triggers'), body,
      h('footer', null, h('button', { class: 'btn', type: 'button', onclick: () => copy(httpTriggers().map(t => `${base()}${t.path}\t${t.does}`).join('\n')) }, 'Copy all'),
        h('button', { class: 'btn', type: 'button', onclick: close }, 'Done'))));
  draw();
  D.body.append(bg);
}

/* ---------- a device: waiting, disconnected ---------- */
function remoteOverlay() {
  if (!REMOTE_CLIENT) return;
  let ov = $('#remoteWait');
  const msg = remote.bye ? remote.bye : !bridge.connected ? 'Connecting to JGPix…' : !remote.hostOn ? 'Waiting for JGPix on the main computer. Keep its window open with Remote control on.' : !remote.loaded ? 'Loading the project…' : '';
  if (!msg) { if (ov) ov.remove(); return; }
  if (!ov) { ov = h('div', { id: 'remoteWait', class: 'rwait', role: 'status' }); document.body.append(ov); }
  ov.replaceChildren(h('div', { class: 'rwbox' }, h('div', { class: 'rwspin', hidden: !!remote.bye }), h('p', null, msg),
    remote.bye ? h('button', { class: 'btn primary', type: 'button', onclick: remoteLogout }, 'Log in again') : null));
}

/* ---------- the mapping, locked for operators ---------- */
// Everything in el is shown but cannot be changed; a note says why
function lockPanel(el, note = 'Operator: you can see the mapping but not change it.') {
  for (const c of el.querySelectorAll('input, select, textarea, button')) c.disabled = true;
  for (const c of el.querySelectorAll('[draggable]')) c.draggable = false;
  for (const c of [...el.children]) c.classList.add('ro');
  el.prepend(h('p', { class: 'note ronote' }, note));
}
