// nouPix · js/status.js
// Player mode's status view: the preset playing, the next change, and whether frames go out. Used twice, with nothing
// from the other files: by status.html, what a phone on the network opens, and by js/player.js in the player's own
// window. It asks /status.json every 2 seconds and changes nothing.

const STATUS_DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const STATUS_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
// The player's times come without a time zone and are shown as they are: a phone elsewhere shows the installation's
function statusTime(iso, now) {
  const [d, t] = iso.split('T'), [y, m, day] = d.split('-').map(Number), [h, mi] = t.split(':').map(Number);
  const days = Math.round((Date.UTC(y, m - 1, day) - Date.parse(now.split('T')[0] + 'T00:00:00Z')) / 864e5);
  const clock = `${h % 12 || 12}:${String(mi).padStart(2, '0')} ${h < 12 ? 'AM' : 'PM'}`;
  const on = days === 0 ? 'today' : days === 1 ? 'tomorrow' : days === -1 ? 'yesterday'
    : days > 1 && days < 7 ? STATUS_DAYS[new Date(Date.UTC(y, m - 1, day)).getUTCDay()] : `${STATUS_MONTHS[m - 1]} ${day}` + (y !== +now.slice(0, 4) ? ` ${y}` : '');
  return `${on} at ${clock}`;
}
const statusPreset = p => p === 'OFF' ? 'Off' : p;

function statusView(root) {
  const el = (cls, text = '', tag = 'div') => { const e = document.createElement(tag); e.className = cls; e.textContent = text; return e; };
  const part = (label, cls) => { const b = el('pv-part ' + cls), v = el('pv-val'), s = el('pv-sub'); b.append(el('pv-label', label, 'h2'), v, s); root.append(b); return { b, v, s }; };
  const name = el('pv-name', 'nouPix Player', 'h1');
  root.classList.add('pv');
  root.setAttribute('aria-live', 'polite');
  root.append(name);
  const now = part('Playing', 'pv-now'), next = part('Next change', 'pv-next'), out = part('Output', 'pv-out');
  const list = el('pv-problems', '', 'ul');
  root.append(list);
  const set = (p, v, s) => { if (p.v.textContent !== v) p.v.textContent = v; if (p.s.textContent !== s) p.s.textContent = s; };
  const problems = list_ => { if (list.dataset.was === list_.join('\n')) return; list.dataset.was = list_.join('\n'); list.replaceChildren(...list_.map(t => el('', t, 'li'))); };
  let failed = 0;
  async function ask() {
    try {
      const stop = new AbortController(), timer = setTimeout(() => stop.abort(), 5000);
      const r = await fetch('/status.json', { cache: 'no-store', signal: stop.signal }).finally(() => clearTimeout(timer));
      if (!r.ok) throw new Error(r.status);
      const s = await r.json();
      failed = 0;
      name.textContent = s.show || 'nouPix Player';
      set(now, s.preset ? statusPreset(s.preset) : 'Starting…', [s.why, s.recorded && 'recording', s.since && `since ${statusTime(s.since, s.now)}`].filter(Boolean).join(' · '));
      set(next, s.next ? statusPreset(s.next.preset) : 'None', s.next ? statusTime(s.next.at, s.now) : 'Nothing changes in the next year');
      set(out, s.output.sending ? 'Sending' : 'Not sending', s.output.sending ? `${s.output.fps} frames a second` : '');
      root.dataset.level = s.level;
      problems(s.problems);
    } catch (e) {
      if (++failed >= 2) {   // one that got lost says nothing yet
        root.dataset.level = 'bad';
        set(out, 'Unknown', '');
        problems(['The player does not answer. It may be off or restarting, or this device may be on another network.']);
      }
    }
    setTimeout(ask, 2000);
  }
  ask();
}
if (document.getElementById('statusPage')) statusView(document.getElementById('statusPage'));
