# The trigger for another recorder (an ENTTEC S-Play) while JGPix records: off at first; 0, then its value with the
# video's first picture, then 0 with its last, on the wire as Art-Net; Start early; Live and Stop; a channel and value of
# your own; in a universe that goes out anyway; a channel with pixels refused; sACN, its stream ended; Test; a window
# that closes; kept after a reload.
import os, sys, time, json, shutil, socket, struct, subprocess, tempfile, threading
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import CHROME_ARGS, FakeNode, start_bridge, app_error
from playwright.sync_api import sync_playwright
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8298
fails = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("  " + str(detail)[:500] if detail != "" else ""), flush=True); ok or fails.append(name)
def wait(fn, t=10.0):
    end = time.time() + t
    while time.time() < end:
        v = fn()
        if v: return v
        time.sleep(0.05)
    return fn()
if not shutil.which("ffmpeg"):
    print("SKIP: needs ffmpeg to make the test video"); print("FAILED: none"); sys.exit(0)
D = tempfile.mkdtemp(prefix="noupix-trig-"); os.environ["NOUPIX_RECORDINGS_DIR"] = os.path.join(D, "recordings")
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *sum((["-f", "lavfi", "-i", f"color=c={c}:size=160x90:rate=25:duration=1"] for c in ("red", "lime", "blue")), []), "-filter_complex", "[0][1][2]concat=n=3", "-c:v", "libvpx", "-b:v", "300k", "-g", "5", f"{D}/rgb.webm"], check=True)
SHOW = """(() => { const p = blankProject('Wall'); p.settings.compW = 200; p.settings.compH = 50; p.settings.fade = 0; p.settings.gamma = 1;
  const L = newLayer('b-solid'); L.params['b-solid'] = { color: [1, 1, 1, 1] };
  p.zones = [newZone({ name: 'All', x: 0, y: 0, w: 200, h: 50, layers: [L] })]; p.controllers = [newController({ name: 'North', ip: '127.0.0.1', startUniverse: 0 })];
  p.fixtures = [newFixture('line', { x1: 80, y1: 25, x2: 120, y2: 25, pixels: 4 })];
  return p; })()"""
class Sacn:   # the sACN packets that arrive: (time, universe, options, data)
    def __init__(self):
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if sys.platform == "darwin": self.s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.s.bind(("127.0.0.1", 5568)); self.log = []; threading.Thread(target=self.loop, daemon=True).start()
    def loop(self):
        while True:
            d = self.s.recv(2048)
            if len(d) > 126 and d[4:16] == b"ASC-E1.17\0\0\0": self.log.append((time.time(), struct.unpack(">H", d[113:115])[0], d[112], d[126:]))
node, sacn, errs, b = FakeNode(), Sacn(), [], None
def since(t, uni, ch=1):   # the channel's values in turn, each with when it came
    out = []
    with node.lock: log = [e for e in node.log if e[0] >= t and e[1] == 0x5000 and e[2] == uni and len(e[4]) >= ch]
    for e in log:
        if not out or out[-1][1] != e[4][ch - 1]: out.append((e[0], e[4][ch - 1]))
    return out
def colour(t, want):   # when the first pixel first showed a colour, and last
    with node.lock: log = [e[0] for e in node.log if e[0] >= t and e[1] == 0x5000 and e[2] == 0 and all(abs(a - c) < 60 for a, c in zip(e[4][:3], want))]
    return (log[0], log[-1]) if log else (0, 0)
vals = lambda t, uni, ch=1: [v for _, v in since(t, uni, ch)]
def page(ctx):
    pg = ctx.new_page(); pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text + " " + m.location.get("url", "")) if app_error(m) else None)
    pg.goto(f"http://127.0.0.1:{PORT}/"); pg.wait_for_function("window.olm && olm.bridge.connected && olm.bridge.hello"); return pg
