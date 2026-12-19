# The built-in effects added after 1.1.0: each compiles, has Speed from -1 (full, reverse) through 0 (still) to 1 (full),
# moves only by it, follows the Color 1 and 2 macros with its colours, shows a lit thumbnail, and has its place in
# the source list's filters. Rainbow and Plasma: their own hues as before, or between their two colours; the Rainbow's
# own colors, 1 to 5, each with its alpha over the layers below.
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import CHROME_ARGS, start_bridge, app_error
from playwright.sync_api import sync_playwright
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8208
fails = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("  " + str(detail)[:400] if detail != "" else ""), flush=True); ok or fails.append(name)
NEW = ["wash", "cascade", "orbit", "marble", "embers", "nebula", "caustics", "fireflies", "bokeh", "kaleido", "lasers", "tunnel",
       "chevrons", "lightning", "heartbeat", "ganzfeld", "infinity", "sunhaze", "tubes", "opwave", "constellation", "colorrings", "colorbars"]
GONE = ["ripples", "chromatic", "datastream", "colorfield"]

bridge = start_bridge(PORT)
try:
  with sync_playwright() as pw:
    br = pw.chromium.launch(args=CHROME_ARGS); pg = br.new_page(viewport={"width": 1440, "height": 900})
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if app_error(m) else None)
    pg.goto(f"http://127.0.0.1:{PORT}/"); pg.wait_for_function("window.olm && olm.bridge.connected"); time.sleep(0.5)
    ev = pg.evaluate
    check("all 23 are in the library", ev("ids => ids.every(id => BUILTINS.some(b => b.id === id))", NEW) and ev("BUILTINS.length") == 76, ev("BUILTINS.length"))   # (73, Paint, Fixture Colors and Color bars)

    # ---------- Radar sweep: the strong line first, its glow fading behind it (a point lights at once, then fades)
    rad = ev("""(() => { const src = srcById('b-sweep'), rt = runtimeOf(src), out = [];
      for (const s of [0.25, -0.25]) {
        const v = [];
        for (let i = 0; i < 200; i++) {
          isfTime = i * 0.02; applyParams(rt, { params: { 'b-sweep': { speed: s, tail: 0.35 } } }, src); rt.R.draw({ width: 40, height: 20 }); isfTime = null;
          const c = document.createElement('canvas'); c.width = 1; c.height = 1; c.getContext('2d').drawImage(glCanvas, 32, glCanvas.height - 14, 1, 1, 0, 0, 1, 1);
          v.push(c.getContext('2d').getImageData(0, 0, 1, 1).data[1]);
        }
        // from its brightest moment back: how many steps it took to rise, and how many it takes to fade
        const m = v.indexOf(Math.max(...v)); let up = 0, down = 0;
        for (let i = m - 1; i >= 0 && v[i] > 0.1 * v[m]; i--) up++;
        for (let i = m + 1; i < v.length && v[i] > 0.1 * v[m]; i++) down++;
        out.push([up, down]);
      }
      return out; })()""")
    check("Radar sweep: a point lights at once as the line passes, then fades over the tail, either way round",
          all(u <= 2 and d >= 8 for u, d in rad), rad)
    check("Ripples, Cruzado, Ikada and Rothco are gone", ev("ids => !ids.some(id => BUILTINS.some(b => b.id === id))", GONE))

    # ---------- each one: compiles, its speed, what moves it, its macros, its facets
    info = ev("""ids => ids.map(id => {
      const src = srcById('b-' + id), rt = runtimeOf(src), hdr = rt.hdr, e = effectRt(src), roles = macroRoles(e);
      const sp = (hdr.INPUTS || []).find(i => i.NAME === 'speed'), colors = (hdr.INPUTS || []).filter(i => i.TYPE === 'color').map(i => roles[i.NAME] || '');
      const code = sourceCode(src).split('*/')[1];
      // TIME only ever times speed: nothing moves at speed 0
      const loose = (code.match(/\\bTIME\\b(?!\\s*\\*\\s*speed)/g) || []).length;
      const f = srcFacets(src);
      return { id, error: rt.error, speed: sp ? [sp.MIN, sp.MAX] : null, isSpeed: !!e.speed && roles.speed === 'speed', colors, loose,
        facets: !!(f.mood && f.use && f.look && f.motion), named: !!src.name };
    })""", NEW)
    for o in info:
        problems = []
        if o["error"]: problems.append("error: " + o["error"][:200])
        if o["speed"] != [-1, 1]: problems.append("speed " + str(o["speed"]))
        if not o["isSpeed"]: problems.append("speed not followed by the Speed macro")
        if o["loose"]: problems.append("TIME used without speed")
        if not o["colors"] or o["colors"][0] != "color1" or (len(o["colors"]) > 1 and o["colors"][1] != "color2"): problems.append("colours " + str(o["colors"]))
        if not o["facets"]: problems.append("no mood, use, look and motion")
        check(f"{o['id']}: compiles, Speed -1..1 on the Speed macro, colours on Color 1 and 2, in the filters", not problems, "; ".join(problems))

    # ---------- through a layer: lit, still at speed 0, backwards below 0, and their thumbnails lit
    ev("""(() => { const p = blankProject('E'); p.settings.compW = 200; p.settings.compH = 100; p.settings.transition = 0;
      p.zones = [newZone({ w: 200, h: 100, layers: [newLayer('b-wash')] })];
      p.fixtures = [newFixture('matrix', { x: 5, y: 5, w: 190, h: 90, cols: 16, rows: 8 })];
      olm.loadProject(p); })()""")
    time.sleep(0.8)
    col = lambda: ev("Array.from(olm.project.fixtures[0]._col)")
    def play(id, speed):
        ev(f"(() => {{ const L = olm.project.zones[0].layers[0]; L.src = 'b-{id}'; L.params = {{ 'b-{id}': {{ speed: {speed} }} }}; }})()"); time.sleep(0.35)
    lit, still, moves, back = [], [], [], []
    for id in NEW:
        play(id, 0); a = col(); time.sleep(0.4); b = col()
        if sum(a) == 0 and sum(b) == 0: lit.append(id)
        if a != b: still.append(id)
        # a few looks over a second and a half: Lightning, for one, is dark between its flashes
        play(id, 1); c = col(); seen = False
        for _ in range(5):
            time.sleep(0.3)
            if col() != c: seen = True; break
        if not seen: moves.append(id)
    check("each one lights the fixtures", not lit, lit)
    check("each one stands still at speed 0", not still, still)
    check("and moves at full speed", not moves, moves)
    # backwards: the same picture a moment ago, played at -1, is where +1 came from
    rev = ev("""ids => ids.filter(id => {
      const src = srcById('b-' + id), rt = runtimeOf(src), read = () => { const c = document.createElement('canvas'); c.width = 40; c.height = 20;
        c.getContext('2d').drawImage(glCanvas, 0, glCanvas.height - 20, 40, 20, 0, 0, 40, 20); return c.getContext('2d').getImageData(0, 0, 40, 20).data.join(); };
      const at = (t, s) => { isfTime = t; applyParams(rt, { params: { ['b-' + id]: { speed: s } } }, src); rt.R.draw({ width: 40, height: 20 }); isfTime = null; return read(); };
      return at(2, -1) !== at(-2, 1);
    })""", NEW)
    check("reverse is the same movement backwards (speed -1 at a time is speed 1 at minus that time)", not rev, rev)
    ev("(() => { ui.srcFacets = {}; ui.srcFilter = ''; renderSrcList(); })()"); time.sleep(3)
    dark = ev("""ids => ids.filter(id => { const c = thumbOf(srcById('b-' + id)), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
      let s = 0; for (let i = 0; i < d.length; i += 4) s += d[i] + d[i + 1] + d[i + 2]; return s < c.width * c.height * 12; })""", NEW)
    check("each thumbnail shows its effect (not black)", not dark, dark)

    # ---------- Rainbow and Plasma: Colors as Rainbow (the default, as before) or Color A to B, on Color 1 and 2
    pal = ev("""['rainbow', 'plasma'].map(id => { const src = srcById('b-' + id), hdr = runtimeOf(src).hdr, e = effectRt(src), roles = macroRoles(e);
      const inp = n => (hdr.INPUTS || []).find(i => i.NAME === n) || {};
      return { id, palette: inp('palette').DEFAULT, labels: inp('palette').LABELS, a: roles.colorA, b: roles.colorB }; })""")
    check("Plasma has Colors (Rainbow by default); both have their first two colours on Color 1 and 2; the Rainbow no Colors choice",
          pal[1]["palette"] == 0 and pal[1]["labels"] == ["Rainbow", "Color A to B"] and pal[0]["palette"] is None and all(o["a"] == "color1" and o["b"] == "color2" for o in pal), pal)
    # the picture: rainbow by default; red to blue with Color A to B only reds, blues and their mixes (no green), still at speed 0
    shot = ev("""([id, P]) => { const src = srcById('b-' + id), rt = runtimeOf(src), c = document.createElement('canvas'); c.width = 64; c.height = 8;
      isfTime = 1; applyParams(rt, { params: { ['b-' + id]: Object.assign({ speed: 0 }, P) } }, src); rt.R.draw({ width: 64, height: 8 }); isfTime = null;
      c.getContext('2d').drawImage(glCanvas, 0, glCanvas.height - 8, 64, 8, 0, 0, 64, 8); return Array.from(c.getContext('2d').getImageData(0, 0, 64, 8).data); }""", ["rainbow", {}])
    greens = lambda d: max(d[i + 1] for i in range(0, len(d), 4))
    check("Rainbow by default plays every hue", greens(shot) > 200, greens(shot))
    for id in ("rainbow", "plasma"):
        d = ev("""([id, P]) => { const src = srcById('b-' + id), rt = runtimeOf(src), c = document.createElement('canvas'); c.width = 64; c.height = 8;
          isfTime = 1; applyParams(rt, { params: { ['b-' + id]: Object.assign({ speed: 0 }, P) } }, src); rt.R.draw({ width: 64, height: 8 }); isfTime = null;
          c.getContext('2d').drawImage(glCanvas, 0, glCanvas.height - 8, 64, 8, 0, 0, 64, 8); return Array.from(c.getContext('2d').getImageData(0, 0, 64, 8).data); }""",
          [id, {"palette": 1, "count": 2, "colorA": [1, 0, 0, 1], "colorB": [0, 0, 1, 1], "saturation": 1}])
        reds, blues = max(d[i] for i in range(0, len(d), 4)), max(d[i + 2] for i in range(0, len(d), 4))
        check(f"{id} with Color A to B goes between its two colours (red to blue: no green)", greens(d) < 12 and reds > 200 and blues > 200, (greens(d), reds, blues))

    # ---------- Color bars: 1 to 5 colours bar after bar, the background between them, none at full width
    bars = ev("""() => { const src = srcById('b-colorbars'), rt = runtimeOf(src), c = document.createElement('canvas'); c.width = 200; c.height = 8;
      const C = { colorA: [1, 0, 0, 1], colorB: [0, 1, 0, 1], colorC: [0, 0, 1, 1], colorD: [1, 1, 0, 1], colorE: [1, 0, 1, 1], background: [0, 1, 1, 1] };
      const at = P => { isfTime = 1; applyParams(rt, { params: { 'b-colorbars': Object.assign({ speed: 0, softness: 0, width: 0.5, density: 0.4 }, C, P) } }, src); rt.R.draw({ width: 200, height: 8 }); isfTime = null;
        const g = c.getContext('2d'); g.drawImage(glCanvas, 0, glCanvas.height - 8, 200, 8, 0, 0, 200, 8); const d = g.getImageData(0, 4, 200, 1).data, out = [];
        for (let i = 0; i < 200; i++) { const k = [0, 1, 2].map(j => d[i * 4 + j] > 127 ? 1 : 0).join(''); if (out[out.length - 1] !== k) out.push(k); } return out; };
      return [1, 2, 3, 4, 5].map(n => at({ count: n })).concat([at({ count: 5, width: 1 })], [at({ count: 5, width: 1, softness: 1 }).includes('011')]); }""")
    names = ["100", "010", "001", "110", "101"]
    def in_turn(seq, n): w = [names.index(k) for k in seq]; return set(w) == set(range(n)) and all((b - a) % n == 1 % n for a, b in zip(w, w[1:]))
    check("Color bars: 1 to 5 colours in turn, the background between every two bars", all(in_turn([k for k in bars[n - 1] if k != "011"], n) and all((a == "011") != (b == "011") for a, b in zip(bars[n - 1], bars[n - 1][1:])) for n in range(1, 6)), bars[:5])
    check("at full width the bars touch: no background, soft or not", in_turn(bars[5], 5) and not bars[6], bars[5:])
    cb = ev("(() => { const ins = controlsOf(srcById('b-colorbars')); return [ins.filter(i => i.TYPE === 'color').map(i => i.LABEL), ins.filter(i => inputShown(i, { params: { 'b-colorbars': { count: 2 } } }, srcById('b-colorbars'))).filter(i => i.TYPE === 'color').map(i => i.LABEL)]; })()")
    check("its colours and its background; with 2 colours, only those two and the background show", cb == [["Color 1", "Color 2", "Color 3", "Color 4", "Color 5", "Background"], ["Color 1", "Color 2", "Background"]], cb)
    check("a project from before it gets it", ev("hydrate(Object.assign(JSON.parse(projectText()), { sources: JSON.parse(projectText()).sources.filter(s => s.id !== 'b-colorbars') })).sources.some(s => s.id === 'b-colorbars')"))

    # ---------- Rainbow's own colors: 1 to 5, red to violet at first (the rainbow), each with its alpha over the layers below
    rb = ev("(() => { const ins = controlsOf(srcById('b-rainbow')), c = ins.find(i => i.NAME === 'count'); return [c.DEFAULT, c.VALUES, ins.filter(i => i.TYPE === 'color').map(i => i.LABEL)]; })()")
    check("Rainbow's colors: how many (1 to 5, 5 at first), Color 1 to 5", rb == [5, [1, 2, 3, 4, 5], ["Color 1", "Color 2", "Color 3", "Color 4", "Color 5"]], rb)
    solid = ev("project.sources.find(s => /solid/i.test(s.name)).id")
    pic = """async ([solid, P, under]) => { const z = project.zones[0];
      z.layers = [Object.assign(newLayer(), { src: 'b-rainbow', params: { 'b-rainbow': Object.assign({ speed: 0, palette: 1, saturation: 1 }, P) } })];
      if (under) z.layers.unshift(Object.assign(newLayer(), { src: solid, params: { [solid]: { color: [1, 1, 1, 1] } } }));
      z._fade = null; await new Promise(r => setTimeout(r, 600));
      const c = zonePicture(z, 40, 4), d = c.getContext('2d').getImageData(0, 2, 40, 1).data, out = [];
      for (let i = 0; i < 40; i++) out.push([d[i * 4], d[i * 4 + 1], d[i * 4 + 2]]); return out; }"""
    # its five colours as they start: the rainbow, as before (each pixel as the hue it stands for)
    hues = ev(pic, [solid, {}, False])
    import colorsys
    sat = [colorsys.rgb_to_hsv(*(c / 255 for c in p)) for p in hues]
    check("as it starts: the rainbow, every hue at full", all(x[1] > 0.95 and x[2] > 0.95 for x in sat) and len({round(x[0] * 6) % 6 for x in sat}) >= 5, hues[:6])
    one = ev(pic, [solid, {"count": 1, "colorA": [1, 0, 0, 1]}, False])
    check("1 color: all of it", all(p == [255, 0, 0] for p in one), one[:3])
    three = ev(pic, [solid, {"count": 3, "colorA": [1, 0, 0, 1], "colorB": [0, 1, 0, 1], "colorC": [0, 0, 1, 1]}, False])
    near = lambda c: sum(1 for p in three if all(abs(p[k] - c[k]) < 40 for k in range(3)))
    check("3 colors: each of them in turn", near([255, 0, 0]) and near([0, 255, 0]) and near([0, 0, 255]), three[:8])
    five = ev(pic, [solid, {"count": 5, "colorA": [1, 0, 0, 1], "colorB": [0, 1, 0, 1], "colorC": [0, 0, 1, 1], "colorD": [1, 1, 0, 1], "colorE": [1, 1, 1, 1]}, False])
    check("5 colors: the fifth one shows too", any(min(p) > 215 for p in five), five[:10])
    half = ev(pic, [solid, {"count": 1, "colorA": [1, 0, 0, 0.4]}, True])
    check("a color at 40% alpha over a white layer: 60% white and 40% red", all(abs(p[0] - 255) < 3 and abs(p[1] - 153) < 3 and abs(p[2] - 153) < 3 for p in half), half[:3])
    clear = ev(pic, [solid, {"count": 1, "colorA": [1, 0, 0, 0]}, True])
    check("…clear: the layer below as it is", all(p == [255, 255, 255] for p in clear), clear[:3])
    # ---------- every effect's colours: alpha over the layers below (drawn again with each colour as its alpha)
    fx = """async ([solid, id, P]) => { const z = project.zones[0];
      z.layers = [Object.assign(newLayer(), { src: solid, params: { [solid]: { color: [0, 0, 1, 1] } } }), Object.assign(newLayer(), { src: 'b-' + id, params: { ['b-' + id]: Object.assign({ speed: 0 }, P) } })];
      z._fade = null; await new Promise(r => setTimeout(r, 600));
      const c = zonePicture(z, 60, 4), d = c.getContext('2d').getImageData(0, 2, 60, 1).data, out = [];
      for (let i = 0; i < 60; i++) out.push([d[i * 4], d[i * 4 + 1], d[i * 4 + 2]]); return out; }"""
    opaque = ev(fx, [solid, "bars", {"color": [1, 0, 0, 1], "background": [0, 0, 0, 1]}])
    see = ev(fx, [solid, "bars", {"color": [1, 0, 0, 1], "background": [0, 0, 0, 0]}])
    check("Bars with its background at 100%: red bars on black, nothing of the blue layer below", any(p[0] > 200 for p in opaque) and all(p[2] < 20 for p in opaque), opaque[:8])
    check("…its background at 0%: red bars over the blue layer, no black", any(p[0] > 200 for p in see) and all(p[0] + p[2] > 200 for p in see) and any(p[2] > 200 for p in see), see[:8])
    half = ev(fx, [solid, "solid", {"color": [1, 0, 0, 0.5]}])
    check("Solid color red at 50% over blue: half and half", all(abs(p[0] - 128) < 4 and abs(p[2] - 127) < 4 for p in half), half[:3])
    # the colour picker: Alpha
    ev("""(() => { const z = project.zones[0]; z.layers = [Object.assign(newLayer(), { src: 'b-bars', params: {} })]; ui.zone = z.id; ui.layer = z.layers[0].id; ui.rightTab = 'content'; renderRight(); })()"""); time.sleep(0.3)
    pg.locator("#rightBody .cswatch").first.click(); time.sleep(0.3)
    a = pg.locator(".cpop input[type=range][aria-label=Alpha]")
    check("the colour picker has Alpha", a.count() == 1 and a.input_value() == "100")
    a.evaluate("e => { e.value = 30; e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); }"); time.sleep(0.2)
    av = ev("(() => { const L = project.zones[0].layers[0]; return L.params['b-bars'] && (L.params['b-bars'].color || L.params['b-bars'].background); })()")
    check("…its value goes to the colour's alpha", av and abs(av[3] - 0.3) < 1e-6, av)
    pg.keyboard.press("Escape")
    time.sleep(0.3)
    sw = ev("""[...document.querySelectorAll('#rightBody .cswatch')].map(b => [b.querySelector('i').style.background, b.textContent])""")
    check("…the swatch in the Content tab over a checkerboard, its alpha beside the hex", any("conic" in x[0] and x[1].endswith("30%") for x in sw), sw)

    # the Content tab shows as many colours as it uses
    shown = ev("""async n => { const z = project.zones[0]; z.layers = [Object.assign(newLayer(), { src: 'b-rainbow', params: { 'b-rainbow': { count: n } } })];
      ui.zone = z.id; ui.layer = z.layers[0].id; ui.rightTab = 'content'; showRight(true); renderRight(); await new Promise(r => setTimeout(r, 300));
      return [...document.querySelectorAll('#rightBody .row .lbl')].map(e => e.textContent).filter(t => /^Color \\d$/.test(t)); }""", 2)
    check("the Content tab shows as many colours as it uses (2)", shown == ["Color 1", "Color 2"], shown)
    sel = pg.locator("#rightBody select[aria-label='Colors']")
    sel.select_option("4"); time.sleep(0.3)
    shown = ev("[...document.querySelectorAll('#rightBody .row .lbl')].map(e => e.textContent).filter(t => /^Color \\d$/.test(t))")
    check("…4 chosen: four, at once", shown == ["Color 1", "Color 2", "Color 3", "Color 4"], shown)
    # files from before: Color A to B its two colours; Rainbow the rainbow (colours set meanwhile showed nothing then)
    old = ev("""(() => { const p = JSON.parse(serialize()), z = p.zones[0];
      z.layers = [{ src: 'b-rainbow', params: { 'b-rainbow': { palette: 1, colorA: [1, 0, 0, 1], colorB: [0, 0, 1, 1] } } }, { src: 'b-rainbow', params: { 'b-rainbow': { palette: 0, colorA: [0, 1, 0, 1] } } }];
      return hydrate(p).zones[0].layers.map(L => L.params['b-rainbow']); })()""")
    check("files from before: Color A to B as its 2 colours, Rainbow as the rainbow", old[0] == {"colorA": [1, 0, 0, 1], "colorB": [0, 0, 1, 1], "count": 2} and old[1] == {}, old)
    # ---------- full speed in the interface: three times what the effect calls full, its clock running that much faster
    rates = ev("""async () => { const z = project.zones[0], s = srcById('b-bars'), inp = runtimeOf(s).speed;
      const rate = async v => { z.layers = [Object.assign(newLayer(), { src: s.id, params: { 'b-bars': { speed: v } } })]; z._fade = null; const L = z.layers[0];
        await new Promise(r => setTimeout(r, 400)); const k = L.id + '|' + s.id, a = speedClocks.get(k), t0 = a.tau, c0 = a.t;
        await new Promise(r => setTimeout(r, 1000)); const b = speedClocks.get(k); return (b.tau - t0) / (b.t - c0); };
      return [speedMax(inp), speedTop(inp), await rate(speedMax(inp)), await rate(speedTop(inp))]; }""")
    check("full speed in the interface is three times the effect's own, and its clock runs three times as fast", rates[1] == 3 * rates[0] and abs(rates[2] - 1) < 0.05 and abs(rates[3] - 3) < 0.1, rates)
    E_pct = ev("""(() => { const z = project.zones[0], s = srcById('b-bars'); z.layers = [Object.assign(newLayer(), { src: s.id, params: { 'b-bars': { speed: speedMax(runtimeOf(s).speed) } } })];
      ui.zone = z.id; ui.layer = z.layers[0].id; ui.rightTab = 'content'; renderRight(); const r = [...document.querySelectorAll('#rightBody .row')].find(r => /^Speed/.test(r.textContent));
      return r && r.querySelector('input[type=range]') ? +r.querySelector('input[type=range]').value : null; })()""")
    check("…a layer at the effect's old full speed shows a third of the Content tab's slider, and plays as before", E_pct is not None and abs(E_pct - 100 / 3) < 1, E_pct)
    check("no errors", not errs, errs[:3])
    br.close()
finally:
    bridge.kill()
print("FAILED:", fails or "none")
