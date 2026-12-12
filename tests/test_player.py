# Player mode end to end (noupix.py --player FOLDER): the right preset after a start at any time, on the wire as
# Art-Net; one preset over every zone (scenes, a playlist, a zone with neither); the editor hidden and its project left
# alone; on and off, the clock set anew, a power cut; OFF still sending black; the log; schedule.csv edited, broken and
# gone; a preset that isn't in the show; import and export; the status page on the network, read only; a second window.
import os, sys, time, json, csv, signal, tempfile, shutil, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import CHROME_ARGS, FakeNode, start_bridge, fetch, app_error
from playwright.sync_api import sync_playwright
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8280
LAN = PORT + 1
fails = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("  " + str(detail)[:500] if detail != "" else ""), flush=True); ok or fails.append(name)
def wait(fn, t=10.0):
    end = time.time() + t
    while time.time() < end:
        v = fn()
        if v: return v
        time.sleep(0.1)
    return fn()

# Two zones side by side, a strip of 4 in each: universe 0, channels 1-12 left, 13-24 right
SHOW = """(() => { const p = blankProject('Harbour Hall'); p.settings.compW = 200; p.settings.compH = 50; p.settings.fade = 0; p.settings.gamma = 1;
  const solid = hex => { const L = newLayer('b-solid'); L.params['b-solid'] = { color: [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255).concat(1) }; return L; };
  const sc = (id, name, hex) => ({ id, name, fade: 0, layers: [solid(hex)] });
  const a = newZone({ name: 'Left', x: 0, y: 0, w: 100, h: 50, layers: [solid('#ffffff')] }), b = newZone({ name: 'Right', x: 100, y: 0, w: 100, h: 50, layers: [solid('#ffffff')] });
  a.scenes = [sc('a1', 'Warm White', '#ff8000'), sc('a2', 'Holiday', '#ff0000'), sc('a3', 'Left only', '#0000ff')]; a.scenes[1].onOpen = true;
  b.scenes = [sc('b1', 'warm white ', '#ff8000'), sc('b2', 'Green', '#00ff00')];
  b.playlists = [newPlaylist({ name: 'Holiday', steps: [newStep('b2', 60, 0)] })];
  p.zones = [a, b]; p.controllers = [newController({ name: 'C', ip: '127.0.0.1', startUniverse: 0 })];
  p.fixtures = [newFixture('line', { x1: 10, y1: 25, x2: 90, y2: 25, pixels: 4 }), newFixture('line', { x1: 110, y1: 25, x2: 190, y2: 25, pixels: 4 })];
  return p; })()"""
HEAD = "rule,start,end,preset,on,off,note\n"
RULES = HEAD + "default,,,Warm White,16:30,23:00,Every day\nrange,*-12-01,*-12-26,Holiday,16:00,00:30,December\nrange,2027-01-10,,Left only,,,\nrange,2027-01-11,,Nowhere,,,\n"

tmp = tempfile.mkdtemp()
folder, clock = os.path.join(tmp, "hall"), os.path.join(tmp, "clock")
os.mkdir(folder); os.environ["NOUPIX_CLOCK_FILE"] = clock
inside = lambda *n: os.path.join(folder, *n)
def put(text, fn="schedule.csv"):
    with open(inside(fn), "w", encoding="utf-8") as f: f.write(text)
def set_clock(t):
    with open(clock + ".new", "w") as f: f.write(str(dt.datetime.fromisoformat(t).timestamp() - time.time()))
    os.replace(clock + ".new", clock)
status = lambda port=PORT: json.loads(fetch(f"http://127.0.0.1:{port}/status.json").body)
def logged():   # a file per year; the one written last comes last, whatever year the clock was set to
    fns = [inside("logs", f"presets-{y}.csv") for y in (2026, 2027)]
    return [r for fn in sorted(filter(os.path.exists, fns), key=os.path.getmtime) for r in csv.DictReader(open(fn, encoding="utf-8"))]
