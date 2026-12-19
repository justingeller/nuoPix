# The perfect loop: where a look comes back to its start, on made-up frames (loopFinder) and on real effects rendered
# through the bridge, read back from the recording: the frames after its end would have been its first ones.
import os, sys, time, shutil, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from harness import CHROME_ARGS, start_bridge, app_error
import recording as R
from playwright.sync_api import sync_playwright
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8313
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
D = tempfile.mkdtemp(prefix="noupix-loop-"); os.environ["NOUPIX_RECORDINGS_DIR"] = D
FIND = """([fn, min, max]) => { const f = eval(fn), F = loopFinder(min * 40, max * 40, 80); let g, i = 0;
  while (!(g = F.add(Uint8ClampedArray.from({ length: 90 }, (_, j) => f(i / 40, j))))) i++; return [+((g.n + g.shift) / 40).toFixed(2), g.perfect, !!g.still]; }"""
SIN = "(t, P, j) => 127.5 + 127.5 * Math.sin(2 * Math.PI * t / P + j * 0.1)"
SHOW = """(() => { const p = blankProject('Loops'); p.settings.compW = 200; p.settings.compH = 50; p.settings.fade = 0;
  const isf = (id, code) => p.sources.push({ id, name: id, kind: 'isf', code });
  const turn = P => `/*{"ISFVSN":"2","INPUTS":[]}*/ void main() { float a = isf_FragNormCoord.x + TIME / ${P}; gl_FragColor = vec4(0.5 + 0.5 * cos(6.2831853 * (a + vec3(0.0, 0.33, 0.67))), 1.0); }`;
  isf('turn', turn('4.0')); isf('odd', turn('3.37'));
  isf('pulse', `/*{"ISFVSN":"2","INPUTS":[]}*/ void main() { float v = 0.5 + 0.5 * sin(6.2831853 * TIME / 2.5); gl_FragColor = vec4(v, v * 0.5, 0.0, 1.0); }`);
  isf('never', `/*{"ISFVSN":"2","INPUTS":[]}*/ float h(float n) { return fract(sin(n) * 43758.5453); } void main() { float t = TIME * 2.0, x = floor(isf_FragNormCoord.x * 20.0); gl_FragColor = vec4(vec3(mix(h(x + floor(t) * 7.1), h(x + (floor(t) + 1.0) * 7.1), fract(t))), 1.0); }`);
  const z = newZone({ name: 'All', x: 0, y: 0, w: 200, h: 50, layers: [] });
  z.scenes = p.sources.filter(s => ['turn', 'odd', 'pulse', 'never'].includes(s.id)).map(s => ({ id: 's-' + s.id, name: s.id, fade: 0, layers: [newLayer(s.id)] }));
  z.scenes.push({ id: 's-rain', name: 'rainbow', fade: 0, layers: [newLayer('b-rainbow')] }, { id: 's-still', name: 'still', fade: 0, layers: [newLayer('b-solid')] });
  z.playlists = [newPlaylist({ id: 'pl', name: 'list', steps: [newStep('s-still', 2, 0.5), newStep('s-turn', 4, 0.5)] })];
  p.zones = [z]; p.controllers = [newController({ name: 'North', ip: '127.0.0.1', startUniverse: 0 })];
  p.fixtures = [newFixture('line', { x1: 5, y1: 25, x2: 195, y2: 25, pixels: 40 })];
  return p; })()"""
