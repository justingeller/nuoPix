// nouPix · js/app.js
// The app: top bar and status bar, wiring buttons and keys (initUI, onKey), the frame loop, boot, and window.olm,
// the handle the browser console and the tests use. Loaded last; boot() runs at its end.

/* ---------- top bar + status ---------- */
function updateHighlightUI() {
  const on = ui.outputMode !== 'content', m = HL_MODES.find(x => x[0] === ui.hlMode) || HL_MODES[0];
  $('#hl').classList.toggle('on', on);
  $('#btnHl').replaceChildren(icon('bulb'), h('span', null, on ? m[1] : 'Highlight'));
  $('#btnHl').title = on ? `Highlight on: ${m[1]} (${m[2]}). Click or press I to go back to the content.` : `Highlight with ${m[1]}: ${m[2]} (I)`;
  $('#btnHl').setAttribute('aria-pressed', String(on));
}
// The version comes from the bridge (VERSION in noupix.py), so the page always shows the one it runs with
function showVersion(v, build) {
  $('#appVer').textContent = v ? 'v' + v : '';
  // the interface files the bridge serves changed since this page loaded (JGPix updated while it stayed open, the
  // bridge restarted under it): the new styles over this page's old code can look broken (a window such as Interact
  // takes the new styles), so a reload is offered, once
  if (build && !REMOTE_CLIENT) {
    if (!showVersion.build) showVersion.build = build;
    else if (build !== showVersion.build && !showVersion.told) {
      showVersion.told = true;
      if (PLAYER) { reloadPage(); return; }   // nobody is there to answer
      confirmBox('JGPix was updated', 'The bridge now serves a newer interface than this window runs, so some parts may look wrong. Reload to use the new version: the project is kept.', 'Reload', reloadPage);
    }
  }
  $('.brand').title = v ? 'JGPix ' + v : 'JGPix';
  // once the bridge is there, a look for a newer nouPix a little later, every time JGPix starts; then once a
  // day while it keeps running (a show computer may never be restarted)
  if (v && !REMOTE_CLIENT && !PLAYER && !showVersion.looked) {
    showVersion.looked = true;
    setTimeout(() => checkUpdates(false, true), 4000);
    setInterval(() => checkUpdates(false), 3600e3);
  }
}
// A reload asked for (the interface updated under this page): the project kept first, and no question on leaving
function reloadPage() {
  if (!REMOTE_CLIENT && !PLAYER) store.set('noupix.project', serialize(false));
  reloadPage.now = true;
  location.reload();
}
// New versions of nouPix, which JGPix is based on: its latest release on GitHub, compared with the nouPix version merged
// into this copy (UPSTREAM_VERSION), not with JGPix's own (VERSION in noupix.py). It only tells: nothing is downloaded
// or installed, as that would put the original app in JGPix's place. By itself only on the main computer, with
// Settings → Updates on, when JGPix starts (atStart) and at most once a day while it runs, and never in a browser driven
// by tests (they check it themselves); with no internet it says nothing. Asked for (Check now), it always answers.
const UPSTREAM_VERSION = '1.6.7';   // raise it after every merge of a nouPix release (CLAUDE.md, Versions)
const UPDATE_URL = 'https://api.github.com/repos/nouled-studio/nouPix/releases/latest';
const RELEASE_PAGE = 'https://github.com/nouled-studio/nouPix/releases/';
const versionParts = v => (String(v || '').match(/\d+/g) || []).slice(0, 3).map(Number);
function newerVersion(a, b) {   // whether version a comes after version b
  const x = versionParts(a), y = versionParts(b);
  for (let i = 0; i < 3; i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0);
  return false;
}
async function checkUpdates(asked, atStart) {
  if (PLAYER) return;   // an installation never looks
  if (!asked && (!ui.updates || navigator.webdriver || (!atStart && Date.now() - ui.updateAt < 20 * 3600e3))) return;
  let rel;
  try {
    const r = await fetch(UPDATE_URL, { headers: { Accept: 'application/vnd.github+json' }, cache: 'no-store' });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    rel = await r.json();
  } catch (e) { if (asked) toast("Couldn't reach GitHub to look for a new nouPix version. Check the internet connection.", 'warn'); return; }
  ui.updateAt = Date.now(); savePrefs();
  const latest = String(rel.tag_name || '').replace(/^v/, '');
  if (!latest || !newerVersion(latest, UPSTREAM_VERSION)) { if (asked) toast(`No newer nouPix: JGPix is based on ${UPSTREAM_VERSION}, the latest version.`); return; }
  if (!asked && ui.updateSkip === latest) return;
  updateDialog(latest, rel);
}
function updateDialog(latest, rel) {
  const close = () => bg.remove();
  // that release's own page; the latest one's if GitHub's answer names a page that isn't nouPix's
  const page = String(rel.html_url || '').startsWith(RELEASE_PAGE) ? rel.html_url : RELEASE_PAGE + 'latest';
  // the release's notes as plain text: GitHub writes them in Markdown (**bold**, ## heads, `code`)
  const notes = String(rel.body || '').replace(/\r/g, '').replace(/\*\*|`/g, '').replace(/^#+\s*/gm, '').trim().slice(0, 4000);
  const bg = h('div', { class: 'modal-bg', onclick: e => { if (e.target === bg) close(); } },
    h('div', { class: 'modal updmodal', role: 'dialog', 'aria-label': 'New nouPix version' },
      h('header', null, `nouPix ${latest} is out`),
      h('div', { class: 'mb' },
        h('p', null, `JGPix is based on nouPix ${UPSTREAM_VERSION}. To get what's new, merge nouPix ${latest} into JGPix and build it again. Installing nouPix itself doesn't update JGPix.`),
        notes ? h('div', { class: 'updnotes' }, notes) : null,
        h('p', { class: 'note updsup' }, 'JGPix is based on nouPix, which is free. ', h('a', { href: SPONSOR_URL, target: '_blank', rel: 'noopener' }, 'Sponsors help keep new versions coming.'))),

      h('footer', null,
        h('button', { class: 'btn', type: 'button', title: "Don't tell me about this version again", onclick: () => { ui.updateSkip = latest; savePrefs(); close(); } }, 'Skip this version'),
        h('button', { class: 'btn', type: 'button', onclick: close }, 'Later'),
        h('button', { class: 'btn primary', type: 'button', title: 'The release on GitHub', onclick: () => { window.open(page, '_blank'); close(); } }, 'Release page'))));
  uiDocNow().body.append(bg);
}
// ---------- Supporting nouPix: free, nothing locked. Once in a while, on this computer only (nothing sent anywhere), a
// small window asks; Settings and the update window say it too, quietly. ui.supportFirst: the first start;
// supportDays: on how many days it was started (supportLast the last); supportNext: not before then; supportNever.
const SPONSOR_URL = 'https://github.com/sponsors/nouled-studio';
const DAY_MS = 864e5;
const SUPPORT_WAIT = { later: 30, sponsor: 180 };   // days before asking again
let supportOut = 0, supportHeld = false;            // this session: seconds of output on; a button held down
function supportStart() {
  if (REMOTE_CLIENT) return;
  const d = new Date(), today = `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`;
  if (!ui.supportFirst) ui.supportFirst = Date.now();
  if (ui.supportLast !== today) { ui.supportLast = today; ui.supportDays = (ui.supportDays || 0) + 1; }
  savePrefs();
  addEventListener('pointerdown', () => { supportHeld = true; }, true);
  addEventListener('pointerup', () => { supportHeld = false; }, true);
  addEventListener('pointercancel', () => { supportHeld = false; }, true);
  // by itself only in a person's browser: a test asks (supportTick) when it wants to
  setInterval(() => { if (ui.outputOn) supportOut += 15; if (!navigator.webdriver) supportTick(); }, 15000);
}
// Whether to ask now: '' yes, else why not
function supportWhyNot(now = Date.now()) {
  if (REMOTE_CLIENT) return 'device';
  if (ui.supportNever) return 'never';
  if ((ui.supportDays || 0) < 5 || !ui.supportFirst || now - ui.supportFirst < 14 * DAY_MS) return 'new';
  if (ui.supportNext && now < ui.supportNext) return 'waiting';
  if (!ui.outputOn || supportOut < 120) return 'output';
  // never in the middle of something: a show running, a drag, typing, another window or menu open, full screen
  if (project.zones.some(z => z._play && z._play.on && !z._play.ended)) return 'playlist';
  if (tl.playing) return 'timeline';
  if (project.cueLists.some(L => { const p = cueProgress(L); return p.auto || (p.cur && p.k < 1); })) return 'cues';
  const docs = [document, midiDoc(), scenesDoc(), monWinOpen() && monWin.document, ...panelWinDocs()].filter(Boolean);
  if (supportHeld || docs.some(d => typingIn(d.activeElement))) return 'busy';
  if (docs.some(d => d.querySelector('.modal-bg, .menu'))) return 'dialog';
  if (document.fullscreenElement || (outerWidth >= screen.width && outerHeight >= screen.height)) return 'fullscreen';
  return '';
}
function supportTick() { if (!supportWhyNot()) supportAsk(); }
const openSponsor = () => window.open(SPONSOR_URL, '_blank', 'noopener');
// The window: Support nouPix (the page, then 180 days), Later (30 days; Esc and a click outside too), Don't ask again
function supportAsk() {
  const wait = days => { ui.supportNext = Date.now() + days * DAY_MS; savePrefs(); };
  const close = how => {
    bg.remove(); document.removeEventListener('keydown', key, true);
    if (how === 'never') { ui.supportNever = true; savePrefs(); } else wait(SUPPORT_WAIT[how]);
    if (ui.rightTab === 'settings') renderRight();
  };
  const key = e => { if (e.key === 'Escape') { e.preventDefault(); close('later'); } };
  const bg = h('div', { class: 'modal-bg', onclick: e => { if (e.target === bg) close('later'); } },
    h('div', { class: 'modal note support', role: 'dialog', 'aria-label': 'Enjoying JGPix?' },
      h('header', null, 'Enjoying JGPix?'),
      h('div', { class: 'mb' }, h('p', null, 'JGPix is based on nouPix, which is free and open source. If it helps your work, you can support its makers on GitHub Sponsors. Every bit keeps it going.')),
      h('footer', null,
        h('button', { class: 'btn', type: 'button', onclick: () => close('never') }, 'Don’t ask again'),
        h('button', { class: 'btn', type: 'button', onclick: () => close('later') }, 'Later'),
        h('button', { class: 'btn primary', type: 'button', onclick: () => { openSponsor(); close('sponsor'); } }, 'Support nouPix'))));
  document.body.append(bg);
  document.addEventListener('keydown', key, true);
  bg.querySelector('.btn.primary').focus();
}
// The look: black (the default) or white, one click away in the top bar and in Settings. It is this computer's
// (ui.theme, with the preferences); the MIDI and Scenes windows follow, and the stage reads its colours again.
function applyTheme() {
  const t = ui.theme === 'light' ? 'light' : 'dark';
  for (const d of [document, midiDoc(), scenesDoc(), monWinOpen() && monWin.document, ...panelWinDocs()]) if (d) d.documentElement.dataset.theme = t;
  const b = $('#btnTheme');
  b.innerHTML = ICONS[t === 'light' ? 'moon' : 'sun'];
  b.title = t === 'light' ? 'Black interface' : 'White interface';
  b.setAttribute('aria-label', b.title);
  b.setAttribute('aria-pressed', String(t === 'light'));
  stageLook(true);
  redrawStage();
}
function setTheme(t) {
  ui.theme = t === 'light' ? 'light' : 'dark';
  savePrefs();
  applyTheme();
  if (ui.rightTab === 'settings') renderRight();
}
function updateUndoButtons() { $('#btnUndo').disabled = hist.idx <= 0; $('#btnRedo').disabled = hist.idx >= hist.stack.length - 1; }
// The status pill, at the right end of the status bar: Art-Net going out, switched off, or something wrong.
function updateBridgeUI() {
  const pill = $('#bridgePill'), txt = $('#bridgeText');
  pill.className = 'pill';
  const st = bridge.stats, hl = bridge.hello;
  const from = hl ? `Sending from ${hl.bindIp === '0.0.0.0' ? 'all network cards' : hl.bindIp}, port ${hl.bindPort}${hl.discovery ? '' : ' · node discovery off: ' + (hl.discoveryNote || '')}` : '';
  let show = true;
  if (bridge.state === 'none') { pill.classList.add('warn'); txt.textContent = 'Preview only'; pill.title = `This page can't send ${outName()} on its own. Start JGPix (the app, or noupix.py) and use the window it opens.`; }
  else if (!bridge.connected) {
    show = Date.now() - (bridge.since || 0) > 1500;
    pill.classList.add('warn'); txt.textContent = 'Output not connected'; pill.title = `Reconnecting to the part of JGPix that sends ${outName()}…`;
  }
  else if (st && st.errors && st.lastError) { pill.classList.add('err'); txt.textContent = ui.outputOn ? `Send error · ${fmtN(st.pps)} pkt/s` : 'Send error'; pill.title = 'Last send error: ' + st.lastError + (from ? '\n' + from : ''); }
  else if (ui.outputOn) { pill.classList.add('ok'); txt.textContent = `Sending · ${fmtN(st ? st.pps : 0)} pkt/s`; pill.title = `${outName()} packets sent per second${usesSacn() && project.settings.sacnMulticast ? ', sACN to multicast groups' : ''}. ` + from; }
  else { txt.textContent = 'Output off'; pill.title = 'Switched off: turn it on in Output settings, at the right of the Patch tab.'; }
  pill.hidden = !show;
  // Settings shows the bridge's address only while it can't be reached: drawn again when that changes
  if (bridge.connected !== updateBridgeUI.was) {
    updateBridgeUI.was = bridge.connected;
    if (ui.rightTab === 'settings' && !document.activeElement.closest?.('#rightBody')) renderRight();
  }
  const tick = $('#outputOn');   // Settings → Output, when it is open
  if (tick) tick.checked = ui.outputOn;
}
function setOutput(on) {
  if (REMOTE_CLIENT) return;   // only the main computer sends Art-Net
  if (on && !bridge.connected) {
    toast(bridge.state === 'none' ? `This page can't send ${outName()} on its own: start JGPix (the app, or noupix.py) and use the window it opens.` : `The ${outName()} output isn't connected yet. Try again in a moment.`, 'warn');
    return;
  }
  if (on) bridgeSend({ t: 'output', on: true });
  if (!on && ui.outputOn) { sendFrame(true); setTimeout(() => { sendFrame(true); if (!ui.outputOn) bridgeSend({ t: 'output', on: false }); }, 60); }
  ui.outputOn = on;
  keepAwake(on);
  updateBridgeUI();
  remoteLiveChanged();
}
// While Art-Net is on, hold a Web Lock: Chrome does not freeze a background page that holds one.
let releaseLock = null;
function keepAwake(on) {
  if (on && !releaseLock && navigator.locks) navigator.locks.request('noupix-output-' + uid(), () => ui.outputOn ? new Promise(r => { releaseLock = r; }) : null).catch(() => {});
  else if (!on && releaseLock) { releaseLock(); releaseLock = null; }
}
function updateStatus() {
  const px = project.fixtures.reduce((a, f) => a + (f._n || 0), 0);
  const unp = project.fixtures.filter(f => !f._patch).length;
  // Only what matters while working: the frame rate, how much there is, and what isn't patched yet
  const parts = [];
  parts.push(ui.outputOn && bridge.connected ? `<b>${outStats.fps.toFixed(1)}</b> fps out` : `<b>${project.settings.fps}</b> fps`);
  parts.push(`<b>${fmtN(px)}</b> px · <b>${universes.length}</b> universes` + (unp ? ` · <span style="color:var(--warn)">${unp} unpatched</span>` : ''));
  let hov = '';
  const hp = ui.hoverPx;
  if (hp && hp.f && fxById(hp.f.id)) {
    const f = hp.f, ad = pixelAddrText(f, hp.i), a = ad ? ` · ${ad}` : '';
    const d = f._disp;
    hov = `<span class="hov">${esc(f.name)} · px ${hp.i + 1}/${f._n}${a} · rgb ${d[3 * hp.i]},${d[3 * hp.i + 1]},${d[3 * hp.i + 2]}</span>`;
  }
  const html = parts.join('<span class="muted">  │  </span>') + '<span class="fill"></span>' + hov;
  if (html !== updateStatus.last) { updateStatus.last = html; $('#status').innerHTML = html; }
  const zl = pct(ui.view.zoom);
  if ($('#zoomLbl').textContent !== zl) $('#zoomLbl').textContent = zl;
}
function renderAll() {
  $('#projName').value = project.name;
  renderFxList(); renderSrcList(); renderRight(); renderDock(); updateUndoButtons(); updateBridgeUI();
  $('#master').value = project.settings.master;
  $('#masterVal').textContent = pct(project.settings.master);
}

/* ---------- wiring the UI ---------- */
function initUI() {
  const prefs = store.get('noupix.ui', {});
  for (const k of UI_PREFS) if (k in prefs) ui[k] = prefs[k];
  remoteLoadCfg();
  document.body.classList.toggle('remote-client', REMOTE_CLIENT);
  // the Nodes tab is the Patch tab's Discovery window, and the DMX Monitor tab the Channel monitor window, since 1.4
  if (ui.dockTab === 'nodes' || ui.dockTab === 'monitor') ui.dockTab = 'patch';
  applyTheme();
  $('#btnTheme').addEventListener('click', () => setTheme(ui.theme === 'light' ? 'dark' : 'light'));
  initRecUI();
  $('#btnRemote').addEventListener('click', e => remoteMenu(e.currentTarget));
  $('#btnOutSet').addEventListener('click', () => openOutputSettings());
  $('#btnMon').addEventListener('click', () => openMonitor());
  $('#beatDot').addEventListener('click', showTempoSettings);
  initMidiUI();
  $('#projName').addEventListener('change', e => { project.name = e.target.value.trim() || 'Untitled'; commit(); });
  $('#btnFile').addEventListener('click', e => projectMenu(e.currentTarget));
  $('#btnUndo').addEventListener('click', undo);
  $('#btnRedo').addEventListener('click', redo);
  $('#btnAddFx').addEventListener('click', e => addFixtureMenu(e.currentTarget));
  initFxListDrop();
  $('#btnImportSvg').addEventListener('click', () => $('#fileSvg').click());
  $('#btnAddSrc').addEventListener('click', e => addSourceMenu(e.currentTarget));
  $('#srcFind').addEventListener('input', e => { ui.srcFilter = e.target.value; renderSrcList(); });
  $('#srcFind').addEventListener('keydown', e => { if (e.key === 'Escape') { e.target.value = ui.srcFilter = ''; renderSrcList(); } });
  $('#btnBlackout').addEventListener('click', toggleBlackout);
  $('#btnHl').addEventListener('click', toggleHighlight);
  $('#btnHlMode').addEventListener('click', e => highlightMenu(e.currentTarget.parentElement));
  updateHighlightUI();
  $('#master').addEventListener('input', e => { project.settings.master = parseFloat(e.target.value); $('#masterVal').textContent = pct(project.settings.master); if (REMOTE_CLIENT) remoteOp({ op: 'master', value: project.settings.master }); else remoteLiveChanged(); });
  $('#master').addEventListener('change', () => { saveSoon(); });
  const bindView = (id, key, isRange) => {
    const el = $(id);
    if (isRange) el.value = ui[key]; else el.checked = ui[key];
    el.addEventListener('input', () => { ui[key] = isRange ? parseFloat(el.value) : el.checked; savePrefs(); });
  };
  bindView('#vContent', 'showContent'); bindView('#vContentOp', 'contentOp', true);
  bindView('#vGuide', 'showGuide');   // its opacity is in Settings → Stage
  bindView('#vGrid', 'showGrid'); bindView('#vSnap', 'snap'); bindView('#vLabels', 'showLabels'); bindView('#vWiring', 'showWiring'); bindView('#vZones', 'showZones');
  $('#btnFit').addEventListener('click', fitView);
  initTips();
  $$('#rail button').forEach(b => b.addEventListener('click', () => setTool(b.dataset.tool)));
  $$('#rightTabs button[data-tab]').forEach(b => b.addEventListener('click', () => { ui.rightTab = b.dataset.tab; ui.sideOpen = Object.assign({}, ui.sideOpen, { right: null }); savePrefs(); renderRight(); renderSides(); }));
  $$('#dockTabs button[data-tab]').forEach(b => b.addEventListener('click', () => { ui.dockTab = b.dataset.tab; ui.dockCollapsed = false; savePrefs(); renderDock(); }));
  $('#btnGroup').addEventListener('click', () => { groupAction() === 'ungroup' ? ungroupSel() : groupSel(); });
  $('#btnLock').addEventListener('click', toggleLockSel);
  $('#btnRight').replaceChildren(icon('panel'));
  $('#btnRight').addEventListener('click', () => showRight(ui.rightHidden));
  $('#btnHideRight').addEventListener('click', () => showRight(false));
  $('#btnLeft').replaceChildren(icon('panelLeft'));
  $('#btnLeft').addEventListener('click', () => showLeft(ui.leftHidden));
  $('#btnHideLeft').addEventListener('click', () => showLeft(false));
  showLeft(!ui.leftHidden);
  showRight(!ui.rightHidden);
  $('#btnDock').addEventListener('click', () => { ui.dockCollapsed = !ui.dockCollapsed; savePrefs(); renderDock(); });
  initSides();
  const grip = $('#dockGrip');
  grip.addEventListener('pointerdown', e => {
    grip.setPointerCapture(e.pointerId);
    const y0 = e.clientY, h0 = ui.dockH;
    // the new height goes on once per drawn frame, however often the mouse reports, and the stage's canvas keeps
    // its size until the drag ends (holdStage): the page is laid out again at most once a frame, the canvas never
    let y = y0, raf = 0;
    const apply = () => { raf = 0; ui.dockH = clamp(h0 - (y - y0), 120, Math.round(innerHeight * 0.7)); ui.dockCollapsed = false; $('#dock').classList.remove('collapsed'); $('#dock').style.setProperty('--bottom-h', ui.dockH + 'px'); };
    const mv = ev => { y = ev.clientY; if (!raf) raf = requestAnimationFrame(apply); };
    const up = () => {
      for (const t of ['pointermove', 'pointerup', 'pointercancel']) grip.removeEventListener(t, t === 'pointermove' ? mv : up);
      if (raf) { cancelAnimationFrame(raf); apply(); }
      holdStage(false); savePrefs();
    };
    holdStage(true);
    grip.addEventListener('pointermove', mv); grip.addEventListener('pointerup', up); grip.addEventListener('pointercancel', up);
  });
  // the sources' height, dragged on their top edge like the bottom panel's; double-click for the usual height
  const left = $('.left'), sgrip = $('#srcGrip');
  const srcH = v => { ui.srcH = clamp(+v || 0.42, 0.15, 0.85); left.style.setProperty('--src-h', (ui.srcH * 100).toFixed(2) + '%'); };
  srcH(ui.srcH);
  sgrip.addEventListener('pointerdown', e => {
    sgrip.setPointerCapture(e.pointerId);
    const y0 = e.clientY, h0 = $('.left .sources').getBoundingClientRect().height, H = left.getBoundingClientRect().height || 1;
    const mv = ev => srcH((h0 - (ev.clientY - y0)) / H);
    const up = () => { sgrip.removeEventListener('pointermove', mv); sgrip.removeEventListener('pointerup', up); savePrefs(); };
    sgrip.addEventListener('pointermove', mv); sgrip.addEventListener('pointerup', up);
  });
  sgrip.addEventListener('dblclick', () => { srcH(0.42); savePrefs(); });
  const onFile = (id, fn) => $(id).addEventListener('change', e => { const f = e.target.files[0]; e.target.value = ''; if (f) fn(f); });
  onFile('#fileOpen', openProjectFile);
  onFile('#fileIsf', addIsfFile);
  onFile('#fileMedia', addMediaFile);
  onFile('#fileSvg', importSvgDialog);
  onFile('#fileMad', importMadDialog);
  onFile('#fileGuide', setGuideFile);
  // drop files anywhere
  document.addEventListener('dragover', e => { if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) e.preventDefault(); });
  document.addEventListener('drop', e => {
    const f = e.dataTransfer && e.dataTransfer.files[0];
    if (!f) return;
    e.preventDefault();
    const n = f.name.toLowerCase();
    if (n.endsWith('.svg')) importSvgDialog(f);
    else if (n.endsWith('.mad') || /\.madproject.*\.zip$/.test(n)) importMadDialog(f);
    else if (n.endsWith('.fs') || n.endsWith('.glsl')) addIsfFile(f);
    else if (n.endsWith('.noupix') || n.endsWith('.noupixpkg') || n.endsWith('.json')) openProjectFile(f);
    else if (mediaKindOf(f)) { mediaTarget = null; addMediaFile(f); }
    else toast(`${f.name}: JGPix opens projects (.noupix), shaders (.fs), SVG layouts, videos and images. ${MEDIA_FORMATS}`, 'warn');
  });
  if (!PLAYER) window.addEventListener('keydown', onKey);
  window.addEventListener('keyup', e => { if (e.code === 'Space') { spaceHeld = false; cv.style.cursor = ''; } });
  window.addEventListener('beforeunload', e => { if (ui.outputOn && !reloadPage.now && !PLAYER) { e.preventDefault(); e.returnValue = ''; } });
  window.addEventListener('pagehide', () => { if (ui.outputOn) sendFrame(true); });
}
function toggleBlackout() {
  if (REMOTE_CLIENT) remoteOp({ op: 'blackout', on: !ui.blackout });   // the main computer blacks out; it says so back
  ui.blackout = !ui.blackout;
  $('#btnBlackout').classList.toggle('on', ui.blackout);
  $('#btnBlackout').setAttribute('aria-pressed', ui.blackout);
  remoteLiveChanged();
}
function onKey(e) {
  const t = e.target;
  const typing = t && (t.tagName === 'INPUT' && !['checkbox', 'range', 'color'].includes(t.type) || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT');
  const mod = e.ctrlKey || e.metaKey;
  if (mod && e.key.toLowerCase() === 's') { e.preventDefault(); saveProjectFile(e.shiftKey); return; }
  if (typing) return;
  if ($('.modal-bg')) { if (e.key === 'Escape') $('.modal-bg').remove(); return; }
  const k = e.key.toLowerCase();
  if (mod && k === 'z') { e.preventDefault(); e.shiftKey ? redo() : undo(); return; }
  // an operator can't change the mapping: no keys that edit fixtures or switch to a drawing tool
  if (mappingLocked() && ((mod && 'dglv'.includes(k)) || (!mod && ('rlmcpnz'.includes(k) || ['Delete', 'Backspace', 'ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.key))))) { if (mod) e.preventDefault(); return; }
  if (mod && k === 'y') { e.preventDefault(); redo(); return; }
  // with the Content tab open and a layer selected it duplicates the layer; otherwise the selected fixtures
  if (mod && k === 'd') { e.preventDefault(); if (ui.rightTab === 'content' && !ui.rightHidden && selZone() && selLayer()) duplicateLayer(selZone(), selLayer()); else duplicateSel(); return; }
  if (mod && k === 'g') { e.preventDefault(); e.shiftKey ? ungroupSel() : groupSel(); return; }
  if (mod && k === 'l') { e.preventDefault(); toggleLockSel(); return; }
  if (mod && k === 'a') { e.preventDefault(); ui.sel = new Set(project.fixtures.filter(f => !f.locked).map(f => f.id)); onSelection(); return; }
  if (mod) return;
  const digit = /^Digit([1-9])$/.exec(e.code);
  if (digit) { const z = selZone(), sc = z && z.scenes[+digit[1] - 1]; if (sc) goScene(z, sc, e.shiftKey); return; }
  // Space taps the tempo when set to (Settings → Tempo), wherever the mouse is (the view still pans by its middle button)
  if (e.code === 'Space' && ui.tapSpace) { e.preventDefault(); if (!e.repeat) tempoTap(); return; }
  // Space is GO while a cue list shows and the mouse is off the stage (on it, Space held pans the view)
  if (e.code === 'Space' && !e.repeat && cuesShown() && shownCueList() && !stageEl.matches(':hover')) { e.preventDefault(); cueGo(shownCueList()); return; }
  // and plays or pauses the timeline shown
  if (e.code === 'Space' && !e.repeat && timelineShown() && shownTimeline() && !stageEl.matches(':hover')) { e.preventDefault(); const T = shownTimeline(); if (tl.playing && tl.id === T.id) tlPause(); else tlPlay(T); return; }
  if (e.code === 'Space') { spaceHeld = true; cv.style.cursor = 'grab'; e.preventDefault(); return; }
  // T taps the tempo
  if (k === 't' && !e.repeat && !e.altKey) { e.preventDefault(); tempoTap(); return; }
  if ((ui.tool === 'path' || ui.tool === 'pen') && pathDraft) {
    if (e.key === 'Enter') { finishPath(); return; }
    if (e.key === 'Backspace') { pathDraft.pts.splice(-2); pathDraft.ctl.splice(-4); e.preventDefault(); return; }
    if (e.key === 'Escape') { pathDraft = null; setTool('select'); return; }
  }
  if (k === 'r' && ui.sel.size) { rotateSel(e.shiftKey ? -90 : 90); return; }
  const tools = { v: 'select', l: 'line', m: 'matrix', c: 'circle', d: 'dot', p: 'path', n: 'pen', z: 'zone' };
  if (tools[k]) { setTool(tools[k]); return; }
  if (e.key === 'Escape') { if (ui.tool !== 'select') setTool('select'); else if (ui.sel.size) { ui.sel.clear(); onSelection(); } return; }
  if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); if (ui.tool === 'zone') deleteZone(selZone()); else deleteSel(); return; }
  if (k === 'f') { fitView(); return; }
  if (k === 'h') { if (e.shiftKey) showLeft(ui.leftHidden); else showRight(ui.rightHidden); return; }
  if (k === 'g') { ui.snap = !ui.snap; $('#vSnap').checked = ui.snap; savePrefs(); toast('Snap ' + (ui.snap ? 'on' : 'off')); return; }
  if (k === 'b') { toggleBlackout(); return; }
  if (k === 'i') { toggleIdentify(); return; }
  if (e.altKey && (e.key === 'ArrowUp' || e.key === 'ArrowDown') && ui.sel.size) { e.preventDefault(); if (!moveOnOutput([...ui.sel], e.key === 'ArrowUp' ? -1 : 1)) toast('Not moved: patch it first, or it is already first or last on its output.'); return; }
  if (ui.outputMode === 'pixel' && ui.pickPx && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) {
    const f = fxById(ui.pickPx.fid);
    if (f) { e.preventDefault(); pickPixel(f, clamp(ui.pickPx.i + (e.key === 'ArrowRight' ? 1 : -1) * (e.shiftKey ? 10 : 1), 0, f._n - 1)); return; }
  }
  const step = e.shiftKey ? 10 : 1;
  const arrows = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
  if (arrows[e.key] && ui.sel.size) { e.preventDefault(); nudge(...arrows[e.key]); }
}

/* ---------- boot ---------- */
// The stage is drawn when something on it may have changed (a new frame of content, a drag, a click, the mouse
// over another fixture), and only as often as leaves the output its time, so the Art-Net frame rate holds:
// - for moving content, on the view frames (viewEvery, render.js: the previews draw on the same ones): every output
//   frame up to 60 a second, every second one above that, so a strobe or a fast line shows as the LEDs get it; 60 a
//   second while you work on it, and at least 10 if it is waiting (but frames that don't fit their period get the
//   stage drawn once every 4 of them: the output comes first);
// - fewer when drawing it is slow: it may take about half the time the output leaves free;
// - in the gap after an output frame, not just before the next one is due.
let stageDirty = true, drawnFrame = -1, drawCost = 0, drawnAt = 0;
function frameLoop(now) {
  if (PLAYER) return;   // the player shows its status only (js/status.js)
  requestAnimationFrame(frameLoop);
  if (!project) return;
  try {
    if (geomDirty) rebuildGeometry();
    const since = now - drawnAt;
    const free = Math.max(0.1, 1 - tickCost / tickPeriod), longest = Math.max(100, 4 * Math.max(tickPeriod, tickCost));
    // moving content: on the view frames, as the previews are (or any new frame once it has waited its longest)
    const want = stageDirty || (frameIndex !== drawnFrame && (viewFrame() || since >= longest));
    const gap = Math.min(longest, Math.max(stageDirty ? 1000 / 60 : 0, drawCost / (free * 0.5), tickCost > tickPeriod ? 4 * tickCost : 0));
    const fits = performance.now() + drawCost < lastTick + tickPeriod || drawCost > tickPeriod - tickCost;
    if (want && since >= gap && (fits || since >= longest)) {
      stageDirty = false; drawnFrame = frameIndex; drawnAt = now;
      const t0 = performance.now();
      drawView();
      drawCost = drawCost * 0.8 + (performance.now() - t0) * 0.2;
    }
  } catch (e) { report('stage', e); }
  try {
    if (monCanvas) drawMonitor(now);
    if (tempoLive) tempoFrame(now);
    beatDotFrame(now);
    if (scenesHere()) drawSceneProgress();
    drawCueProgress();
    drawTimelineHead();
    if (project.xfade.on && !document.hidden) drawXfPreviews();
    if (now - (frameLoop.last || 0) > 200) { frameLoop.last = now; updateStatus(); }
  } catch (e) { report('panels', e); }
}
const redrawStage = () => { stageDirty = true; };
function boot() {
  carryOverStorage();
  initUI();
  const saved = REMOTE_CLIENT || PLAYER ? null : store.get('noupix.project', null);   // a device gets the project from the main computer
  let p = REMOTE_CLIENT || PLAYER ? blankProject('Connecting…') : null;   // the player is dark until its show is there
  if (saved && Array.isArray(saved.fixtures)) p = saved;
  if (p && p.guide && !p.guide.src) { // the guide image is saved on its own (see saveSoon)
    const g = store.get('noupix.guide', null);
    if (g && g.name === p.guide.name && typeof g.src === 'string') { p.guide.src = g.src; guideKept = g.src; }
  }
  try { loadProject(p || demoProject()); }
  catch (e) { // keep a copy of what could not be opened, and start from the demo instead of not starting at all
    report('opening the saved project', e);
    store.set('noupix.project.unopened', saved);
    loadProject(demoProject());
    toast('The project kept in this browser could not be opened, so the demo layout is loaded.', 'err');
  }
  setTool('select');
  connectBridge();
  remoteOverlay(); updateRemoteUI();
  if (ui.midiOn && !REMOTE_CLIENT && !PLAYER) startMidi();
  if (PLAYER) initPlayer();
  initTempo();
  new ResizeObserver(() => { resizeView(); redrawStage(); }).observe(stageEl);
  // The X-Fader and the zones' levels change only the content, which the stage follows each output frame anyway:
  // moving them doesn't ask for a redraw as well (it drew the stage up to 60 times a second, stealing the output's time)
  const levelOnly = e => !!(e.target && e.target.closest && e.target.closest('[data-xf], [data-zone-op]'));
  for (const t of ['pointerdown', 'pointerup', 'wheel', 'keydown', 'keyup', 'input', 'change', 'click', 'drop']) window.addEventListener(t, e => { if (!levelOnly(e)) redrawStage(); }, { capture: true, passive: true });
  // Moving the mouse redraws the stage only while dragging; over the stage, also when it reaches another
  // fixture or pixel (ui-stage.js). Moving over the panels draws nothing.
  window.addEventListener('pointermove', e => { if (e.buttons && !levelOnly(e)) redrawStage(); }, { capture: true, passive: true });
  requestAnimationFrame(frameLoop);
  // a handle for the browser console and for tests (olm: the app's first initials, kept so scripts keep working)
  window.olm = { get project() { return project; }, get tickCost() { return tickCost; }, get drawCost() { return drawCost; }, get frameIndex() { return frameIndex; }, get clockT() { return clockT; }, glCanvas, samplePick, loadProject, ui, universes: () => universes, computePatch, setOutput, bridge, tick, mixer, goScene, storeScene, loadSource, selectZone, addZone, setTool, mediaEl: id => mediaEls.get(id) };
  supportStart();   // the days nouPix was started on, and now and then the question (Supporting nouPix)
}
boot();