errs = []
def page(ctx, port, player=True):
    pg = ctx.new_page(); pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text + " " + m.location.get("url", "")) if app_error(m) else None)
    pg.goto(f"http://127.0.0.1:{port}/"); pg.wait_for_function("window.olm && olm.bridge.connected && olm.bridge.hello")
    return pg
node = FakeNode()
def lights():
    d = node.last(0)
    return (d[0:3].hex(), d[12:15].hex()) if d and len(d) >= 24 else None
near = lambda a, b: bool(a) and all(abs(int(x[i:i + 2], 16) - int(y[i:i + 2], 16)) <= 3 for x, y in zip(a, b) for i in (0, 2, 4))
# the picture of the lights on the player's screen: the colours in the middle of its dots (its brightest), and how many points
PIC = """(() => { const c = document.querySelector('.pv-lights'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data, n = {}; let top = 0, all = 0;
  for (let i = 0; i < d.length; i += 4) top = Math.max(top, d[i] + d[i + 1] + d[i + 2]);
  for (let i = 0; i < d.length; i += 4) if (top && d[i] + d[i + 1] + d[i + 2] === top) { const k = [d[i], d[i + 1], d[i + 2]].map(v => v.toString(16).padStart(2, '0')).join(''); n[k] = 1; all++; }
  return [Object.keys(n), all]; })()"""
