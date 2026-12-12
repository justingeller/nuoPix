# Recording in the editor and playing in Player mode, end to end: what plays recorded live as it goes out; one video
# from its first frame to its last, whether it plays already or not, everything as it was after it; a look rendered
# offline, its length, its loop and nothing dropped; the Record window, its list, .fseq; what can't be recorded; the
# player playing a recording in a preset's place, with no window too, off, replaced, damaged, another patch.
import os, sys, time, json, shutil, subprocess, tempfile, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from harness import CHROME_ARGS, FakeNode, start_bridge, fetch, app_error
import recording as R
from playwright.sync_api import sync_playwright
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8292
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
if not shutil.which("ffmpeg"):
    print("SKIP: needs ffmpeg to make the test video"); print("FAILED: none"); sys.exit(0)
D = tempfile.mkdtemp(prefix="noupix-rec-"); recs, folder, clock = os.path.join(D, "recordings"), os.path.join(D, "hall"), os.path.join(D, "clock")
os.environ["NOUPIX_RECORDINGS_DIR"] = recs; os.mkdir(folder)
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *sum((["-f", "lavfi", "-i", f"color=c={c}:size=160x90:rate=25:duration=1"] for c in ("red", "lime", "blue")), []), "-filter_complex", "[0][1][2]concat=n=3", "-c:v", "libvpx", "-b:v", "300k", "-g", "5", f"{D}/rgb.webm"], check=True)
SHOW = """(() => { const p = blankProject('Harbour Hall'); p.settings.compW = 200; p.settings.compH = 50; p.settings.fade = 0; p.settings.gamma = 1;
  const solid = hex => { const L = newLayer('b-solid'); L.params['b-solid'] = { color: [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255).concat(1) }; return L; };
  const a = newZone({ name: 'All', x: 0, y: 0, w: 200, h: 50, layers: [solid('#ff8000')] });
  a.scenes = [{ id: 'a1', name: 'Amber', fade: 0, layers: [solid('#ff8000')] }, { id: 'a2', name: 'Rain', fade: 0, layers: [newLayer('b-rainbow')] }, { id: 'a3', name: 'Beat', fade: 0, layers: [newLayer('b-kickrings')] }];
  a.scene = 'a1';
  p.zones = [a]; p.controllers = [newController({ name: 'North', ip: '127.0.0.1', startUniverse: 0 }), newController({ name: 'South', ip: '127.0.0.1', startUniverse: 5 })];
  p.fixtures = [newFixture('line', { x1: 10, y1: 25, x2: 90, y2: 25, pixels: 4 }), newFixture('line', { x1: 110, y1: 25, x2: 190, y2: 25, pixels: 4 })];
  return p; })()"""
node, errs, b = FakeNode(), [], None
def page(ctx):
    pg = ctx.new_page(); pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text + " " + m.location.get("url", "")) if app_error(m) else None)
    pg.goto(f"http://127.0.0.1:{PORT}/"); pg.wait_for_function("window.olm && olm.bridge.connected && olm.bridge.hello")
    return pg
def lights():
    d = node.last(0); return tuple(d[:3]) if d else None
near = lambda a, b, by=6: bool(a) and all(abs(x - y) <= by for x, y in zip(a, b))
shows = lambda c, t=10.0: bool(wait(lambda: near(lights(), c), t))
AMBER, RED, GREEN, BLUE, BLACK = (255, 128, 0), (255, 0, 0), (0, 255, 0), (0, 0, 255), (0, 0, 0)
def colours(name, at=0):   # a pixel of each frame, the first one or the one at that channel
    r = R.Reader(os.path.join(recs, name + R.EXT)); return r, [tuple(f[at:at + 3]) for f in r.all()]
def runs(cs):   # the colours in turn, and for how many frames
    out = []
    for c in cs:
        k = next((n for n, v in (("R", RED), ("G", GREEN), ("B", BLUE), ("A", AMBER), ("-", BLACK)) if near(c, v, 40)), "?")
        if out and out[-1][0] == k: out[-1][1] += 1
        else: out.append([k, 1])
    return out
