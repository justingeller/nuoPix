# Syphon in, with a real Syphon sender (syphon_sender.py, the library nouPix comes with): the tile and its window, no
# program sending, choosing one, its picture on the fixtures the right way up and following, the qualities, flips, a
# still picture, the program gone and back, the helper ended, scenes, undo, files (one made on Windows too), Player mode.
# Spout's side is checked against a stand-in library (spout_fake.c), not on Windows with a real program: that is done by hand.
import json, os, shutil, signal, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE); sys.path.insert(0, ROOT)
from harness import CHROME_ARGS, FakeNode, start_bridge, app_error
from playwright.sync_api import sync_playwright
import sharedvideo
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8296
fails = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("  " + str(detail)[:500] if detail != "" else ""), flush=True); ok or fails.append(name)
def wait(fn, t=8.0):
    end = time.time() + t
    while time.time() < end:
        v = fn()
        if v: return v
        time.sleep(0.1)
    return fn()
check("a picture is made as wide as its quality, its shape kept, never bigger", [sharedvideo.small(1920, 1080, q) for q in (0, 1, 2)] == [(640, 360), (1280, 720), (1920, 1080)] and sharedvideo.small(300, 900, 0) == (300, 900) and sharedvideo.small(5000, 1, 0) == (640, 1))

# Spout, its library played by spout_fake.c (its functions at the places the real one has them)
cc = next((c for c in ("cc", "clang", "gcc") if shutil.which(c)), None)
if cc and os.name != "nt":
    tmp = tempfile.mkdtemp(); lib = os.path.join(tmp, "spout.so"); on = os.path.join(tmp, "on"); open(on, "w").close()
    subprocess.run([cc, "-shared", "-fPIC", "-w", "-o", lib, os.path.join(HERE, "spout_fake.c")], check=True)
    os.environ.update(NOUPIX_SPOUT_LIB=lib, FAKE_SPOUT=on)
    sp = sharedvideo.Spout()
    check("Spout: the programs sending are listed", bool(sp.lib) and sp.sources() == ["Fake wall"], sp.note)
    rx = sp.open("Fake wall", 0); f = rx.capture(1)
    check("Spout: a picture comes, made small, shown whole whatever its alpha", f and f[:2] == (434, 2) and len(f[2]) == 434 * 2 * 4 and f[2][:4] == bytes([255, 0, 0, 255]) and f[2][433 * 4:434 * 4] == bytes([0, 255, 0, 255]), f and f[:2])
    os.remove(on); gone = rx.capture(0.3); gone = rx.capture(0.3) or gone
    check("Spout: the program closed, nothing comes", gone is None and sp.sources() == [])
    open(on, "w").close(); f = rx.capture(1); rx.close()
    check("Spout: and it is taken up again", bool(f) and f[0] == 434)
    os.environ["NOUPIX_SPOUT_LIB"] = "/nowhere.dll"
    check("without its library Spout says how to set it up", "SpoutLibrary.dll" in sharedvideo.Spout().note)
    del os.environ["NOUPIX_SPOUT_LIB"]; shutil.rmtree(tmp)