pic = lambda pg: pg.evaluate(PIC)
shows = lambda l, r, t=10.0: bool(wait(lambda: near(lights(), (l, r)), t))
b = None
def start(): return start_bridge(PORT, ("--player", folder, "--status-port", str(LAN)))
try:
    with sync_playwright() as p:
        br = p.chromium.launch(args=CHROME_ARGS)
        ctx = br.new_context(viewport={"width": 1280, "height": 800})
        # the editor makes the show, and leaves a project of its own in the browser
        b = start_bridge(PORT); pg = page(ctx, PORT)
        show = pg.evaluate(f"(() => {{ olm.loadProject({SHOW}); const c = project.controllers[0]; for (const f of project.fixtures) assign(f.id, c, 0); computePatch(); return projectText(); }})()")
        pg.evaluate("(() => { project.name = 'On the bench'; commit(); })()"); kept = wait(lambda: (lambda v: v if v and "On the bench" in v else None)(pg.evaluate("localStorage.getItem('noupix.project')")))
        check("the normal app is no player: the editor shows, no status in it", pg.evaluate("!PLAYER && !document.querySelector('#playerView') && getComputedStyle(document.querySelector('#app')).display !== 'none'"))
        check("and has none of its addresses", [fetch(f"http://127.0.0.1:{PORT}{x}").status for x in ("/status.json", "/player/schedule.csv")] == [404, 404])
        pg.evaluate("reloadPage.now = true"); pg.close(); b.terminate(); b.wait()
        put(show, "show.noupix"); put(RULES); before = open(inside("show.noupix")).read()

        set_clock("2026-12-12T18:00:00"); b = start(); pg = page(ctx, PORT)
        check("started at 18:00 in December: Holiday, its scene on the left and its playlist on the right", shows("ff0000", "00ff00"), lights())
        s = wait(lambda: (lambda s: s if s["preset"] == "Holiday" and s["output"]["sending"] and s["output"]["fps"] > 0 else None)(status())) or status()
        check("the status: the preset and why, the next change, the output, and the one name in the schedule that isn't in the show", s["why"] == "December" and s["next"] == {"at": "2026-12-13T00:30:00", "preset": "OFF"} and s["level"] == "warn" and s["problems"] == ["Not in the show: Nowhere."] and s["show"] == "Harbour Hall", s)
        check("the editor is hidden, the status shows", pg.evaluate("getComputedStyle(document.querySelector('#app')).display") == "none" and wait(lambda: "Holiday" in pg.inner_text("#playerView")) and "tomorrow at 12:30 AM" in pg.inner_text("#playerView"), pg.inner_text("#playerView"))
        pg.keyboard.press("b"); pg.keyboard.press("1"); pg.keyboard.press("Delete"); time.sleep(0.5)
        check("the editor's keys do nothing", near(lights(), ("ff0000", "00ff00")) and not pg.evaluate("ui.blackout"))
        r = logged()
        check("the start is logged, with its time and time zone", len(r) == 1 and (r[0]["from"], r[0]["to"], r[0]["rule"], r[0]["reason"]) == ("", "Holiday", "December", "start") and r[0]["time"].startswith("2026-12-12T18:00") and dt.datetime.fromisoformat(r[0]["time"]).utcoffset() is not None, r)

        set_clock("2026-12-13T00:29:57")
        check("past midnight it is still the evening before's", near(lights(), ("ff0000", "00ff00")))
        check("off at 00:30: black, still sent", shows("000000", "000000", 12) and (lambda t: (time.sleep(1), node.count(t, time.time()))[1] > 5)(time.time()) and status()["output"]["sending"], lights())
        check("off: the picture shows the fixtures, faint and grey", wait(lambda: pic(pg)[0] == ["222222"] and pic(pg)[1] > 50), pic(pg))
        check("logged as the schedule's", wait(lambda: logged()[-1]["to"] == "OFF") and logged()[-1]["reason"] in ("schedule", "clock changed"), logged()[-1])
        set_clock("2027-01-05T16:29:57"); time.sleep(1)
        check("on at 16:30 by itself: Warm White on both, by a name in other letters", shows("ff8000", "ff8000", 12) and logged()[-1]["reason"] == "schedule", (lights(), logged()[-1]))
        set_clock("2026-12-20T20:00:00")
        check("the clock set back: what that time asks for, logged as such", shows("ff0000", "00ff00") and wait(lambda: logged()[-1]["reason"] == "clock changed"), logged()[-1])
        set_clock("2027-01-10T18:00:00")
        check("a preset one zone has: the other goes dark", shows("0000ff", "000000"), lights())
        set_clock("2027-01-11T18:00:00")
        check("a preset the show hasn't: the default plays, and the status says so", shows("ff8000", "ff8000") and wait(lambda: status()["level"] == "bad") and "Nowhere" in status()["problems"][0] and "Nowhere is not in the show" in logged()[-1]["reason"], (status(), logged()[-1]))

        # power cut: killed, no goodbye, and started at another time
        n = len(logged()); pg.close(); b.send_signal(getattr(signal, "SIGKILL", signal.SIGTERM)); b.wait()
        set_clock("2027-02-03T19:00:00"); b = start(); pg = page(ctx, PORT)
        check("after a power cut: what plays now, not what played then", shows("ff8000", "ff8000") and wait(lambda: len(logged()) == n + 1) and logged()[-1]["reason"] == "start", logged()[-2:])

        # schedule.csv by hand
        put(HEAD + "default,,,Holiday,16:30,23:00,By hand\n")
        check("schedule.csv edited: in charge at once", shows("ff0000", "00ff00") and wait(lambda: logged()[-1]["reason"] == "schedule edited"), logged()[-1])
        put(HEAD + "default,,,Holiday,16:30,\nrange,nope\n"); s = wait(lambda: (lambda s: s if s["level"] == "warn" else None)(status())) or status()
        check("broken: the last good one goes on, and its lines are told", near(lights(), ("ff0000", "00ff00")) and any("Line 2" in x for x in s["problems"]) and any("Line 3" in x for x in s["problems"]), s)
        pg.close(); b.terminate(); b.wait(); b = start(); pg = page(ctx, PORT)
        check("still so after a start", shows("ff0000", "00ff00") and wait(lambda: status()["level"] == "warn"), status())
        os.remove(inside("schedule.csv"))
        check("and with schedule.csv gone", wait(lambda: any("There is no schedule.csv" in x for x in status()["problems"])) and near(lights(), ("ff0000", "00ff00")), status())

        # import and export, in the window
        def choose(text, name="new.csv"):
            pg.set_input_files("#playerView input[type=file]", {"name": name, "mimeType": "text/csv", "buffer": text.encode()})
            pg.wait_for_selector(".pv-import:not([hidden])"); time.sleep(0.2); return pg.inner_text(".pv-import")
        t = choose("rule,start,end,preset,on,off\ndefault,,,Holiday,16:30,25:00\n")
        check("an import with a mistake: told, nothing replaced", "Line 2" in t and "25:00" in t and not os.path.exists(inside("schedule.csv")) and pg.locator("text=Replace schedule").count() == 0, t)
        t = choose(RULES)
        check("a good one: the nights ahead first, and what isn't in the show", "2027-02-03" in t and "16:30 to 23:00" in t and "Nowhere" in t and pg.locator(".pv-nights tr").count() == 30 and not os.path.exists(inside("schedule.csv")), t)
        pg.click("text=Replace schedule")
        check("Replace puts it in charge", shows("ff8000", "ff8000") and open(inside("schedule.csv"), encoding="utf-8").read() == RULES and pg.evaluate("document.querySelector('.pv-import').hidden"))
        second = HEAD + "default,,,Warm White,16:30,23:00,Every day\nrange,2027-02-03,2027-02-04,Holiday,,,\n"
        choose(second, "second.csv"); pg.click("text=Replace schedule")
        check("another one takes its place", shows("ff0000", "00ff00") and open(inside("schedule.csv"), encoding="utf-8").read() == second)
        with pg.expect_download() as d: pg.click("text=Export schedule")
        check("Export gives that file", open(d.value.path(), encoding="utf-8").read() == open(inside("schedule.csv"), encoding="utf-8").read() and d.value.suggested_filename == "schedule.csv")

        # the phone
        ph = br.new_context(viewport={"width": 390, "height": 844}).new_page(); ph.on("pageerror", lambda e: errs.append(str(e)))
        ph.goto(f"http://127.0.0.1:{LAN}/"); ok = wait(lambda: "Holiday" in ph.inner_text("main") and "Sending" in ph.inner_text("main"))
        if os.environ.get("SHOTS"): ph.screenshot(path=os.path.join(os.environ["SHOTS"], "phone.png")); pg.screenshot(path=os.path.join(os.environ["SHOTS"], "player.png"))
        check("the status page on a phone: playing, next, output, and no buttons", ok and "Off" in ph.inner_text("main") and ph.locator("button, input, a").count() == 0 and ph.evaluate("document.documentElement.scrollWidth <= innerWidth"), ph.inner_text("main"))
        on_lan = lambda x, data=None: fetch(f"http://127.0.0.1:{LAN}{x}", data=data).status
        check("nothing else is there", [on_lan(x) for x in ("/index.html", "/app", "/remote", "/ws", "/rws", "/js/app.js", "/js/../noupix.py", "/player/schedule.csv", "/trigger", "/media-info")] == [404] * 10
              and [on_lan(x, b"x") for x in ("/player/schedule", "/player/check", "/player/quit", "/media?name=a.png", "/save-path", "/login")] == [404] * 6)
        check("nor stop it", fetch(f"http://127.0.0.1:{PORT}/player/quit", data=b"", headers={"Origin": "https://example.com"}).status == 403 and b.poll() is None)
        check("another site's page can't import here", fetch(f"http://127.0.0.1:{PORT}/player/schedule", data=RULES.encode(), headers={"Origin": "https://example.com"}).status == 403)

        # a second window, and the first one gone
        p2 = page(ctx, PORT); time.sleep(1.5)
        check("a second window doesn't disturb the first", near(lights(), ("ff0000", "00ff00")) and status()["output"]["sending"])
        pg.close(); t0 = time.time() + 6.5; time.sleep(7.5)
        check("and takes over when that one is gone", node.count(t0, time.time()) > 5 and near(lights(), ("ff0000", "00ff00")) and status()["level"] == "ok", status())
        n = len(logged()); p2.reload(); p2.wait_for_function("window.olm && olm.bridge.connected"); time.sleep(2)
        check("a reload plays on, and logs nothing", shows("ff0000", "00ff00") and len(logged()) == n, logged()[-1])
        p2.close()
        check("no window: the status says so", wait(lambda: status()["level"] == "bad" and "window" in status()["problems"][0]), status())
        now = page(ctx, PORT).evaluate("localStorage.getItem('noupix.project')")
        check("the show's file is as it was", open(inside("show.noupix")).read() == before)
        check("and so is the editor's project in this browser", now == kept, next((f"{now[max(0, i - 80):i + 80]} / {kept[max(0, i - 80):i + 80]}" for i, (x, y) in enumerate(zip(now, kept)) if x != y), "") if now and kept else (bool(now), bool(kept)))
        ph.context.close(); ctx.close(); b.terminate(); b.wait()

        # an empty folder, then its files
        folder = os.path.join(tmp, "new"); os.mkdir(folder); ctx = br.new_context(); b = start(); pg = page(ctx, PORT); time.sleep(1)
        check("an empty folder: dark, saying what is missing", status()["level"] == "bad" and any("show.noupix" in x for x in status()["problems"]) and any("schedule.csv" in x for x in status()["problems"]), status())
        put(RULES); put(show, "Harbour Hall.noupix")
        check("its files arriving late (a disk that mounts late) start it, whatever the show's name", shows("ff8000", "ff8000", 15), (lights(), status()))
        check("the picture of the lights: their colours, and fixtures only", wait(lambda: pic(pg)[0] == ["ff8000"]), pic(pg))
        pg.click("text=Edit schedule"); pg.wait_for_selector("#schedule h1"); check("the schedule editor covers it", not pg.locator(".pv-lights").is_visible())
        pg.keyboard.press("Escape"); pg.wait_for_selector(".pv-lights"); pg.set_viewport_size({"width": 800, "height": 900}); time.sleep(0.5)
        check("a narrow window has it above the status", pg.evaluate("document.querySelector('.pv-lights').getBoundingClientRect().bottom <= document.querySelector('.pv-name').getBoundingClientRect().top") and pic(pg)[0] == ["ff8000"])

        # Quit player, and the editor started on the same address under a window left open
        pg.click("text=Quit player"); time.sleep(0.5)
        check("Quit player asks first, the lights going on", "Stop the player?" in pg.inner_text(".pv-ask") and near(lights(), ("ff8000", "ff8000")))
        pg.click("text=Keep playing"); time.sleep(1.5)
        check("Keep playing keeps it", b.poll() is None and not pg.locator(".pv-ask").is_visible())
        def says(p, js):   # (asked while it reloads, it can't answer yet)
            try: return p.evaluate(js)
            except Exception: return None
        def gone():
            try: pg.wait_for_timeout(50)   # lets Playwright hear of it
            except Exception: pass
            return pg.is_closed() or pg.url.startswith("blob:")
        pg.click("text=Quit player"); pg.click("text=Stop and quit")
        check("Stop and quit: the program ends by itself, with no error", wait(lambda: b.poll() is not None) and b.returncode == 0, b.returncode)
        check("its window closes, or is a plain page that connects to nothing", wait(gone), "closed" if pg.is_closed() else pg.url)
        check("and the lights are dark", near(lights(), ("000000", "000000")), lights())
        b = start(); left = page(ctx, PORT); b.terminate(); b.wait(); b = start_bridge(PORT)
        check("a player window left open becomes the editor when that is what runs", wait(lambda: says(left, "typeof PLAYER !== 'undefined' && !PLAYER && !!window.olm && olm.bridge.connected") , 15))
        errs[:] = [e for e in errs if not ("404" in e and e.endswith("/status.json"))]   # asked of the editor, just before the reload
        left.evaluate("reloadPage.now = true"); b.terminate(); b.wait(); b = start()
        check("and the other way round", wait(lambda: says(left, "typeof PLAYER !== 'undefined' && PLAYER && !!document.querySelector('#playerView')"), 15) and shows("ff8000", "ff8000"))
        br.close()
    check("no errors in the pages", not errs, errs[:5])
finally:
    if b: b.terminate()
    node.close(); shutil.rmtree(tmp, ignore_errors=True)
print("FAILED:", fails or "none")
