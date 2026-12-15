# Paint: interactive content painted with light. The built-in (found as interactive, a lit thumbnail), nothing painted
# when it starts, strokes from a pad lighting the zone's fixtures in their colour (red over red stays red, never white),
# colours over each other layered as paint (the newest on top, never white, no dark ring), the brushes and the eraser, the layers below showing where nothing is painted, what is painted staying as painted,
# Clear, nothing of it in the project file; the Content tab's section (Interact, Clear, the background and its alpha); the Interact window as the Paint pad (on a wide
# window every tool in a panel beside it: the colour wheel with its swatch, name and hex following, the palette, the
# colours picked kept as Recent, a hex typed, the brushes and Erase, the size, the keys, the brush's ring under the
# mouse; narrow, the dock and its sheets; painting with the mouse, Clear held, Done); the Remote page's Interact on a
# zone playing Paint (the pad, a colour from the palette, a stroke reaching the computer), an HTTP trigger refused.
import os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import CHROME_ARGS, start_bridge, app_error
from playwright.sync_api import sync_playwright
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8276
RP = PORT + 1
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

    # ---------- the built-in
    s = ev("(() => { const s = srcById('b-paint'); return s && [s.kind, s.name, isTouchSource(s), srcTags(s).includes('interactive'), srcFacets(s).type]; })()")
    check("Paint is a built-in source, interactive, among the generators", s == ["paint", "Paint", True, True, "generator"], s)
    ev("drawThumb(srcById('b-paint'), true)"); time.sleep(0.3)
    lit = ev("(() => { const c = thumbs.get('b-paint'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0; for (let i = 0; i < d.length; i += 4) if (d[i] + d[i + 1] + d[i + 2] > 120) n++; return n; })()")
    check("its thumbnail shows a few strokes of light", lit > 100, lit)

    # ---------- a zone that plays it: nothing painted at first
    # one zone over the whole canvas, playing Paint alone
    ev("""(() => { olm.loadProject(demoProject()); const s = olm.project.settings, z = olm.project.zones[0]; olm.project.zones = [z];
      Object.assign(z, { x: 0, y: 0, w: s.compW, h: s.compH, opacity: 1 }); z.layers = [newLayer('b-paint')]; z.scene = null; ui.zone = z.id; ui.rightTab = 'content'; commit(); renderAll(); })()""")
    time.sleep(0.6)
    Z = "olm.project.zones[0]"
    zid = ev(Z + ".id")
    painted = lambda: ev(f"(() => {{ const P = paintOfZone({Z}), d = P.x.getImageData(0, 0, P.w, P.h).data; let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i] > 20) n++; return n; }})()")
    litFx = lambda: ev("(() => { let n = 0, r = 0, g = 0, b = 0; for (const f of olm.project.fixtures) for (let i = 0; i < f._n; i++) { const R = f._col[3 * i], G = f._col[3 * i + 1], B = f._col[3 * i + 2]; if (R + G + B > 60) { n++; r = Math.max(r, R); g = Math.max(g, G); b = Math.max(b, B); } } return [n, r, g, b]; })()")
    check("the zone plays Paint, and nothing is painted when it starts", ev(f"zonePaints({Z})") and painted() == 0, painted())
    check("…so its fixtures stay dark", litFx()[0] == 0, litFx())

    # ---------- strokes
    stroke = lambda b, pts, fresh=1, fid=1: ev(f"paintInput('{zid}', {json.dumps({'b': b, 'f': [[fid, fresh, pts]], 'up': [fid]})}, 'test')")
    across = [0.1 + i * 0.04 for i in range(21)]
    line = lambda y: sum(([x, y] for x in across), [])
    for k in range(5): stroke({"c": "#ff0000", "k": "glow", "s": 4}, line(0.5))
    time.sleep(0.5)
    mx = ev(f"(() => {{ const P = paintOfZone({Z}), d = P.x.getImageData(0, 0, P.w, P.h).data; let r = 0, g = 0, b = 0; for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 200) {{ r = Math.max(r, d[i]); g = Math.max(g, d[i + 1]); b = Math.max(b, d[i + 2]); }} return [r, g, b]; }})()")
    check("five red strokes over each other: still red, never white", mx[0] == 255 and mx[1] < 10 and mx[2] < 10, mx)
    f = litFx()
    check("the fixtures under the stroke light up in red", f[0] > 10 and f[1] > 150 and f[2] < 40 and f[3] < 40, f)
    # colours over each other layer up as paint does: the newest on top, never adding up to white
    centre = f"(() => {{ const P = paintOfZone({Z}), d = P.x.getImageData(Math.round(P.w * 0.5), Math.round(P.h * 0.5), 1, 1).data; return Array.from(d); }})()"
    stroke({"c": "#00ff3c", "k": "glow", "s": 4}, line(0.5)); stroke({"c": "#0032ff", "k": "glow", "s": 4}, line(0.5)); time.sleep(0.3)
    c = ev(centre)
    check("red, then green, then blue over it: blue on top (layered, not white)", c[2] > 230 and c[0] < 30 and c[1] < 80 and c[3] > 240, c)
    edge = ev(f"(() => {{ const P = paintOfZone({Z}), x = Math.round(P.w * 0.5); let lo = 999; for (let y = Math.round(P.h * 0.3); y < P.h * 0.7; y++) {{ const d = P.x.getImageData(x, y, 1, 1).data; if (d[3] > 200) lo = Math.min(lo, d[0] + d[1] + d[2]); }} return lo; }})()")
    check("…its soft edge over red blends into it, no dark ring (red + blue stays as bright as either)", edge > 230, edge)
    stroke({"c": "#ff0000", "k": "glow", "s": 4}, line(0.5)); time.sleep(0.3)
    n0 = painted()
    stroke({"c": "#00e1ff", "k": "neon", "s": 2}, line(0.2))
    stroke({"c": "rainbow", "k": "smoke", "s": 3}, line(0.8))
    time.sleep(0.6)
    check("Neon and Smoke paint too", painted() > n0, (n0, painted()))
    n1 = painted()
    stroke({"c": "#ffffff", "k": "glow", "s": 5, "e": 1}, line(0.5))
    check("the eraser wipes what it goes over", painted() < n1 - 500, (n1, painted()))
    # the layers below show through where nothing is painted
    ev(f"(() => {{ const z = {Z}; z.layers = [newLayer('b-rainbow'), newLayer('b-paint')]; commit(); }})()"); time.sleep(0.4)
    a = ev(f"(() => {{ renderSource(srcById('b-paint'), {{ params: {{}} }}, 64, 40, {Z}); const d = mctx.getImageData(0, mediaCanvas.height - 40, 64, 40).data; let clear = 0; for (let i = 3; i < d.length; i += 4) if (d[i] === 0) clear++; return clear; }})()")
    check("where nothing is painted it is see-through, so the layers below show", a > 500, a)
    ev(f"(() => {{ const z = {Z}; z.layers = [newLayer('b-paint')]; commit(); }})()")

    # ---------- what is painted stays; Clear
    ev(f"paintInput('{zid}', {{ clear: 1 }})")
    check("Clear wipes it all", painted() == 0)
    stroke({"c": "#00ff3c", "k": "glow", "s": 4}, line(0.5)); time.sleep(1.5)
    n2 = painted()
    check("what is painted stays as painted", n2 > 1000 and abs(painted() - n2) < 50, (n2, painted()))
    check("no Motion any more", ev("typeof PAINT_LIVES === 'undefined' && typeof paintLife === 'undefined'"))
    check("none of it is saved in the project", "paint" not in json.dumps([L for z in json.loads(ev("serialize()"))["zones"] for L in z["layers"] if L.get("src") != "b-paint"]) and '"life"' not in ev("serialize()"))
    ev(f"paintInput('{zid}', {{ clear: 1 }})")

    # ---------- the Content tab
    ev("(() => { ui.rightTab = 'content'; renderRight(); })()"); time.sleep(0.3)
    sec = pg.locator("#rightBody .sec", has_text="Paint with light")
    check("the Content tab: Paint's Interact and Clear, no Motion", sec.count() == 1 and sec.locator("button", has_text="Interact").count() == 1 and sec.locator("button", has_text="Clear").count() == 1
          and sec.locator(".row", has_text="Motion").count() == 0)
    # the layer's live preview in the Content tab follows the painting: lit by a stroke, dark again once cleared
    pvLit = lambda: ev("(() => { const c = document.querySelector('#rightBody canvas.lpreview'); if (!c) return -1; const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0; for (let i = 0; i < d.length; i += 4) if (d[i] + d[i + 1] + d[i + 2] > 120) n++; return n; })()")
    stroke({"c": "#ff0000", "k": "glow", "s": 4}, line(0.5)); time.sleep(0.5)
    a = pvLit()
    ev(f"paintInput('{zid}', {{ clear: 1 }})"); time.sleep(0.5)
    check("the Content tab's preview shows a stroke, and goes dark when the painting is cleared", a > 20 and pvLit() == 0, (a, pvLit()))

    # the background under the strokes: in the Content tab (its colour and alpha), never on the pad
    ev(f"""(() => {{ const z = {Z}, S = newLayer('b-solid'); S.params = {{ 'b-solid': {{ color: [1, 1, 1, 1] }} }}; z.layers = [S, newLayer('b-paint')]; ui.layer = z.layers[1].id; commit(); renderRight(); }})()"""); time.sleep(0.5)
    white = lambda: ev("(() => { let m = 255; for (const f of olm.project.fixtures) for (let i = 0; i < f._n * 3; i++) m = Math.min(m, f._col[i]); return m; })()")
    check("the background is see-through at first: the layer below (white) shows", white() > 240, white())
    pg.locator("#rightBody .row", has_text="Background").first.locator(".cswatch").click(); time.sleep(0.25)
    hx = pg.locator(".cpop input[aria-label='Hex colour']"); hx.fill("#000001"); hx.press("Enter"); pg.keyboard.press("Escape"); time.sleep(0.5)
    bgp = ev(f"{Z}.layers[1].params['b-paint'].background")
    check("a background colour picked in the Content tab is solid: it hides the layer below", bgp and bgp[3] == 1 and max(bgp[:3]) < 0.01 and litFx()[0] == 0, (bgp, litFx()))
    def slide(v):
        r = pg.locator("#rightBody .row", has_text="Background alpha").locator("input[type=range]")
        r.evaluate(f"r => {{ r.value = {v}; r.dispatchEvent(new Event('input', {{ bubbles: true }})); r.dispatchEvent(new Event('change', {{ bubbles: true }})); }}"); time.sleep(0.5)
    slide(0.5)
    g = ev("(() => { let lo = 255, hi = 0; for (const f of olm.project.fixtures) for (let i = 0; i < f._n * 3; i++) { lo = Math.min(lo, f._col[i]); hi = Math.max(hi, f._col[i]); } return [lo, hi]; })()")
    check("…its alpha at 50%: half the layer below shows (layers stack)", 100 < g[0] and g[1] < 160, g)
    stroke({"c": "#ff0000", "k": "glow", "s": 4}, line(0.5)); time.sleep(0.4)
    check("…and the strokes light over it", litFx()[1] > 240, litFx())
    ev(f"paintInput('{zid}', {{ clear: 1 }})")
    check("the background is the layer's, saved with it (the painting isn't)", '"background"' in ev("serialize()"))
    ev(f"""(() => {{ const z = {Z}; z.layers = [newLayer('b-paint')]; ui.layer = z.layers[0].id; commit(); renderRight(); }})()"""); time.sleep(0.3)

    # ---------- the Interact window: the Paint pad
    with pg.expect_popup() as pi: pg.locator("#rightBody .sec button", has_text="Interact").click()
    win = pi.value; time.sleep(0.8)
    win.set_viewport_size({"width": 1200, "height": 800}); time.sleep(0.4)
    side = win.locator(".ppad .pp-side")
    check("a wide window: every tool in a panel beside the pad, no dock", side.is_visible() and not win.locator(".pp-dock").is_visible() and win.locator(".pp-top .pp-tb", has_text="Done").count() == 1 and win.locator(".pp-clear").count() == 1)
    check("no background on the pad: that is the Content tab's", side.locator("text=Background").count() == 0 and win.locator(".ppad").inner_text().lower().count("background") == 0)
    check("…Color with the wheel, a palette of 18 and Recent; the brushes with Erase; the size",
          side.locator(".pp-wheel").is_visible() and side.locator(".pp-pal:not(.pp-rec) .pp-sw").count() == 18 and side.locator(".pp-rec").count() == 1
          and [t.strip().upper() for t in side.locator(".pp-tiles .pp-tile").all_inner_texts()] == ["GLOW", "NEON", "SMOKE", "ERASE"] and side.locator("input[type=range]").count() == 1,
          side.locator(".pp-tiles .pp-tile").all_inner_texts())
    check("…nothing painted on it at first", painted() == 0)
    wb = side.locator(".pp-wheel").bounding_box()
    win.mouse.move(wb["x"] + wb["width"] * 0.5, wb["y"] + wb["height"] * 0.985); win.mouse.down(); time.sleep(0.1)
    mid = (side.locator(".pp-hexin").input_value(), side.locator(".pp-now").evaluate("e => getComputedStyle(e).backgroundColor"))
    win.mouse.move(wb["x"] + wb["width"] * 0.985, wb["y"] + wb["height"] * 0.5); time.sleep(0.1)
    hexv, now = side.locator(".pp-hexin").input_value(), side.locator(".pp-now").evaluate("e => getComputedStyle(e).backgroundColor")
    check("the colour wheel: its right edge is red, and the swatch and hex follow the finger as it moves", hexv.lower().startswith("#ff") and int(hexv[3:5], 16) < 40 and int(hexv[5:7], 16) < 40
          and now.startswith("rgb(255, ") and mid[0] != hexv and mid[1] != now, (mid, hexv, now))
    check("…and the dock's colour too (shown on a narrow window)", win.locator(".pp-cdot").evaluate("e => getComputedStyle(e).backgroundColor") == now)
    win.mouse.up(); time.sleep(0.1)
    check("let go, it is kept as a Recent colour", side.locator(".pp-rec .pp-sw").count() == 1 and side.locator(".pp-rec .pp-sw.on").count() == 1)
    side.locator(".pp-pal .pp-sw[data-c='#0032ff']").first.click(); time.sleep(0.1)
    check("a palette colour: picked, named, marked", side.locator(".pp-cname").inner_text().upper() == "BLUE" and side.locator(".pp-hexin").input_value() == "#0032FF"
          and side.locator(".pp-pal .pp-sw[data-c='#0032ff'].on").count() == 1 and side.locator(".pp-rec .pp-sw.on").count() == 0)
    side.locator(".pp-hexin").fill("ff0000"); side.locator(".pp-hexin").press("Enter"); time.sleep(0.1)
    check("a hex typed is the colour (Red), and kept as Recent", side.locator(".pp-cname").inner_text().upper() == "RED" and side.locator(".pp-rec .pp-sw").count() == 2)
    ab = win.locator(".pp-area").bounding_box()
    win.mouse.move(ab["x"] + ab["width"] * 0.25, ab["y"] + ab["height"] * 0.5); win.mouse.down()
    for k in range(20): win.mouse.move(ab["x"] + ab["width"] * (0.25 + k * 0.02), ab["y"] + ab["height"] * 0.5); time.sleep(0.02)
    win.mouse.up(); time.sleep(0.4)
    mx = ev(f"(() => {{ const P = paintOfZone({Z}), d = P.x.getImageData(0, 0, P.w, P.h).data; let r = 0, g = 0; for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 200) {{ r = Math.max(r, d[i]); g = Math.max(g, d[i + 1]); }} return [r, g]; }})()")
    check("dragging the mouse on it paints the zone, in the colour picked", painted() > 300 and mx[0] > 200 and mx[1] < 60, (painted(), mx))
    shown = win.evaluate("(() => { const c = document.querySelector('.pp-area canvas'); const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0; for (let i = 0; i < d.length; i += 4) if (d[i] > 150 && d[i + 1] < 80) n++; return n; })()")
    check("…and the pad shows the painting", shown > 100, shown)
    win.mouse.move(ab["x"] + ab["width"] * 0.5, ab["y"] + ab["height"] * 0.85); time.sleep(0.2)
    ring = win.evaluate(f"(() => {{ const c = document.querySelector('.pp-area canvas'), r = c.getBoundingClientRect(), k = c.width / r.width, x = Math.round(({ab['width']} * 0.5) * k), y = Math.round(({ab['height']} * 0.85) * k); const d = c.getContext('2d').getImageData(x - 80, y - 80, 160, 160).data; let n = 0; for (let i = 0; i < d.length; i += 4) if (d[i] > 60) n++; return n; }})()")
    check("the mouse over the pad shows the brush's size as a ring", ring > 20, ring)
    win.keyboard.press("2"); win.keyboard.press("]"); time.sleep(0.1)
    check("keys: 2 picks Neon, ] a larger size", side.locator(".pp-tile[data-k=neon].on").count() == 1 and side.locator("input[type=range]").input_value() == "4")
    win.keyboard.press("e"); time.sleep(0.1)
    check("E: Erase on (its tile lit, the brushes not)", "on" in (side.locator(".pp-erase").get_attribute("class") or "") and side.locator(".pp-tile[data-k].on").count() == 0)
    side.locator(".pp-erase").click(); time.sleep(0.1)
    check("…its tile turns it off again", "on" not in (side.locator(".pp-erase").get_attribute("class") or ""))
    # narrow: the dock and its sheets
    win.set_viewport_size({"width": 520, "height": 760}); time.sleep(0.4)
    dock = win.locator(".ppad .pp-dock .pp-db")
    check("a narrow window: the dock (Color, Brush, Size, Erase), no panel", [t.strip().upper() for t in dock.all_inner_texts()] == ["COLOR", "BRUSH", "SIZE", "ERASE"] and not side.is_visible(), dock.all_inner_texts())
    win.locator(".pp-db[data-k=color]").click(); time.sleep(0.3)
    sh = win.locator(".pp-sheet.on")
    check("Color opens a sheet with the same picker, on the colour in use", sh.locator(".pp-wheel").is_visible() and sh.locator(".pp-hexin").input_value() == "#FF0000" and sh.locator(".pp-rec .pp-sw").count() == 2)
    ab = win.locator(".pp-area").bounding_box()
    win.mouse.click(ab["x"] + 20, ab["y"] + 20); time.sleep(0.3)   # a tap on the pad closes the sheet
    check("a tap on the pad closes the sheet", win.locator(".pp-sheet.on").count() == 0)
    # the zone switched to another interactive content while the window is open: the window follows, and back
    ev(f"(() => {{ const z = {Z}; z._was = z.layers; z.layers = [newLayer('b-touchblobs')]; commit(); }})()")
    try: win.wait_for_selector(".tpad", timeout=3000); ok = win.locator(".ppad").count() == 0
    except Exception: ok = False
    check("the zone switched to Touch Blobs: the Interact window becomes its plain pad", ok)
    ev(f"(() => {{ const z = {Z}; z.layers = z._was; delete z._was; commit(); }})()")
    try: win.wait_for_selector(".ppad", timeout=3000); ok = win.locator(".tpad").count() == 0
    except Exception: ok = False
    check("…and back to Paint: the Paint pad again", ok)
    cb = win.locator(".pp-clear").bounding_box()
    win.mouse.move(cb["x"] + cb["width"] / 2, cb["y"] + cb["height"] / 2); win.mouse.down(); time.sleep(0.15); win.mouse.up(); time.sleep(0.2)
    check("a short press on Clear wipes nothing (it says to hold)", painted() > 300 and "Hold" in win.locator(".pp-hint").inner_text())
    win.mouse.down(); time.sleep(0.8); win.mouse.up(); time.sleep(0.2)
    check("held half a second, Clear wipes it", painted() == 0)
    win.locator(".pp-db[data-k=erase]").click(); time.sleep(0.1)
    check("Erase is a switch, lit while on", "on" in (win.locator(".pp-db[data-k=erase]").get_attribute("class") or ""))
    win.locator(".pp-top .pp-tb", has_text="Done").click(); time.sleep(0.5)
    check("Done closes the window", win.is_closed())

    # ---------- the Remote page
    ev(f"(() => {{ remote.cfg = {{ on: true, port: {RP}, password: 'x' }}; remoteConfigure(); }})()")
    pg.wait_for_function("remote.status && remote.status.on", timeout=8000)
    st = ev("remoteState().zones.map(z => [z.id, z.touch, z.paint])")
    mine = [x for x in st if x[0] == zid][0]
    check("the phones are told the zone plays Paint, with its shape", mine[1] and mine[2] and mine[2]["aspect"] > 0 and "life" not in mine[2], mine)
    ph = br.new_page(viewport={"width": 390, "height": 800}, has_touch=True)
    ph.on("pageerror", lambda e: errs.append("phone: " + str(e)))
    ph.goto(f"http://127.0.0.1:{RP}/remote")
    ph.wait_for_function("document.querySelectorAll('.zone').length > 0", timeout=10000); time.sleep(0.4)
    card = ph.locator(f".zone[data-id='{zid}']")
    card.locator(".tint").click(); time.sleep(0.6)
    check("Interact on the phone opens the Paint pad, with its dock", ph.locator(".ppad .pp-dock").is_visible() and not ph.locator(".pp-side").is_visible() and ph.locator(".tpadr").count() == 0)
    ph.locator(".pp-db[data-k=color]").click(); time.sleep(0.3)
    ph.locator(".pp-sheet .pp-sw[data-c='#0032ff']").click(); time.sleep(0.2)
    check("…a colour from its palette: the dock's colour follows", ph.locator(".pp-cdot").evaluate("e => getComputedStyle(e).backgroundColor") == "rgb(0, 50, 255)")
    ph.locator(".pp-db[data-k=color]").click(); time.sleep(0.3)
    # the zone reshaped while the phone's pad is open: the pad again, in the zone's new shape
    ph.evaluate("document.querySelector('.ppad').dataset.old = '1'")
    ev(f"(() => {{ const z = {Z}; z._w = z.w; z.w = z.w / 2; markGeom(); commit(); remoteChanged(); }})()")
    try: ph.wait_for_function("document.querySelector('.ppad') && !document.querySelector('.ppad').dataset.old", timeout=4000); ok = True
    except Exception: ok = False
    check("the zone reshaped: the phone's Paint pad drawn again in its new shape", ok)
    ev(f"(() => {{ const z = {Z}; z.w = z._w; delete z._w; markGeom(); commit(); remoteChanged(); }})()")
    try: ph.wait_for_function("document.querySelector('.ppad') && document.querySelector('.ppad .pp-dock')", timeout=4000)
    except Exception: pass
    time.sleep(0.5)
    ab = ph.locator(".pp-area").bounding_box()
    ph.mouse.move(ab["x"] + ab["width"] * 0.2, ab["y"] + ab["height"] * 0.5); ph.mouse.down()
    for k in range(20): ph.mouse.move(ab["x"] + ab["width"] * (0.2 + k * 0.03), ab["y"] + ab["height"] * 0.5); time.sleep(0.03)
    ph.mouse.up()
    ok = True
    try: pg.wait_for_function(f"(() => {{ const P = paintOfZone(olm.project.zones[0]), d = P.x.getImageData(0, 0, P.w, P.h).data; let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i] > 20) n++; return n > 300; }})()", timeout=4000)
    except Exception: ok = False
    check("a stroke on the phone paints the zone on the computer", ok, painted())
    local = ph.evaluate("(() => { const c = document.querySelector('.pp-area canvas'); const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0; for (let i = 0; i < d.length; i += 4) if (d[i + 2] > 150) n++; return n; })()")
    check("…and shows on the phone's pad as it is drawn", local > 100, local)
    r = ev(f"(() => {{ paintInput('{zid}', {{ clear: 1 }}); remoteFromDevice('c9', 'http', {{ op: 'paint', zone: '{zid}', f: [[1, 1, [0.5, 0.5, 0.6, 0.5]]] }}); const P = paintOfZone(olm.project.zones[0]), d = P.x.getImageData(0, 0, P.w, P.h).data; let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i] > 20) n++; return n; }})()")
    check("an HTTP trigger can't paint", r == 0, r)
    ph.locator(".pp-top .pp-tb", has_text="Done").click(); time.sleep(0.3)
    check("Done closes the phone's pad", ph.locator(".ppad").count() == 0)
    ev("(() => { remote.cfg.on = false; remoteConfigure(); })()")

    check("no errors in the page", not errs, errs[:3])
    br.close()
finally:
  bridge.terminate()
print("FAILED: " + (", ".join(fails) if fails else "none"))
