# Keyframes on timeline clips (timeline.js, ui-timeline.js): a clip unfolds (its button, a double-click, its menu) to a
# track per control of its scene's effects animated, under its lane, its name on the left (a head with the scene's name
# folding them and + Control; a colour a band, taller with the tracks); a zone's head over its numbered lanes; fades as
# ramps on its picture, shaped from their handle's menu; keys easing in or out; the level is a line on its
# picture (keys added by a double-click there, the line between two keys dragged, the picture as bright as fades ×
# level); curves played: a number straight or eased between keys, Hold and lists stepping, colours blended, the level
# within the fades; a key added by double-click and ◆ at the playhead, dragged in time and value, its ease and value from
# its menu, Delete; several keys picked with a box or Shift and moved or deleted together; the names under the keys; the
# curve removed; keys moving with their clip, staying put when its start is trimmed, copied with it; the scene playing
# never taking what the keys move; undo, files and their repair.
import os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import start_bridge, CHROME_ARGS, app_error
from playwright.sync_api import sync_playwright
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8262
SHOT = os.environ.get("TL_KEYS_SHOT")
fails = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("  " + str(detail)[:400] if detail != "" else ""), flush=True); ok or fails.append(name)

bridge = start_bridge(PORT)
errs = []
try:
  with sync_playwright() as pw:
    br = pw.chromium.launch(args=CHROME_ARGS)
    pg = br.new_page(viewport={"width": 1500, "height": 950})
    pg.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    pg.on("console", lambda m: errs.append(m.text) if app_error(m) else None)
    pg.goto(f"http://127.0.0.1:{PORT}/"); pg.wait_for_function("window.olm && olm.bridge.connected")
    E = pg.evaluate
    E("localStorage.clear()")
    # a zone whose scene plays an effect with a number and a colour among its controls
    info = E("""(() => {
      olm.loadProject(demoProject());
      const s = project.sources.find(s => s.kind === 'isf' && controlsOf(s).some(i => i.TYPE === 'float' && !/^speed$/i.test(i.NAME)) && controlsOf(s).some(i => i.TYPE === 'color'));
      const z = project.zones[0]; z.layers = [Object.assign(newLayer(), { src: s.id })]; storeScene(z); storeScene(z);
      const T = newTimeline(); project.timelines.push(T); ui.tlId = T.id;
      T.tracks[z.id] = [newClip(z.scenes.at(-2).id, 2, 8, { fadeIn: 0, fadeOut: 0 })];
      ui.dockTab = 'timeline'; ui.dockCollapsed = false; ui.dockH = 520; ui.tlZoom = 60; ui.tlRowH = 50; ui.tlAudioFold = true; commit(); renderDock();
      const f = controlsOf(s).find(i => i.TYPE === 'float' && !/^speed$/i.test(i.NAME)), c = controlsOf(s).find(i => i.TYPE === 'color');
      return { z: z.id, src: s.id, f: f.NAME, fmin: f.MIN ?? 0, fmax: f.MAX ?? 1, col: c.NAME };
    })()""")
    time.sleep(0.5)
    Z, S, F, COL = info["z"], info["src"], info["f"], info["col"]
    lo, hi = info["fmin"], info["fmax"]
    TT = "project.timelines[0]"
    C = f"{TT}.tracks['{Z}'][0]"
    clip = lambda: pg.locator("#dockBody .tlclip").first
    item = lambda i: pg.locator("#dockBody .tlkrow").nth(i)
    graph = lambda i=0: pg.locator("#dockBody .tlkgraph").nth(i)
    gkey = lambda i: graph(0).locator(".tlkey").nth(i)

    # ---------- unfolding
    check("a clip has no keyframes at first; it is as tall as before", E(f"!{C}.curves") and abs(clip().bounding_box()["height"] - 42) < 2, clip().bounding_box())
    check("a zone's head over its lanes, numbered", pg.locator(f"#dockBody .tlzrow").count() == E("project.zones.length") and pg.locator("#dockBody .tllanel .tlln").count() >= E("project.zones.length"))
    zf = pg.locator("#dockBody .tlzrow .tlfold").first
    zn = zf.inner_text()
    zf.click(); time.sleep(0.3)
    check("a zone's head folds its lanes (its clips as marks on the head), kept", pg.locator("#dockBody .tlzrow.folded").count() == 1 and E("ui.tlZFold.length") == 1
          and E("JSON.parse(localStorage.getItem('noupix.ui') || '{}').tlZFold.length") == 1, zn)
    pg.locator("#dockBody .tlzrow.folded .tlfold").click(); time.sleep(0.3)
    check("…and unfolds them again", pg.locator("#dockBody .tlzrow.folded").count() == 0 and E("ui.tlZFold.length") == 0)
    check("while it animates nothing, no head under its lane; + Control always on its header", pg.locator("#dockBody .tlkhead").count() == 0 and clip().locator(".tlkplus").is_visible())
    st = E("(() => { const p = $('#dockBody .tlclip .tllevel path.lv'); return p ? [p.classList.contains('none'), getComputedStyle(p).strokeDasharray, getComputedStyle(p).display] : null; })()")
    check("…its level a solid line on the picture even with no keys", st and st[0] and st[1] in ("none", "") and st[2] != "none", st)
    clip().locator(".tlkplus").click(); time.sleep(0.2)
    items = E("[...document.querySelectorAll('.menu button')].map(b => b.textContent.trim())")
    check("its + offers the Level and the scene's effect", any("Level" in t for t in items) and any(E(f"srcById('{S}').name") in t for t in items), items)
    pg.keyboard.press("Escape")
    E(f"(() => {{ const T = {TT}, z = zoneById('{Z}'); addCurve(T, z, {C}, {{ kind: 'level' }}); addCurve(T, z, {C}, {{ kind: 'param', src: '{S}', ctl: '{F}' }}); addCurve(T, z, {C}, {{ kind: 'param', src: '{S}', ctl: '{COL}' }}); }})()"); time.sleep(0.3)
    check("with controls, a head under its lane: its scene's name and how many, folded; + Control on the clip; the clip as tall as before", pg.locator("#dockBody .tlkhead").count() == 1
          and pg.locator("#dockBody .tlkrow").count() == 0 and pg.locator("#dockBody .tlkhead .tlfold").get_attribute("aria-expanded") == "false"
          and E(f"zoneById('{Z}').scenes.find(s => s.id === {C}.scene).name") in pg.locator("#dockBody .tlkhead .tlfold").inner_text()
          and clip().locator(".tlkplus").inner_text().lower() == "+ control" and abs(clip().bounding_box()["height"] - 42) < 2, clip().bounding_box())
    pg.locator("#dockBody .tlkhead .tlfold").click(); time.sleep(0.3)
    cv = E(f"{C}.curves.map(c => [c.kind, c.ctl || '', c.keys.length, c.keys[0].t, c.keys[1].t])")
    check("a curve added has two keys, at the clip's start and end", cv == [["level", "", 2, 0, 8], ["param", F, 2, 0, 8], ["param", COL, 2, 0, 8]], cv)
    check("▸ unfolds a track for each control, about the clip's height, its name on the left (the level stays on the picture, with its two keys there)", pg.locator("#dockBody .tlkrow").count() == 2
          and item(0).get_attribute("data-curve") == f"{S}|{F}" and item(0).locator(".tlcn").inner_text() != "" and pg.locator("#dockBody .tllevel .tlkey").count() == 2
          and abs(item(0).bounding_box()["height"] - clip().bounding_box()["height"]) <= 2)
    gb0, cb0 = graph(0).bounding_box(), clip().bounding_box()
    check("…its curve over the clip's time, its two keys on it", graph(0).locator("path").count() == 1 and graph(0).locator(".tlkey").count() == 2
          and abs(gb0["x"] - cb0["x"]) < 2 and abs(gb0["width"] - cb0["width"]) < 2, (gb0, cb0))

    # ---------- the curves played
    E(f"""(() => {{ const c = {C};
      c.curves[1].keys = [{{ t: 0, v: {lo}, ease: 'linear' }}, {{ t: 4, v: {hi}, ease: 'linear' }}];
      c.curves[2].keys = [{{ t: 0, v: [1, 0, 0, 1], ease: 'linear' }}, {{ t: 8, v: [0, 0, 1, 1], ease: 'linear' }}];
      c.curves[0].keys = [{{ t: 0, v: 1, ease: 'linear' }}, {{ t: 6, v: 1, ease: 'linear' }}, {{ t: 8, v: 0, ease: 'linear' }}];
      commit({{ lists: false }}); refreshTimeline(); }})()""")
    at = lambda t: E(f"""(() => {{ tlSeek({TT}, {t}); const z = zoneById('{Z}'); return [cueParamNow(z, '{S}', '{F}'), cueParamNow(z, '{S}', '{COL}'), z.opacity]; }})()""")
    v = at(2 + 2)
    check("a number half way between two keys is half way", abs(v[0] - (lo + hi) / 2) < 1e-3 * max(1, hi - lo), v)
    check("…a colour blended a quarter of the way", abs(v[1][0] - 0.75) < 1e-3 and abs(v[1][2] - 0.25) < 1e-3, v[1])
    check("…the level at full before its keys fall", abs(v[2] - 1) < 1e-3, v[2])
    v = at(2 + 7)
    check("the level half down between 6 s and 8 s; the number held after its last key", abs(v[2] - 0.5) < 1e-3 and abs(v[0] - hi) < 1e-6, v)
    E(f"{C}.curves[1].keys[0].ease = 'ease'"); v = at(2 + 1)
    check("Ease: slower at first than straight (a quarter of the way: 15.6%)", abs((v[0] - lo) / (hi - lo) - 0.15625) < 1e-3, v[0])
    E(f"{C}.curves[1].keys[0].ease = 'hold'"); v = at(2 + 3.9)
    check("Hold: the value stays until the next key", abs(v[0] - lo) < 1e-6, v[0])
    E(f"{C}.curves[1].keys[0].ease = 'linear'; commit({{ lists: false }})")
    check("the zone shows the clip's scene", E(f"zoneById('{Z}').scene") == E(f"{C}.scene"))
    at(2 + 2); E("commit({ lists: false })")
    keep = E(f"(() => {{ const z = zoneById('{Z}'), sc = z.scenes.find(s => s.id === z.scene), L = sc.layers.find(l => l.src === '{S}'); return [L.params['{S}'] && L.params['{S}']['{F}'], z._tlAnim]; }})()")
    check("the scene playing doesn't take what its keys move (a step of undo after)", keep[0] is None or abs(keep[0] - (lo + hi) / 2) > 1e-6, keep)

    # ---------- the level on the picture
    E(f"refreshTimeline()"); time.sleep(0.2)
    mask = E("(() => { const s = $('#dockBody .tlclip .tlstrip'); return s.style.maskImage || s.style.webkitMaskImage; })()")
    check("the picture is as bright as the level: full, then fading out over its last two seconds", mask.startswith("linear-gradient") and "rgb(0, 0, 0) 0%" in mask and "rgba(0, 0, 0, 0) 100%" in mask, mask[-80:])
    ov = pg.locator("#dockBody .tllevel"); ob = ov.bounding_box()
    ov.dblclick(position={"x": 3 * 60, "y": ob["height"] / 2}); time.sleep(0.3)
    lk = E(f"{C}.curves[0].keys.map(k => [k.t, k.v])")
    check("a double-click on the picture adds a level key there, at its height", len(lk) == 4 and abs(lk[1][0] - 3) < 0.05 and 0.3 < lk[1][1] < 0.7, lk)
    # the line between the keys at 3 s (≈50%) and 6 s (100%): grabbed in the middle, dragged to the top
    yl = E(f"tlYOf(clamp(tlCurveAt({C}.curves[0], 4.5, TL_LEVEL), 0, 1), tlStripH())")
    n0 = E("hist.idx")
    pg.mouse.move(ob["x"] + 4.5 * 60, ob["y"] + yl); pg.mouse.down(); pg.mouse.move(ob["x"] + 4.5 * 60, ob["y"] + yl - 30, steps=4); pg.mouse.up(); time.sleep(0.3)
    lk2 = E(f"{C}.curves[0].keys.map(k => [k.t, k.v])")
    check("the line between two keys dragged up takes both up, in one step of undo", abs(lk2[1][1] - 1) < 1e-6 and abs(lk2[2][1] - 1) < 1e-6 and lk2[1][0] == lk[1][0] and E("hist.idx") == n0 + 1, (lk2, E("hist.idx") - n0))
    # the key at the clip's very start, under the clip's edge: the key takes the press
    k0 = pg.locator("#dockBody .tllevel .tlkey").first.bounding_box()
    hit0 = E(f"(() => {{ const e = document.elementFromPoint({k0['x'] + k0['width'] / 2}, {k0['y'] + k0['height'] / 2}); return e && e.className; }})()")
    v0 = E(f"{C}.curves[0].keys[0].v")
    pg.mouse.move(k0["x"] + k0["width"] / 2, k0["y"] + k0["height"] / 2); pg.mouse.down(); pg.mouse.move(k0["x"] + k0["width"] / 2, k0["y"] + k0["height"] / 2 + 12, steps=4); pg.mouse.up(); time.sleep(0.3)
    kk = E(f"[{C}.curves[0].keys[0].t, {C}.curves[0].keys[0].v, {C}.start, {C}.dur]")
    check("the level's first key, at the clip's start (under its edge), is dragged down, the clip not resized", "tlfin" not in str(hit0) and kk[0] == 0 and kk[1] < v0 - 0.1 and kk[2] == 2 and kk[3] == 8, (hit0, v0, kk))
    E("undo()"); time.sleep(0.3)
    cb = clip().bounding_box(); x, y = ob["x"] + 1.5 * 60, ob["y"] + ob["height"] - 3
    pg.mouse.move(x, y); pg.mouse.down(); pg.mouse.move(x + 60, y, steps=4); pg.mouse.up(); time.sleep(0.3)
    check("away from the line, dragging the picture still moves the clip", abs(E(f"{C}.start") - 3) < 0.01, E(f"{C}.start"))
    E(f"undo()"); time.sleep(0.3)

    # ---------- the mouse on the rows
    E(f"tlSeek({TT}, 0); refreshTimeline()"); time.sleep(0.3)
    g = graph(); gb = g.bounding_box()
    first = gkey(0).bounding_box()
    hit = E(f"(() => {{ const e = document.elementFromPoint({first['x'] + first['width'] / 2 + 1}, {first['y'] + first['height'] / 2}); return e && e.className; }})()")
    check("the first key is above the control's name: it can be picked", "tlkey" in str(hit), hit)
    g.dblclick(position={"x": 6 * 60, "y": gb["height"] / 2}); time.sleep(0.3)
    ks = E(f"{C}.curves[1].keys.map(k => [k.t, k.v])")
    check("a double-click on the graph adds a key to the curve picked there (6 s), at the height clicked", len(ks) == 3 and abs(ks[2][0] - 6) < 0.05 and lo < ks[2][1] < hi, ks)
    n0 = E("hist.idx")
    kb = gkey(2).bounding_box()
    x, y = kb["x"] + kb["width"] / 2, kb["y"] + kb["height"] / 2
    pg.mouse.move(x, y); pg.mouse.down(); pg.mouse.move(x - 60, y + 4, steps=4); pg.mouse.move(x - 60, gb["y"] + gb["height"], steps=3); pg.mouse.up(); time.sleep(0.3)
    ks2 = E(f"{C}.curves[1].keys.map(k => [k.t, k.v])")
    check("a key dragged: a second earlier, to the bottom of the range; one step of undo", abs(ks2[2][0] - 5) < 0.05 and abs(ks2[2][1] - lo) < 1e-6 and E("hist.idx") == n0 + 1, (ks2, E("hist.idx") - n0))
    check("…picked: white", pg.locator("#dockBody .tlkey.sel").count() == 1)
    gkey(2).click(button="right"); time.sleep(0.2)
    pg.locator(".menu").get_by_text("Hold", exact=True).click(); time.sleep(0.2)
    check("its menu: Hold", E(f"{C}.curves[1].keys[2].ease") == "hold" and pg.locator("#dockBody .tlkey.hold").count() == 1)
    gkey(2).click(); pg.mouse.move(700, 120); pg.keyboard.press("Delete"); time.sleep(0.3)
    check("Delete takes the key picked, not its clip", E(f"{C}.curves[1].keys.length") == 2 and E(f"!!{C}"))
    E(f"tlSeek({TT}, 2 + 3); refreshTimeline()"); time.sleep(0.2)
    item(0).locator(".tlkb").first.click(); time.sleep(0.2)
    ks = E(f"{C}.curves[1].keys.map(k => [k.t, k.v])")
    check("◆ adds a key at the playhead with the value there", len(ks) == 3 and abs(ks[1][0] - 3) < 1e-6 and abs(ks[1][1] - (lo + (hi - lo) * 0.75)) < 1e-3 * max(1, hi - lo), ks)
    gkey(1).dblclick(); time.sleep(0.3)
    check("a double-click on a key asks its value", pg.locator(".modal[aria-label=Key] input[type=number]").count() == 1)
    pg.locator(".modal[aria-label=Key] input[type=number]").fill(str(lo)); pg.locator(".modal[aria-label=Key] input[type=number]").dispatch_event("change")
    pg.locator(".modal[aria-label=Key] .btn.primary").click(); time.sleep(0.2)
    check("…and takes it", abs(E(f"{C}.curves[1].keys[1].v") - lo) < 1e-6)

    # ---------- several keys
    E(f"""(() => {{ const c = {C}; c.curves[1].keys = [0, 2, 4, 6].map((t, i) => ({{ t, v: {lo} + ({hi} - {lo}) * (i % 2 ? 0.75 : 0.25), ease: 'linear' }})); commit({{ lists: false }}); refreshTimeline(); }})()"""); time.sleep(0.3)
    E("$('#dockBody .tlscroll').scrollLeft = 0"); time.sleep(0.1)
    gb = graph().bounding_box()
    # a box from 1.5 s to 4.5 s over the graph: the picked curve's keys at 2 and 4 s
    pg.mouse.move(gb["x"] + 1.5 * 60, gb["y"] + 1); pg.mouse.down(); pg.mouse.move(gb["x"] + 4.5 * 60, gb["y"] + gb["height"] - 2, steps=5); pg.mouse.up(); time.sleep(0.2)
    check("a box dragged over the graph picks the keys in it", E("tlKeys.size") == 2 and pg.locator("#dockBody .tlkey.sel").count() == 2, E("tlKeys.size"))
    k0 = E(f"{C}.curves[1].keys.map(k => [k.t, k.v])")
    kb = gkey(1).bounding_box(); x, y = kb["x"] + kb["width"] / 2, kb["y"] + kb["height"] / 2
    pg.mouse.move(x, y); pg.mouse.down(); pg.mouse.move(x + 30, y - 2, steps=4); pg.mouse.up(); time.sleep(0.3)
    k1 = E(f"{C}.curves[1].keys.map(k => [k.t, k.v])")
    check("dragging one moves both by the same time, the others stay", abs(k1[1][0] - k0[1][0] - 0.5) < 0.05 and abs(k1[2][0] - k0[2][0] - 0.5) < 0.05 and k1[0] == k0[0] and k1[3] == k0[3], (k0, k1))
    check("…and up by the same share of the range", k1[1][1] > k0[1][1] and abs((k1[1][1] - k0[1][1]) - (k1[2][1] - k0[2][1])) < 1e-3 * max(1, hi - lo), (k0, k1))
    E("$('#dockBody .tlscroll').scrollLeft = 0"); time.sleep(0.1)
    nl = E(f"{C}.curves[0].keys.length")
    pg.locator("#dockBody .tllevel .tlkey").nth(1).click(modifiers=["Shift"]); time.sleep(0.1)
    check("Shift-click adds a key of another curve (the level's)", E("tlKeys.size") == 3)
    pg.mouse.move(700, 120); pg.keyboard.press("Delete"); time.sleep(0.3)
    check("Delete takes the three", E(f"{C}.curves[1].keys.length") == 2 and E(f"{C}.curves[0].keys.length") == nl - 1, E(f"{C}.curves.map(c => c.keys.length)"))
    E("undo()"); time.sleep(0.3)
    check("…undo brings them back", E(f"{C}.curves[1].keys.length") == 4 and E(f"{C}.curves[0].keys.length") == nl)
    if SHOT: pg.screenshot(path=SHOT)

    # ---------- with the clip
    t0 = E(f"{C}.curves[1].keys.map(k => k.t)")
    hb = clip().locator(".tlhdr").bounding_box(); x, y = hb["x"] + 60, hb["y"] + hb["height"] / 2
    pg.mouse.move(x, y); pg.mouse.down(); pg.mouse.move(x + 60, y, steps=4); pg.mouse.up(); time.sleep(0.3)
    check("the clip moved: its keys go with it", abs(E(f"{C}.start") - 3) < 0.01 and E(f"{C}.curves[1].keys.map(k => k.t)") == t0, (E(f"{C}.start"), E(f"{C}.curves[1].keys.map(k => k.t)")))
    eb = clip().locator(".tledge.l").bounding_box(); x, y = eb["x"] + 2, eb["y"] + 10
    pg.mouse.move(x, y); pg.mouse.down(); pg.mouse.move(x + 60, y, steps=4); pg.mouse.up(); time.sleep(0.3)
    t1 = E(f"{C}.curves[1].keys.map(k => k.t)")
    check("its start trimmed a second: the keys stay where they were in time", abs(E(f"{C}.start") - 4) < 0.01 and all(abs(a - 1 - b) < 1e-6 for a, b in zip(t0, t1)), (t0, t1))
    E(f"duplicateClip({TT}, zoneById('{Z}'), {C})"); time.sleep(0.2)
    d = E(f"{TT}.tracks['{Z}'][1]")
    check("a copy of the clip has its keyframes", d and len(d.get("curves", [])) == 3 and d["curves"][1]["keys"] == E(f"{C}.curves[1].keys"))
    E(f"deleteClip({TT}, zoneById('{Z}'), {TT}.tracks['{Z}'][1])")
    item(1).locator(".tlkb").nth(1).click(); time.sleep(0.2)
    check("× removes a curve", E(f"{C}.curves.map(c => c.ctl || c.kind)") == ["level", F])
    E("undo()"); time.sleep(0.3)
    check("undo brings it back", E(f"{C}.curves.length") == 3)
    check("the clip stays unfolded through undo", pg.locator("#dockBody .tlclip.open").count() == 1)
    clip().dblclick(position={"x": 30, "y": 8}); time.sleep(0.3)
    check("a double-click on its header folds it; its head stays (to unfold it again), the level's line and keys on its picture",
          pg.locator("#dockBody .tlclip.open").count() == 0 and pg.locator("#dockBody .tlkhead").count() == 1 and pg.locator("#dockBody .tlkrow").count() == 0
          and abs(clip().bounding_box()["height"] - 42) < 2 and pg.locator("#dockBody .tlclip .tllevel path.lv:not(.none)").count() == 1 and pg.locator("#dockBody .tllevel .tlkey").first.is_visible())

    # ---------- a colour's keys: picked in the list, the graph's height its band, each key larger in its own colour; a click opens the colour picker
    E(f"(() => {{ const c = {C}; c.curves[2].keys = [{{ t: 0, v: [1, 0, 0, 1], ease: 'linear' }}, {{ t: c.dur, v: [0, 0, 1, 1], ease: 'linear' }}]; ui.tlOpen = [c.id]; tlKeys.clear(); commit({{ lists: false }}); refreshTimeline(); }})()"); time.sleep(0.3)
    crow = graph(1)
    look = crow.evaluate("""g => { const k = [...g.querySelectorAll('.tlkey')], r = g.getBoundingClientRect();
      return [k.length, k.map(e => getComputedStyle(e).backgroundColor), k.every(e => { const q = e.getBoundingClientRect(); return e.classList.contains('col') && q.width >= 12 && Math.abs(q.top + q.height / 2 - (r.top + r.height / 2)) < 2; }),
        getComputedStyle(g).backgroundImage.startsWith('linear-gradient'), r.height]; }""")
    check("a colour's track: a band of its colours, its keys larger, each in its own colour, in the middle", look[0] == 2 and look[1] == ["rgb(255, 0, 0)", "rgb(0, 0, 255)"] and look[2] and look[3] and look[4] >= 18, look)
    E("ui.tlRowH = 150; refreshTimeline()"); time.sleep(0.3)
    hh = graph(1).bounding_box()["height"]
    E("ui.tlRowH = 50; refreshTimeline()"); time.sleep(0.3)
    check("…taller with the tracks' height", hh > 60, hh)
    crow.locator(".tlkey").first.click(); time.sleep(0.3)
    check("…a click on a key opens the colour picker there", pg.locator(".cpop").count() == 1 and ("at " + E(f"fmtTime({C}.start)")) in pg.locator(".cpop .cpt").text_content(), pg.locator(".cpop").count())
    hx = pg.locator(".cpop input[aria-label='Hex colour']"); hx.fill("#00ff00"); hx.press("Enter"); time.sleep(0.3)
    kv = E(f"{C}.curves[2].keys[0].v")
    E(f"tlSeek({TT}, {C}.start)"); time.sleep(0.2)
    lit = E(f"cueParamNow(zoneById('{Z}'), '{S}', '{COL}')")
    check("…the colour picked goes to the key, and to the light there", kv[:3] == [0, 1, 0] and [round(x, 3) for x in lit[:3]] == [0, 1, 0], (kv, lit))
    check("…the key drawn in it", crow.locator(".tlkey").first.evaluate("e => getComputedStyle(e).backgroundColor") == "rgb(0, 255, 0)")
    pg.keyboard.press("Escape"); time.sleep(0.2)
    E("undo()"); time.sleep(0.3)
    check("…one step of undo brings the red back", E(f"{TT}.tracks['{Z}'][0].curves[2].keys[0].v")[:3] == [1, 0, 0])
    E(f"(() => {{ $$('#dockBody .tlkgraph')[1].querySelector('.tlkey').dispatchEvent(new MouseEvent('contextmenu', {{ bubbles: true, clientX: 300, clientY: 300 }})); }})()"); time.sleep(0.2)
    check("…its menu offers Colour…", pg.locator(".menu button:has-text('Colour…')").count() == 1)
    pg.keyboard.press("Escape")

    # ---------- ▾ in the head folds the control tracks
    pg.locator("#dockBody .tlkhead .tlfold").click(); time.sleep(0.3)
    check("▾ in its head folds its control tracks, the head staying", pg.locator("#dockBody .tlkrow").count() == 0 and pg.locator("#dockBody .tlkhead").count() == 1 and pg.locator("#dockBody .tlclip.open").count() == 0)
    E(f"ui.tlOpen = [{C}.id]; refreshTimeline()"); time.sleep(0.3)

    # ---------- fades: ramps on the picture up to the level, their shape from their handle's menu; eases in and out
    E(f"(() => {{ const c = {C}; c.fadeIn = 2; c.fadeOut = 2; commit({{ lists: false }}); refreshTimeline(); }})()"); time.sleep(0.3)
    check("the fades drawn as ramps on the picture", pg.locator("#dockBody .tlclip .tllevel path.fd").count() == 2)
    pg.locator("#dockBody .tlclip .tlfin").click(button="right"); time.sleep(0.2)
    items = E("[...document.querySelectorAll('.menu button')].map(b => b.textContent.trim())")
    check("a fade's handle, right-clicked: Linear, Ease in, Ease out, Ease in and out", all(any(t.startswith(x) for t in items) for x in ["Linear", "Ease in", "Ease out", "Ease in and out"]), items)
    pg.locator(".menu button").filter(has_text="Ease in").first.click(); time.sleep(0.3)
    lv1 = E(f"tlCurveAt({C}.curves[0], 1, TL_LEVEL)")
    v = E(f"(() => {{ tlSeek({TT}, {C}.start + 1); return zoneById('{Z}').opacity; }})()")
    check("…Ease in: a quarter of the way half through the fade (one step of undo)", E(f"{C}.fadeInEase") == "in" and abs(v - 0.25 * lv1) < 1e-3, (E(f"{C}.fadeInEase"), v, lv1))
    E(f"{C}.fadeOutEase = 'out'"); v = E(f"(() => {{ tlSeek({TT}, {C}.start + {C}.dur - 1); return zoneById('{Z}').opacity / tlCurveAt({C}.curves[0], {C}.dur - 1, TL_LEVEL); }})()")
    check("…a fade out on Ease out: falling fast, then slowly (a quarter left half way)", abs(v - 0.25) < 1e-3, v)
    check("keys ease in (slowly at first) and out (slowly at the end)", E("[tlEaseF('in', 0.5), tlEaseF('out', 0.5), tlEaseF('ease', 0.5), tlEaseF('linear', 0.5)]") == [0.25, 0.75, 0.5, 0.5])
    E("undo(); undo()"); time.sleep(0.3)

    # ---------- Speed as the Content tab shows it: still at the bottom, full at the top, never across into reverse
    sp = E("""(() => { const s = project.sources.find(s => s.kind === 'isf' && controlsOf(s).some(i => /^speed$/i.test(i.NAME) && i.TYPE === 'float' && (i.MIN ?? 0) < 0));
      const i = controlsOf(s).find(i => /^speed$/i.test(i.NAME)), fw = { kind: 'param', src: s.id, ctl: i.NAME, keys: [{ t: 0, v: 0.25 * i.MAX }] }, rv = { kind: 'param', src: s.id, ctl: i.NAME, keys: [{ t: 0, v: 0.25 * i.MIN }] };
      const F = tlRowInput(fw), R = tlRowInput(rv);
      return { max: speedTop(i), min: -speedTop(i), fwRange: [F.MIN, F.MAX], fwBottom: tlFromNorm(F, 0), fwTop: tlFromNorm(F, 1), fwLow: tlFromNorm(F, -0.5),
        rvBottom: tlFromNorm(R, 0), rvTop: tlFromNorm(R, 1), rvUp: tlFromNorm(R, 0.6) < tlFromNorm(R, 0.3), rvLabel: R.LABEL,
        magnet: tlFromNorm({ TYPE: 'float', MIN: -1, MAX: 1 }, 0.51), far: tlFromNorm({ TYPE: 'float', MIN: -1, MAX: 1 }, 0.6) }; })()""")
    check("a Speed row runs from still (bottom) to full (top): pulled up it only gets faster, pulled down it stops at still",
          sp["fwRange"] == [0, sp["max"]] and sp["fwBottom"] == 0 and sp["fwTop"] == sp["max"] and sp["fwLow"] == 0, sp)
    check("…a curve running in reverse keeps its direction: still at the bottom, full reverse at the top", sp["rvBottom"] == 0 and sp["rvTop"] == sp["min"] and sp["rvUp"] and "reverse" in sp["rvLabel"], sp)
    check("a range across zero has a magnet there", sp["magnet"] == 0 and abs(sp["far"] - 0.2) < 1e-6, sp)

    # ---------- files
    saved = E(f"JSON.parse(serialize()).timelines[0].tracks['{Z}'][0].curves")
    check("files keep the curves", len(saved) == 3 and saved[2]["keys"][0]["v"] == [1, 0, 0, 1])
    rep = E(f"""(() => {{ const p = JSON.parse(serialize()), c = p.timelines[0].tracks['{Z}'][0];
      c.curves.push({{ kind: 'level', keys: [{{ t: 1, v: 0.5 }}] }}, {{ kind: 'param', src: 5, keys: [] }}, {{ kind: 'nope' }}, 'x');
      c.curves[1].keys.push({{ t: 'a', v: 'b' }}, {{ t: 2.5, v: 0.3, ease: 'bounce' }});
      const q = hydrate(p).timelines[0].tracks['{Z}'][0].curves;
      return [q.length, q[1].keys.find(k => k.t === 2.5).ease, q.map(c => c.kind)]; }})()""")
    check("…and their repair (one per control, keys with a value, a known ease)", rep[0] == 3 and rep[1] == "linear" and rep[2] == ["level", "param", "param"], rep)
    fe = E(f"""(() => {{ const p = JSON.parse(serialize()), c = p.timelines[0].tracks['{Z}'][0];
      c.fadeInEase = 'in'; c.fadeOutEase = 'bounce'; c.curves[1].keys[0].ease = 'out';
      const q = hydrate(p).timelines[0].tracks['{Z}'][0]; return [q.fadeInEase, q.fadeOutEase || null, q.curves[1].keys[0].ease]; }})()""")
    check("…a fade's shape and a key's ease in or out kept, an unknown one dropped", fe == ["in", None, "out"], fe)
    check("no errors in the page", not errs, errs[:3])
    br.close()
finally:
    bridge.kill()
print("FAILED: " + (", ".join(fails) if fails else "none"))
sys.exit(1 if fails else 0)