class Sender:
    def __init__(self, name="Wall", w=1280, h=720):
        self.p = subprocess.Popen([sys.executable, os.path.join(HERE, "syphon_sender.py"), name, str(w), str(h)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True); self.p.stdout.readline()
    def say(self, s): self.p.stdin.write(s + "\n"); self.p.stdin.flush()
    def stop(self):
        try: self.say("stop"); self.p.wait(5)
        except (OSError, subprocess.TimeoutExpired): self.p.kill()
mac = sharedvideo.PROTO == "syphon" and not sharedvideo.Syphon().note
def helpers(b): return [int(l.split()[0]) for l in subprocess.run(["ps", "-axo", "pid,ppid,command"], capture_output=True, text=True).stdout.splitlines() if "--share-helper" in l and l.split()[1] == str(b.pid)]

bridge, snd = start_bridge(PORT), None
try:
  with sync_playwright() as pw:
    br = pw.chromium.launch(args=CHROME_ARGS); pg = br.new_page(viewport={"width": 1440, "height": 900})
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if app_error(m) else None)
    pg.goto(f"http://127.0.0.1:{PORT}/"); pg.wait_for_function("window.olm && olm.bridge.connected && olm.bridge.hello"); time.sleep(0.5)
    ev = pg.evaluate
    # two pixels on top, left and right, and one at the bottom
    ev("""(() => { const p = blankProject('S'); p.settings.compW = 200; p.settings.compH = 100; p.settings.transition = 0;
      p.zones = [newZone({ w: 200, h: 100, layers: [newLayer('b-rainbow')] })];
      p.fixtures = [newFixture('line', { x1: 40, y1: 20, x2: 160, y2: 20, pixels: 2 }), newFixture('line', { x1: 40, y1: 80, x2: 160, y2: 80, pixels: 2 })];
      olm.loadProject(p); ui.selZone = olm.project.zones[0].id; renderAll(); })()"""); time.sleep(0.5)
    modal = lambda: pg.locator(".vmodal").inner_text() if pg.locator(".vmodal").count() else ""
    tiles = ev("[...document.querySelectorAll('#srcList [data-input]')].map(t => t.dataset.input)")
    check("this computer's tile only: Syphon on a Mac, Spout on Windows", [t for t in tiles if t in ("syphon", "spout")] == ([sharedvideo.PROTO] if sharedvideo.PROTO else []), tiles)
    # a project from the other kind of computer says so, and nothing breaks
    other = "spout" if sharedvideo.PROTO == "syphon" else "syphon"
    ev("""o => { const p = JSON.parse(serialize()); p.sources.push({ id: 'far', kind: 'stream', proto: o, stream: 'X', name: 'X', hq: 9 }); p.zones[0].layers = [Object.assign(newLayer('b-rainbow'), { src: 'far' })]; olm.loadProject(p); ui.selZone = olm.project.zones[0].id; ui.rightTab = 'content'; renderAll(); }""", other)
    say = lambda: pg.locator("#right, .right").first.inner_text()
    check("a source from the other kind of computer says what it is for", wait(lambda: ("Spout is for Windows" if other == "spout" else "Syphon is for Macs") in pg.locator("body").inner_text()) and ev("[srcById('far').hq, streamState(srcById('far'))]") == [0, "error"])
    if not mac:
        print("PASS no Syphon here: the rest is skipped"); check("no errors", not errs, errs[:3]); br.close(); raise SystemExit
    ev("""(() => { const p = JSON.parse(serialize()); p.sources = p.sources.filter(s => s.id !== 'far'); p.zones[0].layers = [newLayer('b-rainbow')]; olm.loadProject(p); ui.selZone = olm.project.zones[0].id; renderAll(); })()""")

    pg.locator("#srcList [data-input=syphon]").click()
    mine = lambda: pg.locator(".vrow", has_text="Wall")
    check("with no sender the window says so and what to do", wait(lambda: "No program is sending with Syphon" in modal() or pg.locator(".vrow").count() > 0), modal())
    snd = Sender()
    check("a program that starts sending shows by itself", bool(wait(lambda: mine().count() == 1)) and "NDI" not in modal(), modal())
    mine().click()
    src = ev("olm.project.sources.at(-1)"); sid = src["id"]
    check("choosing it adds a Syphon source", src["proto"] == "syphon" and src["stream"].endswith(": Wall") and src["hq"] == 0, src)
    col = lambda: ev("olm.project.fixtures.flatMap(f => Array.from(f._col))")
    like = lambda want: (lambda c: len(c) == 12 and all(abs(a - b) < 14 for a, b in zip(c, want)))(col())
    check("its picture is on the fixtures, the right way up and round", wait(lambda: like([255, 0, 0, 0, 255, 0, 0, 0, 128, 0, 0, 128])), col())
    size = lambda: ev("(streams.status[streamKey(srcById('%s'))] || {}).size" % sid)
    check("Light is 640 wide", wait(lambda: size() == [640, 360]), size())
    ev("window.__n = mediaEls.get('%s')._frames" % sid); time.sleep(2); n = ev("(mediaEls.get('%s')._frames - __n) / 2" % sid)
    print("INFO frames a second:", n)
    check("it keeps coming", n > 15, n)
    snd.say("0 0 255 255 255 0")
    check("it follows the program", wait(lambda: like([0, 0, 255, 255, 255, 0, 0, 0, 128, 0, 0, 128])), col())
    for label, want in (("720p", [1280, 720]), ("1080p", [1280, 720]), ("Light", [640, 360])):
        pg.get_by_role("button", name=label, exact=True).click()
        check(f"{label}: {want[0]} wide, no bigger than it is sent", wait(lambda: size() == want), size())
    pg.get_by_role("button", name="Flip vertically").click()
    check("flipped over, for a program that sends upside down", wait(lambda: like([0, 0, 128, 0, 0, 128, 0, 0, 255, 255, 255, 0])), col())
    ev("undo()")
    check("undo turns it back", wait(lambda: like([0, 0, 255, 255, 255, 0, 0, 0, 128, 0, 0, 128])), col())
    snd.say("still"); time.sleep(4)
    check("a program showing a still picture isn't taken for one that's gone", ev("streamState(srcById('%s'))" % sid) == "ok")
    # scenes and layers, as any source
    ev("storeScene(olm.project.zones[0]); const z = olm.project.zones[0]; z.layers = [newLayer('b-solid')]; storeScene(z); goScene(z, z.scenes[0])")
    check("a scene brings it back", wait(lambda: like([0, 0, 255, 255, 255, 0, 0, 0, 128, 0, 0, 128])), col())
    # gone, and back
    snd.stop()
    check("the program closed: the source is off, nothing else stops", wait(lambda: ev("streamState(srcById('%s'))" % sid) == "waiting", 12) and bridge.poll() is None, ev("streams.status"))
    snd = Sender(); snd.say("255 255 0 0 255 255")
    check("opened again, it plays again by itself", wait(lambda: like([255, 255, 0, 0, 255, 255, 0, 0, 128, 0, 0, 128]), 20), col())
    # the helper ended, as a graphics driver might
    for p in helpers(bridge): os.kill(p, signal.SIGKILL)
    check("the helper ended: the bridge goes on", wait(lambda: not helpers(bridge)) is not None and ev("olm.bridge.connected") and bridge.poll() is None)
    snd.say("0 255 0 255 0 0")
    check("and a new one carries on", wait(lambda: like([0, 255, 0, 255, 0, 0, 0, 0, 128, 0, 0, 128]), 30), col())
    ev("olm.loadProject(JSON.parse(serialize()))")
    check("saved and opened, it plays", wait(lambda: like([0, 255, 0, 255, 0, 0, 0, 0, 128, 0, 0, 128]), 15), col())
    # Player mode: a preset whose scene plays it, on the wire
    show = ev("""() => { const p = project, c = newController({ name: 'C', ip: '127.0.0.1', startUniverse: 0 }); p.controllers = [c]; p.settings.gamma = 1; p.fixtures.forEach(f => { f.gamma = 1; assign(f.id, c, 0); });
      p.zones[0].scenes[0].name = 'Live'; p.zones[0].layers = [newLayer('b-rainbow')]; computePatch(); return projectText(); }""")
    ev("olm.project.sources = olm.project.sources.filter(s => s.id !== '%s'); syncStreams()" % sid)
    pdir, node = tempfile.mkdtemp(), FakeNode()
    open(os.path.join(pdir, "show.noupix"), "w").write(show)
    open(os.path.join(pdir, "schedule.csv"), "w").write("rule,start,end,preset,on,off,note\ndefault,,,Live,00:00,23:59,\n")
    player = start_bridge(PORT + 1, ("--player", pdir, "--status-port", "0"))
    try:
        p2 = br.new_context().new_page(); p2.goto(f"http://127.0.0.1:{PORT + 1}/")
        wire = lambda: list((node.last(0) or b"")[:12])
        ok = lambda want: len(wire()) == 12 and all(abs(a - b) < 14 for a, b in zip(wire(), want))
        check("Player mode plays it, on the wire", wait(lambda: ok([0, 255, 0, 255, 0, 0, 0, 0, 128, 0, 0, 128]), 25), wire())
        snd.say("255 0 255 0 0 0")
        check("and follows the program", wait(lambda: ok([255, 0, 255, 0, 0, 0, 0, 0, 128, 0, 0, 128])), wire())
        snd.stop(); snd = None; time.sleep(8); was = node.last(0)
        check("Player mode goes on when the program closes", player.poll() is None and bool(was) and p2.evaluate("olm.bridge.connected"))
        snd = Sender(); snd.say("0 0 0 255 255 255")
        check("and takes it up again by itself", wait(lambda: ok([0, 0, 0, 255, 255, 255, 0, 0, 128, 0, 0, 128]), 20), wire())
    finally:
        player.kill(); shutil.rmtree(pdir, ignore_errors=True)
    check("no errors", not errs, errs[:3])
    br.close()
except SystemExit:
    pass
finally:
    if snd: snd.stop()
    bridge.kill()
check("the helper goes with the bridge", wait(lambda: not helpers(bridge)))
print("FAILED:", fails or "none")
sys.exit(1 if fails else 0)