jump = lambda a, b: max(abs(x - y) for x, y in zip(a, b))
errs, b = [], None
try:
    with sync_playwright() as p:
        br = p.chromium.launch(args=CHROME_ARGS); b = start_bridge(PORT)
        pg = br.new_page(viewport={"width": 1280, "height": 860}); ev = pg.evaluate
        pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if app_error(m) else None)
        pg.goto(f"http://127.0.0.1:{PORT}/"); pg.wait_for_function("window.olm && olm.bridge.connected && olm.bridge.hello")

        find = lambda fn, a, z: ev(FIND, [fn.replace("S(", f"({SIN})("), a, z])
        for name, fn, a, z, want in (
            ("a wave every 4 s", "(t, j) => S(t, 4, j)", 1, 60, 4), ("at least 5 s: the next time round", "(t, j) => S(t, 4, j)", 5, 60, 8), ("at least exactly its length", "(t, j) => S(t, 4, j)", 4, 60, 4),
            ("3.37 s, between two frames", "(t, j) => S(t, 3.37, j)", 1, 60, 3.37), ("a pulse isn't taken for done on its way down", "t => S(t, 5, 0)", 1, 60, 5), ("two patterns of 3 and 4 s", "(t, j) => S(t, j % 2 ? 3 : 4, j)", 1, 60, 12),
            ("a dot running round, sharp", "(t, j) => Math.floor(t / 2 * 30 + 1e-6) % 30 === Math.floor(j / 3) ? 255 : 0", 1, 60, 2), ("a strobe", "t => (t + 1e-6) % 1.7 < 0.1 ? 255 : 0", 1, 60, 1.7), ("very slow and dim, never called back while leaving", "(t, j) => S(t, 50, j) / 10", 1, 60, 50)):
            got = find(fn, a, z); check("found: " + name, got[1] and abs(got[0] - want) < 0.02, got)
        got = find("() => Math.random() * 255", 10, 30); check("noise: the closest, said not to be perfect", not got[1] and 10 <= got[0] <= 30, got)
        check("nothing moves: the shortest", find("() => 90", 10, 20) == [10, True, True])

        ev(f"olm.loadProject({SHOW})"); ev("project.fixtures.forEach(f => assign(f.id, project.controllers[0], 0)); computePatch(); commit()")
        ev("recallScene(project.zones[0], project.zones[0].scenes.find(s => s.name === 'still'), 0)"); time.sleep(0.4)
        bad = ev("project.sources.filter(s => s.kind === 'isf').map(s => [s.id, runtimeOf(s).error || '', s.code ? s.code.slice(0, 60) : '']).filter(x => x[1])"); check("the shaders of this test compile", not bad, bad)
        was = ev("[project.zones[0].scene, JSON.stringify(project.zones[0].layers), clockT]")
        def render(name, lo, hi, fps=40):
            ev("document.querySelectorAll('.toast').forEach(t => t.remove())")
            ev(f"void recordRender('{name}', {{ name: '{name}', fps: {fps}, find: {{ min: {lo}, max: {hi} }} }})"); t0 = time.time()
            wait(lambda: not ev("recOn()"), 90); r = R.Reader(os.path.join(D, name + R.EXT)); cs = [f[:120] for f in r.all()]
            steps = [jump(a, b) for a, b in zip(cs, cs[1:])]
            return cs, jump(cs[-1], cs[0]), steps, ev("[...document.querySelectorAll('.toast')].map(t => t.textContent).join(' | ')"), round(time.time() - t0, 1)
        for name, lo, fps, n in (("turn", 1, 40, 160), ("odd", 1, 40, 135), ("odd", 5, 20, 135), ("pulse", 1, 40, 100), ("turn", 10, 40, 480)):
            cs, seam, steps, said, took = render(name, lo, 60, fps)
            check(f"{name}, at least {lo} s at {fps} a second: the right length, its last frame one step before its first", len(cs) == n and seam <= max(steps) + 1 and seam >= min(steps), (len(cs), seam, max(steps), took))
            check("  and it says so", "perfect loop" in said, said)
        cs, seam, steps, said, took = render("odd", 1, 60)   # evenly all the way round: the step over the end is like every other
        check("3.37 s: every step alike, the one over its end too", max(steps) - min(steps) <= 4 and abs(seam - max(steps)) <= 3, (min(steps), max(steps), seam))
        cs, seam, steps, said, took = render("rainbow", 2, 120)
        check("a built-in effect", "perfect loop" in said and seam <= max(steps) + 1, (len(cs), seam, max(steps), said, took))
        cs, seam, steps, said, took = render("never", 3, 10)
        check("one that never repeats: faded over its end, and told", seam <= max(steps) + 3 and 120 <= len(cs) <= 400 and "never came back" in said, (len(cs), seam, max(steps), said))
        cs, seam, steps, said, took = render("still", 2, 5); check("one that doesn't move: the shortest", len(cs) == 80 and seam == 0 and "Nothing in it moved" in said, (len(cs), said))
        cs, seam, steps, said, took = render("list", 2, 60)
        check("a playlist: all of it round to its first step, fades and all", len(cs) == 480, (len(cs), seam, max(steps), said))
        check("  with no jump", seam <= max(steps) + 1 and "perfect loop" in said, (seam, max(steps)))
        check("then the zone plays what it did, the clock not behind", ev("[project.zones[0].scene, JSON.stringify(project.zones[0].layers)]") == was[:2] and ev("clockT") > was[2])

        # the window
        pg.click("#btnRec"); pg.click(".recmodal >> text=Render"); t = pg.inner_text(".recmodal")
        check("the Record window: the loop is found unless a length is set", "Find the perfect loop" in t and pg.locator(".recmodal [aria-label='At least, in seconds']").count() == 1 and pg.locator(".recmodal [aria-label='Length in seconds']").count() == 0, t)
        if os.environ.get("SHOTS"): pg.screenshot(path=os.path.join(os.environ["SHOTS"], "loop.png"))
        pg.click(".recmodal >> text=Set the length"); check("Set the length: as before", pg.locator(".recmodal [aria-label='Length in seconds']").count() == 1 and pg.locator(".recmodal [aria-label='Loop blend in seconds']").count() == 1)
        pg.click(".recmodal >> text=Find the perfect loop"); pg.select_option(".recmodal [aria-label=Scene]", "turn"); pg.fill(".recmodal [aria-label='At least, in seconds']", "6"); pg.fill(".recmodal [aria-label=Name]", "From the window")
        pg.click(".recmodal footer .primary"); wait(lambda: ev("rec.sent || !recOn()"), 60); wait(lambda: not ev("recOn()"), 60)
        check("recorded from the window: 8 s, the first time round after 6", R.Reader(os.path.join(D, "From the window.npxrec")).frames == 320)
        ev("void recordRender('never', { name: 'stopped', fps: 40, find: { min: 3000, max: 3600 } })"); time.sleep(0.8); t = pg.inner_text("#btnRec"); pg.click("#btnRec")
        check("stopped while it looks: nothing recorded, everything as it was", "finding the loop" in t.lower() and wait(lambda: not ev("recOn()"), 5) and not os.path.exists(os.path.join(D, "stopped.npxrec")) and ev("project.zones[0].scene") == was[0], t)
        n = ev("frameIndex"); time.sleep(0.5); check("and the lights go on", ev("frameIndex") > n + 8)
        br.close()
    check("no errors in the page", not errs, errs[:5])
finally:
    if b: b.terminate()
    shutil.rmtree(D, ignore_errors=True)
print("FAILED: " + (str(fails) if fails else "none"))