try:
    with sync_playwright() as p:
        br = p.chromium.launch(args=CHROME_ARGS + ["--autoplay-policy=no-user-gesture-required"]); ctx = br.new_context(viewport={"width": 1280, "height": 860}, accept_downloads=True)
        b = start_bridge(PORT); pg = page(ctx); ev = pg.evaluate
        idle = lambda t=30: wait(lambda: not ev("recOn()"), t)
        toasts = lambda: ev("[...document.querySelectorAll('.toast')].map(t => t.textContent).join(' | ')")
        ev(f"olm.loadProject({SHOW})")
        pg.click("#btnRec"); t = pg.inner_text(".recmodal")
        check("nothing patched: said, and Record is off", "No fixture is patched" in t and pg.locator(".recmodal footer .primary").is_disabled(), t)
        pg.keyboard.press("Escape")
        ev("project.fixtures.forEach((f, i) => assign(f.id, project.controllers[i], 0)); computePatch(); commit()")
        check("the lights", shows(AMBER), lights())

        # live, from the window
        pg.click("#btnRec"); pg.click(".recmodal >> text=Live"); pg.fill(".recmodal [aria-label=Name]", "Evening"); t = pg.inner_text(".recmodal")
        check("what it needs to know: universes, size, the hour", "2 universes" in t and "a minute" in t and "hour" in t, t)
        if os.environ.get("SHOTS"): pg.screenshot(path=os.path.join(os.environ["SHOTS"], "record.png"))
        pg.click(".recmodal footer .primary"); t0 = time.time(); time.sleep(1.5)
        ev("recallScene(project.zones[0], project.zones[0].scenes[1], 0)"); time.sleep(1.0); t = pg.inner_text("#btnRec")
        pg.click("#btnRec"); took = time.time() - t0; idle()
        r, cs = colours("Evening")
        check("live: as long as it ran, what played in it, the button telling the time", abs(len(cs) / 40 - took) < 0.5 and near(cs[2], AMBER) and not near(cs[-1], AMBER) and "Stop" in t.title() and "0:0" in t, (len(cs), took, t))
        check("every universe, 512 channels each, with its controller", [(u["universe"], u["controller"], u["channels"]) for u in r.universes] == [(0, "North", 512), (5, "South", 512)])
        m = r.header["fixtures"]; check("the pixel map: where each pixel is and its channel", [f["ch"] for f in m] == [[0, 3, 6, 9], [512, 515, 518, 521]] and m[0]["points"][:2] == [10, 25] and m[0]["order"] == "RGB", m)
        ev("setOutput(false)"); n = node.count(0, 9e12); time.sleep(0.5); n = node.count(0, 9e12); ev("recordLive({ name: 'Quiet', fps: 40 })"); time.sleep(1); ev("recStop()"); idle()
        check("with the output off: recorded, nothing sent", len(colours("Quiet")[1]) > 25 and node.count(0, 9e12) == n, (len(colours("Quiet")[1]), node.count(0, 9e12) - n)); ev("setOutput(true)")

        # a video, start to end
        ev("recallScene(project.zones[0], project.zones[0].scenes[0], 0)"); pg.set_input_files("#fileMedia", f"{D}/rgb.webm")
        wait(lambda: ev("project.sources.some(s => s.kind === 'video' && mediaEls.get(s.id)?.duration > 0)")); ev("(() => { window.V = project.sources.find(s => s.kind === 'video'); recallScene(project.zones[0], project.zones[0].scenes[0], 0); })()"); time.sleep(0.5)
        ev("loadSource(V.id)"); pg.wait_for_selector("text=Record this video…"); ev("recallScene(project.zones[0], project.zones[0].scenes[0], 0)"); time.sleep(0.3)
        undo = ev("JSON.stringify(project.zones[0].layers)"); pg.click("text=Record this video…"); t = pg.inner_text(".recmodal"); check("the video's window: its name, its length, that it isn't playing", "0:03" in t and "isn’t playing now" in t and pg.get_attribute(".recmodal [aria-label=Name]", "placeholder") == "rgb", t)
        pg.click(".recmodal footer .primary"); t0 = time.time(); check("it ends by itself", idle(15) and 2.5 < time.time() - t0 < 8, time.time() - t0)
        r, cs = colours("rgb", 9); u = runs(cs)   # (the clip stands in the middle of the wide canvas: the first line's last pixel is on it)
        check("a video: exactly its length, from its first frame to its last, each part as long as in it", len(cs) == 120 and [k for k, _ in u if _ > 2] == ["R", "G", "B"] and all(abs(n - 40) <= 6 for k, n in u if n > 2), (len(cs), u))
        check("then the zone plays what it did", ev("JSON.stringify(project.zones[0].layers)") == undo and ev("project.zones[0].scene") == "a1" and shows(AMBER), lights())
        ev("loadSource(V.id); V.trimIn = 1; V.trimOut = 2; V.rate = 2; applyVideoOptions(V, mediaEls.get(V.id));"); time.sleep(0.7)
        ev("recordVideo(V, { name: 'part', fps: 50 })"); idle(15); r, cs = colours("part", 9)
        check("already playing, trimmed, at twice its speed, 50 a second: half a second of green", len(cs) == 25 and [k for k, n in runs(cs) if n > 2] == ["G"], (len(cs), runs(cs)))
        time.sleep(1); check("and it loops on as before", ev("(() => { const e = mediaEls.get(V.id); return !e.paused && !e._held && project.zones[0].layers[0].src === V.id; })()"))
        ev("V.trimIn = 0; V.trimOut = 0; V.rate = 1; applyVideoOptions(V, mediaEls.get(V.id)); 0"); had = os.path.getmtime(os.path.join(recs, "rgb.npxrec"))
        ev("recordVideo(V, { name: 'rgb', fps: 40 })"); wait(lambda: ev("rec.frames > 0")); pg.click("#btnRec"); idle()
        check("stopped by hand: kept up to there", len(colours("rgb")[1]) in range(10, 100) and os.path.getmtime(os.path.join(recs, "rgb.npxrec")) > had, len(colours("rgb")[1]))

        # rendered
        ev("recallScene(project.zones[0], project.zones[0].scenes[1], 0)"); time.sleep(0.3); was = ev("[project.zones[0].scene, JSON.stringify(project.zones[0].layers), clockT]")
        ev("recordRender('Rain', { name: 'Rain', fps: 40, seconds: 5, blend: 1 })"); r, cs = (idle(60), colours("Rain"))[1]
        jump = lambda a, b: max(abs(x - y) for x, y in zip(a, b)); steps = [jump(a, b) for a, b in zip(cs, cs[1:])]
        check("rendered: exactly as long as asked, every frame another", len(cs) == 200 and sum(s > 0 for s in steps) > 120, (len(cs), sum(s > 0 for s in steps)))
        check("it loops with no jump: its last frame leads into its first", jump(cs[-1], cs[0]) <= max(steps) + 3, (jump(cs[-1], cs[0]), max(steps)))
        check("and the zone is as it was, the clock never turned back", ev("[project.zones[0].scene, JSON.stringify(project.zones[0].layers)]") == was[:2] and ev("clockT") > was[2] and wait(lambda: lights() and True))
        ev("project.zones[0].scenes.push({ id: 'a4', name: 'Clip', fade: 0, layers: [newLayer(V.id)] }); commit()")
        ev("recordRender('Clip', { name: 'Clip', fps: 40, seconds: 3, blend: 0 })"); idle(90); u = runs(colours("Clip", 9)[1])
        check("a video rendered: each frame at its moment", [k for k, n in u] == ["R", "G", "B"] and all(abs(n - 40) <= 2 for _, n in u), u)
        ev("recordDialog({ look: 'Beat' })"); t = pg.inner_text(".recmodal"); check("what follows the music can't be rendered: said", "Record this one live" in t and pg.locator(".recmodal footer .primary").is_disabled(), t); pg.keyboard.press("Escape")

        # the list
        pg.click("#btnRec"); pg.wait_for_selector(".recone"); row = pg.locator(".recone", has_text="Evening"); row.get_by_role("button", name="Export").first.click()
        if os.environ.get("SHOTS"): pg.screenshot(path=os.path.join(os.environ["SHOTS"], "recordings.png"))
        clip = pg.locator(".recone", has_text="Clip"); clip.locator("text=Play").first.click(); pg.wait_for_selector(".recpic")
        SQ = "(k => { const c = document.querySelector('.recpic'), n = +getComputedStyle(c).height.replace('px', ''), s = c.height; return [...c.getContext('2d').getImageData(s * (k + 0.4), s * 0.4, 1, 1).data].slice(0, 3); })"
        seen = [bool(wait(lambda c=c: near(ev(SQ + "(3)"), c, 40), 8)) for c in (RED, GREEN, BLUE, RED)]
        check("Play: the universe's pixels in their colours, round and round, the export closed", all(seen) and pg.locator(".recpic").count() == 1 and row.locator(".recmore").is_hidden() and "North · universe 0 · 4 px" in clip.inner_text() and near(ev(SQ + "(0)"), BLACK), (seen, clip.inner_text()))
        clip.locator("text=Pause").click(); pos = clip.locator("input[type=range]"); pos.evaluate("e => { e.value = 60; e.dispatchEvent(new Event('input')); }")
        check("paused, the slider goes to a moment", wait(lambda: near(ev(SQ + "(3)"), GREEN, 40)) and (time.sleep(0.4), pos.input_value())[1] == "60" and "0:01 of 0:03" in clip.inner_text(), (pos.input_value(), clip.inner_text()))
        clip.locator("select").select_option("1"); time.sleep(0.5); check("another universe: its own pixels", "South" in clip.locator("select").evaluate("e => e.selectedOptions[0].text") and near(ev(SQ + "(0)"), GREEN, 40), ev(SQ + "(0)"))
        if os.environ.get("SHOTS"): pg.screenshot(path=os.path.join(os.environ["SHOTS"], "preview.png"))
        check("one that isn't there: refused", fetch(f"http://127.0.0.1:{PORT}/recordings/universe?file=Clip.npxrec&u=9&block=0").status == 400)
        row.get_by_role("button", name="Export").first.click(); check("the export opened, the preview closed", pg.locator(".recpic").count() == 0)
        row.locator(".checkrow", has_text="South").click(); row.locator(".recmore .primary").click(); wait(lambda: "Saved" in row.inner_text())
        check(".fseq of the controllers ticked, next to it, with its table", "512 channels" in row.inner_text() and os.path.exists(os.path.join(recs, "Evening.fseq")) and os.path.exists(os.path.join(recs, "Evening channels.csv")), row.inner_text())
        ex = pg.locator(".recone", has_text="Clip"); ex.get_by_role("button", name="Export").first.click(); ex.locator("text=PixLite (.scn)").click(); wait(lambda: "OUT 1: 4 px" in ex.inner_text()); ex.locator(".recmore .primary").click(); wait(lambda: "Saved" in ex.inner_text())
        fn = os.path.join(recs, "Clip - North.scn"); sc = open(fn, "rb").read() if os.path.exists(fn) else b""
        check(".scn for a PixLite: one controller, its outputs' pixels, every frame", len(sc) == 1024 + 120 * 1024 and sc[4:8] == b"Scen" and near(tuple(sc[512 + 60 * 1024 + 512 + 9:][:3]), GREEN, 40) and sc[18:24] == b"\0\0\0\0\4\0", (ex.inner_text(), len(sc)))
        if os.environ.get("SHOTS"): pg.screenshot(path=os.path.join(os.environ["SHOTS"], "scn.png"))
        ex.locator("text=Falcon Player").click()
        check("outputs as they hang: free channels before a fixture are dark pixels, a universe's last two skipped", ev("""(() => { const c = project.controllers[0], f = newFixture('line', { x1: 10, y1: 5, x2: 190, y2: 5, pixels: 180 }); project.fixtures.push(f); markGeom(); rebuildGeometry(); assign(f.id, c, 0); f.addr = { u: 0, ch: 31 }; computePatch(); const p = recMap().outputs[0].px[0]; project.fixtures.pop(); c.chains[0].pop(); computePatch(); return [p.length, p[4], p[10], p[169], p[170]]; })()""") == [190, -1, 30, 507, 512])
        with pg.expect_download() as d: row.locator("text=Download").click()
        check("Download gives the file", open(d.value.path(), "rb").read() == open(os.path.join(recs, "Evening.npxrec"), "rb").read())
        q = pg.locator(".recone", has_text="Quiet"); q.locator("text=Delete").click(); pg.locator("[role=alertdialog] .primary, [role=alertdialog] .danger").last.click(); wait(lambda: not os.path.exists(os.path.join(recs, "Quiet.npxrec")))
        check("Delete asks, then deletes", not os.path.exists(os.path.join(recs, "Quiet.npxrec"))); pg.keyboard.press("Escape")
        check("another site can't", fetch(f"http://127.0.0.1:{PORT}/recordings/delete", data=b'{"file":"Evening.npxrec"}', headers={"Origin": "https://example.com"}).status == 403 and os.path.exists(os.path.join(recs, "Evening.npxrec")))
        ev("ui.master = 1; toggleBlackout()"); pg.click("#btnRec"); t = pg.inner_text(".recmodal"); check("blackout on: said", "Blackout is on" in t, t); pg.keyboard.press("Escape"); ev("toggleBlackout()")
        show = ev("(() => { project.zones[0].scenes = project.zones[0].scenes.filter(s => s.id !== 'a4'); project.sources = project.sources.filter(s => s.id !== V.id); project.zones[0].layers = []; return projectText(); })()")
        ev("reloadPage.now = true"); pg.close(); b.terminate(); b.wait()

        # Player mode
        os.environ["NOUPIX_CLOCK_FILE"] = clock
        def set_clock(t):
            with open(clock + ".new", "w") as f: f.write(str(dt.datetime.fromisoformat(t).timestamp() - time.time()))
            os.replace(clock + ".new", clock)
        status = lambda: json.loads(fetch(f"http://127.0.0.1:{PORT}/status.json").body)
        put = lambda text, fn: open(os.path.join(folder, fn), "w", encoding="utf-8").write(text)
        put(show, "show.noupix"); put("rule,start,end,preset,on,off,note\ndefault,,,Amber,16:00,23:00,\nrange,2027-01-10,,rgb,,,\nrange,2027-01-11,,Rain,,,\n", "schedule.csv")
        prec = os.path.join(folder, "recordings"); os.mkdir(prec); start = lambda: start_bridge(PORT, ("--player", folder, "--status-port", str(PORT + 1)))
        rgb = R.Writer(os.path.join(prec, "rgb.npxrec"), dict(R.Reader(os.path.join(recs, "Evening.npxrec")).header, name="rgb"), 1024)
        for c in (RED, GREEN, BLUE):
            for _ in range(80): rgb.add(bytes(c) * 4 + bytes(500) + bytes(c) * 4 + bytes(500))
        rgb.close()
        set_clock("2027-01-10T18:00:00"); b = start()
        seen = [bool(wait(lambda c=c: near(lights(), c), 8)) for c in (RED, GREEN, BLUE, RED)]
        check("a recording named as the preset plays with no window at all, in a loop", all(seen), seen)
        s = status(); check("the status: only told that no window is there", s["level"] == "warn" and s["recorded"] and s["output"]["sending"] and 38 <= s["output"]["fps"] <= 42, s)
        pg = page(ctx); ev = pg.evaluate; wait(lambda: status()["level"] == "ok"); t0 = time.time(); time.sleep(3); n = node.count(t0, time.time()) / 2 / 3
        check("with a window: nothing wrong, 40 a second on the wire, it draws nothing", status()["level"] == "ok" and 38 <= n <= 42 and ev("player.recorded && !project.zones.some(z => z.layers.length)"), (status(), n))
        check("the picture of the lights follows it", all(wait(lambda c=c: near(ev("Array.from(project.fixtures[1]._disp.slice(0, 3))"), c), 8) for c in (RED, GREEN, BLUE)) and "recording" in pg.inner_text("#playerView").lower(), pg.inner_text("#playerView"))
        set_clock("2027-01-05T18:00:00"); check("a preset with none plays live", shows(AMBER) and status()["recorded"] is False, (lights(), status()))
        set_clock("2027-01-05T23:30:00"); check("off", shows(BLACK))
        set_clock("2027-01-10T18:00:00"); wait(lambda: near(lights(), BLUE)); set_clock("2027-01-10T23:30:00"); time.sleep(2.5); t0 = time.time(); time.sleep(1)
        check("off after a recording: dark, and still sent", near(lights(), BLACK) and node.count(t0, time.time()) > 50, lights())
        set_clock("2027-01-11T18:00:00"); wait(lambda: status()["recorded"] is False and lights() != BLACK); shutil.copy(os.path.join(recs, "Rain.npxrec"), prec)
        check("a recording put there while its preset plays takes over", wait(lambda: status()["recorded"]), status())
        with open(os.path.join(prec, "Rain.npxrec"), "r+b") as f: f.seek(R.Reader(f.name).index[1][0] + 20); f.write(b"x" * 400)
        s = wait(lambda: (lambda s: s if not s["recorded"] and any("read" in x for x in s["problems"]) else None)(status()), 15) or status()
        check("damaged: its preset plays live, and it is told", not s["recorded"] and any("Rain.npxrec" in x for x in s["problems"]) and wait(lambda: lights() != BLACK), s)
        old = R.Reader(os.path.join(prec, "rgb.npxrec")); w = R.Writer(old.fn, dict(old.header, patch="other"), old.size); [w.add(f) for f in old.all()]; w.close(); set_clock("2027-01-10T18:00:00")
        check("made for another patch: plays, and it is told", wait(lambda: any("changed since" in x for x in status()["problems"]), 15) and status()["recorded"], status())
        check("the log has them all", wait(lambda: "rgb" in open(os.path.join(folder, "logs", "presets-2027.csv"), encoding="utf-8").read()))
        pg.set_viewport_size({"width": 1280, "height": 800})
        if os.environ.get("SHOTS"): pg.screenshot(path=os.path.join(os.environ["SHOTS"], "playing.png"))
        br.close()
    check("no errors in the pages", not errs, errs[:5])
finally:
    if b: b.terminate()
    node.close(); shutil.rmtree(D, ignore_errors=True)
print("FAILED:", fails or "none")
