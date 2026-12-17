# Fixture Colors: a colour of its own for each fixture or group, as a lighting console gives them. The built-in (a lit
# thumbnail), nothing coloured at first (see-through, the fixtures dark), a colour picked in a fixture's row lighting
# that fixture alone, by groups (a group's fixtures alike), the fixtures selected on the stage coloured at once with the
# Content tab staying open, a colour picked for a fixture with none going to 100% (Alpha set by hand kept), a see-through
# colour showing the layer below, the background and its alpha slider (layers stacking), a scene's snapshot as bands of its colours, Clear all, scenes keeping the look, undo, files.
import os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import CHROME_ARGS, start_bridge, app_error
from playwright.sync_api import sync_playwright
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8278
fails = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("  " + " ".join(str(detail).split())[:300] if detail != "" else ""), flush=True); ok or fails.append(name)

bridge = start_bridge(PORT)
try:
  with sync_playwright() as pw:
    br = pw.chromium.launch(args=CHROME_ARGS); pg = br.new_page(viewport={"width": 1440, "height": 950})
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if app_error(m) else None)
    pg.goto(f"http://127.0.0.1:{PORT}/"); pg.wait_for_function("window.olm && olm.bridge.connected")
    ev = pg.evaluate
    time.sleep(0.3)

    s = ev("(() => { const s = srcById('b-fxcolors'); return s && [s.kind, s.name, srcFacets(s).type]; })()")
    check("Fixture Colors is a built-in source, among the generators", s == ["fxcolor", "Fixture Colors", "generator"], s)
    ev("drawThumb(srcById('b-fxcolors'), true)"); time.sleep(0.3)
    lit = ev("(() => { const c = thumbs.get('b-fxcolors'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0; for (let i = 0; i < d.length; i += 4) if (d[i] + d[i + 1] + d[i + 2] > 120) n++; return n; })()")
    check("its thumbnail shows four colours", lit > 100, lit)

    # one zone over the whole canvas, playing Fixture Colors alone
    ev("""(() => { olm.loadProject(demoProject()); const s = olm.project.settings, z = olm.project.zones[0]; olm.project.zones = [z];
      Object.assign(z, { x: 0, y: 0, w: s.compW, h: s.compH, opacity: 1 }); z.layers = [newLayer('b-fxcolors')]; z.scene = null; ui.zone = z.id; ui.layer = z.layers[0].id;
      ui.rightTab = 'content'; ui.sel = new Set(); commit(); renderAll(); })()""")
    time.sleep(0.6)
    col = lambda name: ev(f"(() => {{ const f = olm.project.fixtures.find(f => f.name === {json.dumps(name)}); return [0, 1, 2].map(k => Math.max(...Array.from({{ length: f._n }}, (_, i) => f._col[3 * i + k]))); }})()")
    allDark = lambda: ev("olm.project.fixtures.every(f => f._col.every(v => v < 5))")
    check("nothing coloured at first: every fixture dark", allDark())
    sec = pg.locator("#rightBody .sec", has_text="Color by")
    nfx = ev("olm.project.fixtures.length")
    check("the Content tab: Color by Fixtures or Groups, and a colour row for each fixture", sec.count() == 1 and sec.locator(".fclist .cswatch").count() == nfx, (sec.count(), sec.locator(".fclist .cswatch").count(), nfx))

    def pick(swatch, hexv):
        swatch.click(); time.sleep(0.25)
        inp = pg.locator(".cpop input[aria-label='Hex colour']")
        inp.fill(hexv); inp.press("Enter"); time.sleep(0.2)
        pg.keyboard.press("Escape"); time.sleep(0.3)
    h0 = ev("hist.idx")
    pick(sec.locator(".fclist .row", has_text="Strip 2").locator(".cswatch"), "#ff0000")
    c2, c1 = col("Strip 2"), col("Strip 1")
    check("a colour picked in Strip 2's row lights Strip 2 alone, in that colour", c2[0] > 240 and c2[1] < 10 and c2[2] < 10 and max(c1) < 5, (c2, c1))
    check("…one step of undo", ev("hist.idx") > h0)
    ev("undo()"); time.sleep(0.4)
    check("undo takes it back", max(col("Strip 2")) < 5)
    ev("redo()"); time.sleep(0.4)
    # a fixture with no colour (see-through): a colour picked on the wheel is solid at once, Alpha set by hand stays
    sec.locator(".fclist .row", has_text="Strip 3").locator(".cswatch").click(); time.sleep(0.25)
    a0 = pg.locator(".cpop input[type=number][aria-label='Alpha']").input_value()
    if pg.locator(".cpop .cpwheel").count() == 0: pg.locator(".cpop .seg button", has_text="Wheel").click(); time.sleep(0.2)
    wb = pg.locator(".cpop .cpwheel").bounding_box()
    pg.mouse.click(wb["x"] + wb["width"] * 0.5, wb["y"] + wb["height"] * 0.1); time.sleep(0.2)
    a1 = pg.locator(".cpop input[type=number][aria-label='Alpha']").input_value()
    st = ev("(() => { const z = olm.project.zones[0], f = olm.project.fixtures.find(f => f.name === 'Strip 3'); return z.layers[0].params['b-fxcolors'].colors[f.id]; })()")
    check("a colour picked for a fixture with none goes to 100% (the picker's Alpha too)", a0 == "0" and a1 == "100" and st and st[3] == 1 and max(col("Strip 3")) > 200, (a0, a1, st, col("Strip 3")))
    al = pg.locator(".cpop input[type=number][aria-label='Alpha']"); al.fill("40"); al.press("Enter"); time.sleep(0.2)
    pg.mouse.click(wb["x"] + wb["width"] * 0.5, wb["y"] + wb["height"] * 0.3); time.sleep(0.2)
    st = ev("(() => { const z = olm.project.zones[0], f = olm.project.fixtures.find(f => f.name === 'Strip 3'); return z.layers[0].params['b-fxcolors'].colors[f.id]; })()")
    check("…Alpha set by hand stays as set while the colour changes", abs(st[3] - 0.4) < 0.01, st)
    pg.keyboard.press("Escape"); time.sleep(0.2)
    ev("(() => { const z = olm.project.zones[0], f = olm.project.fixtures.find(f => f.name === 'Strip 3'), p = z.layers[0].params['b-fxcolors']; p.colors = Object.assign({}, p.colors); delete p.colors[f.id]; commit(); renderRight(); })()"); time.sleep(0.3)
    sec = pg.locator("#rightBody .sec", has_text="Color by")

    # the fixtures selected on the stage, coloured at once; the Content tab stays
    ev("(() => { ui.sel = new Set(olm.project.fixtures.filter(f => /^Ring/.test(f.name)).map(f => f.id)); onSelection(); })()"); time.sleep(0.4)
    sec = pg.locator("#rightBody .sec", has_text="Color by")
    check("selecting fixtures keeps the Content tab open on Fixture Colors, with a row for them", ev("ui.rightTab") == "content" and sec.locator(".row", has_text="Selected (3)").count() == 1)
    pick(sec.locator(".row", has_text="Selected (3)").locator(".cswatch"), "#0064ff")
    rings = [col(n) for n in ("Ring 1", "Ring 2", "Ring 3")]
    check("the selected Rings all take the colour at once", all(c[2] > 240 and c[0] < 10 for c in rings) and col("Strip 2")[0] > 240, rings)

    # by groups
    ev("(() => { ui.sel = new Set(); onSelection(); })()"); time.sleep(0.2)
    sec = pg.locator("#rightBody .sec", has_text="Color by")
    sec.locator(".seg button", has_text="Groups").click(); time.sleep(0.4)
    sec = pg.locator("#rightBody .sec", has_text="Color by")
    ng = ev("olm.project.groups.length")
    check("by groups: a row for each group", sec.locator(".fclist .cswatch").count() == ng, (sec.locator(".fclist .cswatch").count(), ng))
    pick(sec.locator(".fclist .row", has_text="Strips").locator(".cswatch"), "#00ff00")
    strips = [col(f"Strip {i}") for i in range(1, 5)]
    check("…a group's colour on all its fixtures alike", all(c[1] > 240 and c[0] < 10 for c in strips), strips)
    sec.locator(".seg button", has_text="Fixtures").click(); time.sleep(0.4)
    check("back by fixtures: each fixture's own colours as they were", col("Strip 2")[0] > 240 and col("Ring 1")[2] > 240 and max(col("Strip 1")) < 5)

    # see-through: a colour with alpha shows the layer below; the background
    ev("""(() => { const z = olm.project.zones[0]; const L = newLayer('b-solid'); L.params = { 'b-solid': { color: [1, 1, 1, 1] } }; z.layers.unshift(L); commit(); })()"""); time.sleep(0.5)
    check("a fixture without a colour shows the layer below (white here)", min(col("Strip 1")) > 240, col("Strip 1"))
    ev("""(() => { const z = olm.project.zones[0], L = z.layers[1]; L.params['b-fxcolors'] = Object.assign({}, L.params['b-fxcolors'], { colors: Object.assign({}, L.params['b-fxcolors'].colors, { [olm.project.fixtures.find(f => f.name === 'Strip 3').id]: [1, 0, 0, 0.5] }) }); commit(); })()"""); time.sleep(0.5)
    c3 = col("Strip 3")
    check("a see-through colour mixes with the layer below (red at 50% over white: pink)", c3[0] > 240 and 100 < c3[1] < 210, c3)
    ev("(() => { const z = olm.project.zones[0]; z.layers[1].params['b-fxcolors'].background = [0, 0, 0, 1]; commit(); })()"); time.sleep(0.5)
    check("an opaque background hides the layer below where no fixture is coloured", max(col("Strip 1")) < 5, col("Strip 1"))
    ev("renderRight()"); time.sleep(0.3)
    def slide(v):
        r = pg.locator("#rightBody .row", has_text="Background alpha").locator("input[type=range]")
        r.evaluate(f"r => {{ r.value = {v}; r.dispatchEvent(new Event('input', {{ bubbles: true }})); r.dispatchEvent(new Event('change', {{ bubbles: true }})); }}"); time.sleep(0.5)
    slide(0.5)
    c1 = col("Strip 1")
    bga = ev("olm.project.zones[0].layers[1].params['b-fxcolors'].background")
    check("Background alpha, a slider of its own: black at 50% over white lets half the layer below through", all(100 < v < 160 for v in c1) and abs(bga[3] - 0.5) < 0.01
          and "50%" in pg.locator("#rightBody .row", has_text="Background").first.locator(".cswatch").inner_text(), (c1, bga))
    slide(0)
    check("…at 0% the layer below shows fully (layers stack)", min(col("Strip 1")) > 240, col("Strip 1"))
    ev("(() => { olm.project.zones[0].layers[1].params['b-fxcolors'].background = [0, 0, 0, 1]; commit(); })()"); time.sleep(0.3)

    # scenes keep it; files
    ev("(() => { const z = olm.project.zones[0]; z.layers = [z.layers[1]]; z.layers[0].params['b-fxcolors'].background = [0, 0, 0, 0]; storeScene(z); commit(); })()"); time.sleep(0.3)
    data = ev("serialize()")
    ev(f"olm.loadProject(hydrate(JSON.parse({json.dumps(data)})))"); time.sleep(0.6)
    check("a file keeps the colours", col("Strip 2")[0] > 240 and col("Ring 2")[2] > 240)
    # (off the scene first: a scene playing keeps what is changed live in it)
    ev("(() => { const z = olm.project.zones[0]; z.scene = null; ui.zone = z.id; ui.layer = z.layers[0].id; ui.rightTab = 'content'; commit(); renderRight(); })()"); time.sleep(0.3)
    pg.locator("#rightBody .sec", has_text="Color by").locator("button", has_text="Clear all colors").click(); time.sleep(0.5)
    check("Clear all colors: every fixture dark again", allDark())
    sc = ev("olm.project.zones[0].scenes.at(-1).id")
    ev(f"(() => {{ const z = olm.project.zones[0]; goScene(z, z.scenes.find(s => s.id === '{sc}'), true); }})()"); time.sleep(0.6)
    check("the scene stored brings the look back", col("Strip 2")[0] > 240 and col("Ring 3")[2] > 240)

    # a scene's snapshot: its colours in vertical bands, in the fixture list's order
    bands = """(async () => { const z = olm.project.zones[0], sc = z.scenes.at(-1); sceneShot(z, sc); const im = new Image(); im.src = sc.thumb; await im.decode();
      const c = document.createElement('canvas'); c.width = im.width; c.height = im.height; const g = c.getContext('2d'); g.drawImage(im, 0, 0);
      const out = []; for (let x = 0; x < c.width; x += 4) { const d = g.getImageData(x, c.height >> 1, 1, 1).data; out.push([d[0], d[1], d[2]]); } return out; })()"""
    ev("""(() => { const z = olm.project.zones[0], L = z.layers[0], f = olm.project.fixtures; L.params['b-fxcolors'] = { by: 'fixtures', colors: { [f[0].id]: [1, 0, 0, 1], [f[1].id]: [1, 1, 1, 1], [f[2].id]: [0, 0, 1, 1], [f[3].id]: [1, 0, 0, 1] } }; commit(); })()"""); time.sleep(0.3)
    px = ev(bands)
    def kind(c): return "r" if c[0] > 200 and c[1] < 60 and c[2] < 60 else "w" if min(c) > 200 else "b" if c[2] > 200 and c[0] < 60 else "?"
    seq = []
    for c in px:
        k = kind(c)
        if k != "?" and (not seq or seq[-1] != k): seq.append(k)
    check("a scene's snapshot of Fixture Colors: its colours in vertical bands, in order, each once (red, white, blue)", seq == ["r", "w", "b"], (seq, px[:3]))
    ev("""(() => { const z = olm.project.zones[0], sc = z.scenes.at(-1); const S = newLayer('b-solid'); S.params = { 'b-solid': { color: [0, 1, 0, 1] } }; sc.layers.push(JSON.parse(JSON.stringify(S))); z.layers.push(S); commit(); })()"""); time.sleep(0.4)
    px = ev(bands)
    check("…with another layer on top in the scene, the snapshot is the scene's picture as usual", not any(kind(c) in ("r", "b") for c in px), px[:3])

    ev("""(() => { const z = olm.project.zones[0]; z.layers.pop(); z.layers[0].params['b-fxcolors'].colors = {}; commit(); })()"""); time.sleep(0.4)
    check("…and with no colours set, too (no bands of nothing)", ev("fxColorShot(olm.project.zones[0], 160, 90)") is None)

    check("no errors in the page", not errs, errs[:3])
    br.close()
finally:
  bridge.terminate()
print("FAILED: " + (", ".join(fails) if fails else "none"))