try:
    with sync_playwright() as p:
        br = p.chromium.launch(args=CHROME_ARGS + ["--autoplay-policy=no-user-gesture-required"]); ctx = br.new_context(viewport={"width": 1280, "height": 860})
        b = start_bridge(PORT); pg = page(ctx); ev = pg.evaluate
        idle = lambda t=30: wait(lambda: not ev("recOn()"), t)
        ev(f"olm.loadProject({SHOW})"); ev("() => { assign(project.fixtures[0].id, project.controllers[0], 0); commit(); }")
        pg.set_input_files("input[type=file][accept*='video']", f"{D}/rgb.webm")
        wait(lambda: ev("recVideos().length && videoSeconds(recVideos()[0]) > 2.5"))
        vid = ev("recVideos()[0].id"); ev("project.sources.find(s => s.kind === 'video').loop = true")
        ev("setOutput(true)"); wait(lambda: node.last(0))
        rec = lambda name, f="": ev(f"(() => {{ {f} recordVideo(srcById('{vid}'), {{ name: '{name}', fps: 40, dir: '' }}); }})()")
        # off at first
        t = time.time(); rec("plain"); wait(lambda: ev("recOn()")); idle()
        check("off at first: no trigger goes out", not since(t, 31))
        # switched on in the Record window
        pg.click("#btnRec"); box = pg.locator(".recmodal"); box.locator("text=Trigger another recorder").click()
        check("the Record window: universe 31, channel 1, 255 at first", [box.locator(f"[aria-label='Trigger {k}']").input_value() for k in ("universe", "channel", "value")] == ["31", "1", "255"])
        if os.environ.get("SHOT"): pg.screenshot(path=os.environ["SHOT"])
        t = time.time(); box.locator(".btn.primary", has_text="Record").last.click(); wait(lambda: ev("recOn()")); idle(); time.sleep(0.5)
        s = since(t, 31); green, blue = colour(t, (0, 255, 0)), colour(t, (0, 0, 255))
        check("a video: 0, then 255, then 0", [v for _, v in s] == [0, 255, 0], s)
        on, off = (s[1][0], s[2][0]) if len(s) == 3 else (0, 0)
        check("0 goes out for a moment first, so the rise is seen", on - s[0][0] > 0.5, on - s[0][0])
        check("it goes on as the video starts (green comes a second later)", abs(green[0] - on - 1) < 0.25, green[0] - on)
        check("and off as it ends, its last picture sent", abs(off - on - 3) < 0.3 and off - blue[0] > 0.8, (off - on, off - blue[0]))
        n = node.count(on, off); check("it is sent all along", sum(1 for e in node.log if on <= e[0] < off and e[2] == 31) > 80)
        time.sleep(2.2); t = time.time(); time.sleep(0.5); check("a while after it, nothing more goes out", not since(t, 31))
        # start early, another value and channel
        ev("ui.recTrig = { ...ui.recTrig, uni: 7, ch: 512, val: 200, lead: 0.8 }"); t = time.time(); rec("early"); wait(lambda: ev("recOn()")); idle(); time.sleep(0.3)
        s = since(t, 7, 512); g = colour(t, (0, 255, 0))
        check("another universe, channel and value", [v for _, v in s] == [0, 200, 0], s)
        check("Start early: on 0.8 s before the video plays", len(s) == 3 and abs(g[0] - s[1][0] - 1.8) < 0.3, g[0] - s[1][0])
        # live, and Stop; then stopped while it gets ready
        ev("ui.recTrig = { on: true }"); t = time.time(); ev("void recordLive({ name: 'live', fps: 40, dir: '' })"); wait(lambda: 255 in vals(t, 31)); time.sleep(0.6); t1 = time.time(); pg.click("#btnRec"); idle()
        s = since(t, 31); check("Live: on until Stop", wait(lambda: vals(t, 31) == [0, 255, 0], 2) and since(t, 31)[2][0] - t1 < 0.5, vals(t, 31))
        t = time.time(); rec("no"); time.sleep(0.3); ev("recStop()"); idle(); time.sleep(1)
        check("stopped while getting ready: never on", vals(t, 31) == [0] and not ev("recOn()"), vals(t, 31))
        # in the lights' own universe
        ev("ui.recTrig = { on: true, uni: 0, ch: 1 }")
        check("a channel with pixels is refused", "uses the trigger" in ev("trigRefused()"))
        ev("ui.recTrig = { on: true, uni: 0, ch: 400 }"); t = time.time(); rec("same"); wait(lambda: ev("recOn()")); idle(); time.sleep(0.3)
        with node.lock: mid = [e[4] for e in node.log if e[0] > t and e[2] == 0]
        check("in the lights' universe: in their own frames, never taking turns", ev("trigRefused()") == "" and vals(t, 0, 400) == [0, 255, 0] and all(sum(d[:12]) for d in mid), vals(t, 0, 400))
        # sACN
        ev("ui.recTrig = { on: true, proto: 'sacn', uni: 100, ch: 3 }"); t = time.time(); rec("sacn"); wait(lambda: ev("recOn()")); idle(); time.sleep(2.6)
        got = [e for e in sacn.log if e[0] > t and e[1] == 100]; seq = []
        for e in got: seq[-1:] == [e[3][2]] or seq.append(e[3][2])
        check("sACN: 0, 255, 0 on universe 100, then the stream is ended", seq == [0, 255, 0] and [bool(e[2] & 0x40) for e in got[-4:]] == [False, True, True, True], (seq, len(got)))
        # Test, from the window; the address; an address that is none; sending off
        ev("ui.recTrig = { on: true }"); pg.click("#btnRec"); t = time.time(); box.locator("text=Test").click(); check("Test: 0, a second on, 0", wait(lambda: vals(t, 31) == [0, 255, 0], 4), vals(t, 31))
        u = lambda: (box.locator("[aria-label='Trigger universe']").input_value(), ev("trigMessage().uni")); box.locator(".seg button", has_text="sACN").click(); s1 = u(); box.locator(".seg button", has_text="Art-Net").click()
        check("switched to sACN and back: the same universe, shown from 1", (s1, u()) == (("32", 31), ("31", 31)), (s1, u()))
        a = box.locator("[aria-label='Trigger address']"); a.fill("nowhere"); a.press("Tab")
        check("an address that is none is said, and Record waits", "isn’t an IP address" in box.inner_text() and box.locator(".btn.primary", has_text="Record").last.is_disabled())
        box.locator("[aria-label='Trigger address']").fill("127.0.0.1"); box.locator("[aria-label='Trigger address']").press("Tab"); check("a real one is taken", not box.locator(".btn.primary", has_text="Record").last.is_disabled())
        box.locator("text=Render").first.click(); check("Render has no trigger", "Trigger another" not in box.inner_text()); pg.keyboard.press("Escape")
        ev("setOutput(false)"); check("sending off is said", "Sending is off" in ev("trigRefused()")); ev("setOutput(true)")
        # kept; the window closed meanwhile
        pg.evaluate("ui.recTrig = { on: true, ch: 9 }; savePrefs()"); pg2 = page(ctx); check("kept on this computer", pg2.evaluate("[recTrig().on, recTrig().ch]") == [True, 9]); pg2.close()
        check("nothing of it in the project", "recTrig" not in ev("projectText()"))
        t = time.time(); ev("void recordLive({ name: 'shut', fps: 40, dir: '' })"); wait(lambda: 255 in vals(t, 31, 9)); pg.close()
        check("the window closed: 0 goes out", wait(lambda: vals(t, 31, 9) == [0, 255, 0], 4), vals(t, 31, 9))
        check("no errors", not errs, errs[:3])
finally:
    b and b.kill(); node.close(); shutil.rmtree(D, ignore_errors=True)
print("FAILED:", ", ".join(fails) or "none"); sys.exit(bool(fails))
