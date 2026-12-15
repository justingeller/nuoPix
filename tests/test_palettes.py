# Colour palettes: the show's colours by name, in the colour picker under Presets (with its (i)). None at first; the
# a new palette named and its first colour saved in one go (+ New palette), a colour added to a palette (its +) and the control linked to it; a ready-made palette added from the
# window (a mood, and colour theory round a hue); a palette colour picked for an effect's colour linking it (the swatch
# showing its name); the link kept in a scene; the palette colour changed (right-click Make it the colour above, and in
# the window) changing every linked control, playing and in scenes, as one step of undo; another colour picked by hand
# ending the link, the alpha moved keeping it; Color 1 on top of it while it plays and the palette colour back under
# it; Fixture Colors' fixtures and a background linked too; a palette colour removed (what used it keeps its colour);
# files and their repair.
import os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import CHROME_ARGS, start_bridge, app_error
from playwright.sync_api import sync_playwright
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8284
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

    # one zone over the whole canvas, playing Solid color
    ev("""(() => { olm.loadProject(demoProject()); const s = olm.project.settings, z = olm.project.zones[0]; olm.project.zones = [z];
      Object.assign(z, { x: 0, y: 0, w: s.compW, h: s.compH, opacity: 1 }); const L = newLayer('b-solid'); L.params = { 'b-solid': { color: [1, 1, 1, 1] } };
      z.layers = [L]; z.scenes = []; z.playlists = []; z.scene = null; ui.zone = z.id; ui.layer = L.id; ui.rightTab = 'content'; commit(); renderAll(); })()""")
    time.sleep(0.6)
    Z = "olm.project.zones[0]"
    out = lambda: ev("(() => { const f = olm.project.fixtures[0]; return [0, 1, 2].map(k => f._col[k]); })()")
    val = lambda: ev(f"{Z}.layers[0].params['b-solid'].color.map(v => Math.round(v * 255))")
    link = lambda: ev(f"palLink({Z}.layers[0], 'b-solid', 'color')")
    sw = lambda: pg.locator("#rightBody .row", has_text="Color").locator(".cswatch").first
    check("a new project has no palettes", ev("olm.project.palettes") == [])

    # ---------- the picker: Colour palettes under Presets, the (i), none yet
    sw().click(); time.sleep(0.3)
    pop = pg.locator(".cpop")
    lbls = pop.locator(".cplbl").all_inner_texts()
    check("the picker: Colour palettes after Presets and before Recent", [l.split("\n")[0].strip().lower() for l in lbls][:3] == ["presets", "colour palettes", "recent"], lbls)
    info = pop.locator(".cpalhd .pinfo")
    check("…its (i) says what a palette colour is", info.count() == 1 and "every content using it changes too" in (info.get_attribute("data-tip") or ""))
    info.click(); time.sleep(0.2)
    check("…and, clicked, tells it in a window", pg.locator(".modal", has_text="Colour palettes").count() == 1)
    pg.keyboard.press("Escape"); time.sleep(0.2)
    if pop.count() == 0: sw().click(); time.sleep(0.3)
    check("none yet: + New palette and + Preset palette, nothing else", pop.locator(".cpnews .cplink").all_inner_texts() == ["+ NEW PALETTE", "+ PRESET PALETTE"] and "None yet" not in pop.inner_text(), pop.locator(".cpnews .cplink").all_inner_texts())
    pop.locator(".cplink", has_text="+ Preset palette").click(); time.sleep(0.3)
    check("+ Preset palette opens the palettes' window at Add a palette", pg.locator(".modal.palwin .palmood").count() > 5)
    pg.locator(".modal.palwin footer button", has_text="Done").click(); time.sleep(0.3)
    sw().click(); time.sleep(0.3)

    # ---------- + New palette: its name and its first colour in one go, this control linked to it
    hx = pop.locator("input[aria-label='Hex colour']"); hx.fill("#FF6000"); hx.press("Enter"); time.sleep(0.2)
    pop.locator(".cplink", has_text="+ New palette").click(); time.sleep(0.2)
    pn = pop.locator(".cpsave input[aria-label='Name of the new palette']"); nm = pop.locator(".cpsave input[aria-label='Name of the colour']")
    check("+ New palette: the palette's name and its first colour's, nothing filled in (the colour's lighting name in grey)", pn.count() == 1 and nm.count() == 1 and nm.input_value() == "" and nm.get_attribute("placeholder") == "First colour · Orange"
          and ev("document.activeElement.getAttribute('aria-label')") == "Name of the new palette", (nm.input_value(), nm.get_attribute("placeholder")) if nm.count() else None)
    pn.fill("Brand")
    pop.locator(".cpchip[aria-label='Red']").first.click(); time.sleep(0.3)
    check("a colour picked meanwhile: the palette's name typed stays, the colour's name not filled in, its grey suggestion following", pn.input_value() == "Brand" and nm.input_value() == "" and nm.get_attribute("placeholder") == "First colour · Red", (pn.input_value(), nm.input_value(), nm.get_attribute("placeholder")))
    hx.fill("#FF6000"); hx.press("Enter"); time.sleep(0.2)
    nm.fill("Brand orange"); pop.locator(".cpsave button[aria-label='Create the palette']").click(); time.sleep(0.3)
    P = ev("olm.project.palettes")
    check("…the palette made with its name and its first colour at once", len(P) == 1 and P[0]["name"] == "Brand" and P[0]["colors"][0]["name"] == "Brand orange" and P[0]["colors"][0]["hex"] == "#FF6000", P)
    check("…and this colour linked to it: the swatch shows its name", link() == P[0]["colors"][0]["id"] and "Brand orange" in sw().inner_text(), sw().inner_text())
    hx.fill("#FFD1A3"); hx.press("Enter"); time.sleep(0.2)
    pop.locator(".cppal", has_text="Brand").locator(".cpadd").click(); time.sleep(0.2)
    check("a palette's +: one line under it, the colour's name, a tick and a cross", pop.locator(".cppal", has_text="Brand").locator(".cpsave .cpsline").count() == 1 and pop.locator(".cpsave button[aria-label='Add it to Brand']").count() == 1 and pn.count() == 0)
    grey = nm.get_attribute("placeholder")
    nm.press("Enter"); time.sleep(0.3)
    check("…left unnamed, it takes the name in grey", [c["name"] for c in ev("olm.project.palettes[0].colors")] == ["Brand orange", grey], (grey, ev("olm.project.palettes[0].colors")))
    pg.keyboard.press("Escape"); time.sleep(0.2)

    # ---------- a ready-made palette: a mood, and colour theory round a hue
    ev("openPalettes()"); time.sleep(0.3)
    win = pg.locator(".modal.palwin")
    check("the palettes' window: Brand, and Add a palette with Moods, Colour theory, Empty", win.count() == 1 and win.locator(".palname").first.input_value() == "Brand"
          and [b.strip().lower() for b in win.locator(".mb > .seg button").all_inner_texts()] == ["moods", "colour theory", "empty"])
    win.locator(".palmood", has_text="Ocean").click(); time.sleep(0.3)
    oc = ev("olm.project.palettes.find(P => P.name === 'Ocean')")
    check("a mood added: Ocean's four colours, the project's own copy", oc and [c["name"] for c in oc["colors"]] == ["Lagoon", "Wave", "Deep", "Foam"], oc)
    win.locator(".mb > .seg button", has_text="Colour theory").click(); time.sleep(0.2)
    win.locator(".paltheory .seg button", has_text="Triadic").click(); time.sleep(0.2)
    win.locator(".paltheory button", has_text="Add this palette").click(); time.sleep(0.3)
    tri = ev("olm.project.palettes[olm.project.palettes.length - 1]")
    check("colour theory: Triadic from red, three colours a third of the wheel apart", tri["name"] == "Triadic · Red" and [c["hex"] for c in tri["colors"]] == ["#FF0000", "#00FF00", "#0000FF"], tri)
    used = win.locator(".palette").first.locator(".palc .uses").first.inner_text()
    check("each colour says where it is used", used == "Not used", used)
    win.locator("footer button", has_text="Done").click(); time.sleep(0.3)

    # ---------- a palette colour picked: linked; kept in a scene
    sw().click(); time.sleep(0.3)
    pop.locator(".cppal", has_text="Ocean").locator(".cpchip[aria-label^='Wave']").click(); time.sleep(0.3)
    wave = ev("olm.project.palettes.find(P => P.name === 'Ocean').colors[1]")
    check("Wave picked: the layer takes its colour and follows it", val() == [0, 160, 255, 255] and link() == wave["id"], (val(), link()))
    check("…the chip shows it is the one", pop.locator(".cpchip.on").count() == 1 and "Wave" in pop.locator(".cpchip.on").get_attribute("aria-label"))
    check("…the light is it", out() == [0, 160, 255], out())
    pg.keyboard.press("Escape"); time.sleep(0.2)
    ev(f"storeScene({Z})"); time.sleep(0.3)
    check("stored as a scene: the scene keeps the link", ev(f"palLink({Z}.scenes[0].layers[0], 'b-solid', 'color')") == wave["id"])

    # ---------- the palette colour changed: everything linked follows, one step of undo
    h0 = ev("hist.idx")
    sw().click(); time.sleep(0.3)
    hx = pop.locator("input[aria-label='Hex colour']"); hx.fill("#00FF00"); hx.press("Enter"); time.sleep(0.2)
    check("another colour picked by hand: the link ends, the colour stays", link() is None and val() == [0, 255, 0, 255], (link(), val()))
    note = pop.locator(".cpnote")
    check("…and a line says it changed from Wave, offering Overwrite: Wave's colour, the new one, its name", "Wave" in note.inner_text() and "Ocean" in note.inner_text() and note.locator(".cpsq").count() == 2 and note.locator("button[aria-label='Overwrite Wave']").count() == 1, note.inner_text())
    pop.locator(".cpchip[aria-label^='Wave']").click(button="right"); time.sleep(0.2)
    pg.locator(".menu button", has_text="Make it the colour above").click(); time.sleep(0.3)
    check("Wave made the colour above (green) from its menu", ev("palColor(olm.project.palettes.find(P => P.name === 'Ocean').colors[1].id).c.hex") == "#00FF00")
    check("…the scene linked to it is green now too", ev(f"{Z}.scenes[0].layers[0].params['b-solid'].color.map(v => Math.round(v * 255))") == [0, 255, 0, 255])
    pop.locator(".cpchip[aria-label^='Wave']").click(); time.sleep(0.2)
    check("Wave picked again: the line says it follows Wave from Ocean", "Wave" in note.inner_text() and "Ocean" in note.inner_text() and note.locator(".cpsq").count() == 1 and note.locator("button").count() == 0, note.inner_text())
    hx = pop.locator("input[aria-label='Hex colour']"); hx.fill("#FFFF00"); hx.press("Enter"); time.sleep(0.2)
    note.locator("button[aria-label='Overwrite Wave']").click(); time.sleep(0.3)
    cf = pg.locator(".modal", has_text="Overwrite Wave?")
    check("Overwrite Wave asks first: what changes and where it is used", cf.count() == 1 and "#FFFF00" in cf.inner_text() and cf.locator(".owc").count() == 2 and "Nothing else uses it now" in cf.inner_text(), cf.inner_text() if cf.count() else "")
    check("…nothing changed while it asks", ev(f"palColor('{wave['id']}').c.hex") != "#FFFF00")
    check("…with its name in a field, to rename it in the same go", cf.locator("input[aria-label='Name of the colour']").input_value() == "Wave")
    cf.locator("input[aria-label='Name of the colour']").fill("Sun wave")
    cf.locator("footer button", has_text="Overwrite").click(); time.sleep(0.3)
    check("…renamed as it is overwritten", ev(f"palColor('{wave['id']}').c.name") == "Sun wave")
    ev(f"palColor('{wave['id']}').c.name = 'Wave'")
    check("…the picker still open under it", pop.count() == 1)
    check("Overwrite Wave: Wave becomes the colour picked (yellow), the scene with it, and the control follows it again", ev(f"palColor('{wave['id']}').c.hex") == "#FFFF00"
          and ev(f"{Z}.scenes[0].layers[0].params['b-solid'].color.map(v => Math.round(v * 255))") == [255, 255, 0, 255] and link() == wave["id"] and note.locator("button").count() == 0)
    pg.keyboard.press("Escape"); time.sleep(0.2)
    ev(f"goScene({Z}, {Z}.scenes[0], true)"); time.sleep(0.4)
    ev(f"setPaletteColor('{wave['id']}', '#FF00FF')"); time.sleep(0.4)
    check("Wave changed to magenta: the layer playing and the scene follow, and the light", val() == [255, 0, 255, 255]
          and ev(f"{Z}.scenes[0].layers[0].params['b-solid'].color.map(v => Math.round(v * 255))") == [255, 0, 255, 255] and out() == [255, 0, 255], (val(), out()))
    check("…as steps of undo", ev("hist.idx") > h0)
    ev("undo()"); time.sleep(0.4)
    check("undo: the colour and everything linked back", ev(f"palColor('{wave['id']}').c.hex") == "#FFFF00" and val() == [255, 255, 0, 255], val())
    check("…and the scene isn't shown edited", pg.locator(".scene.edited, .scene .edited").count() == 0)
    check("the swatch in the Content tab shows the colour's name with a link", "Wave" in sw().inner_text() and sw().locator("svg").count() == 1, sw().inner_text())

    # ---------- the alpha keeps the link; Color 1 on top while it plays
    sw().click(); time.sleep(0.3)
    a = pop.locator("input[type=number][aria-label='Alpha']"); a.fill("50"); a.press("Enter"); time.sleep(0.2)
    check("the alpha moved: still linked", link() == wave["id"] and val()[3] == 128, (link(), val()))
    a.fill("100"); a.press("Enter"); time.sleep(0.2)
    pg.keyboard.press("Escape"); time.sleep(0.2)
    ev("setMacro('color1', { h: 0, s: 1, v: 1 })"); time.sleep(0.4)
    check("Color 1 on: the light is the macro's (red), the link stays underneath", out() == [255, 0, 0] and link() == wave["id"], (out(), link()))
    ev(f"setPaletteColor('{wave['id']}', '#0000FF')"); ev("setMacro('color1', { on: false })"); time.sleep(0.4)
    check("Color 1 off: the palette colour, as changed meanwhile", out() == [0, 0, 255], out())

    # ---------- Fixture Colors' fixtures and a background
    ev("""(() => { const z = olm.project.zones[0], L = newLayer('b-fxcolors'); z.layers = [L]; z.scene = null; ui.layer = L.id; commit(); renderRight(); })()"""); time.sleep(0.4)
    row = pg.locator("#rightBody .fclist .row").first
    row.locator(".cswatch").click(); time.sleep(0.3)
    pop.locator(".cpchip[aria-label^='Lagoon']").click(); time.sleep(0.2)
    pg.keyboard.press("Escape"); time.sleep(0.2)
    pg.locator("#rightBody .row", has_text="Background").first.locator(".cswatch").click(); time.sleep(0.3)
    pop.locator(".cpchip[aria-label^='Deep']").click(); time.sleep(0.2)
    pg.keyboard.press("Escape"); time.sleep(0.2)
    lag = ev("olm.project.palettes.find(P => P.name === 'Ocean').colors[0].id"); deep = ev("olm.project.palettes.find(P => P.name === 'Ocean').colors[2].id")
    fid = ev("chaseSteps(fxColorParams(olm.project.zones[0].layers[0], srcById('b-fxcolors')), olm.project.zones[0])[0].id")
    lk = ev(f"[palLink({Z}.layers[0], 'b-fxcolors', 'colors.{fid}'), palLink({Z}.layers[0], 'b-fxcolors', 'background')]")
    check("Fixture Colors: a fixture's colour and the background linked", lk == [lag, deep], lk)
    ev(f"setPaletteColor('{lag}', '#FFFFFF'); setPaletteColor('{deep}', '#202020')"); time.sleep(0.4)
    fc = ev(f"{Z}.layers[0].params['b-fxcolors']")
    check("…both follow their palette colours (the background's alpha its own)", [round(v * 255) for v in fc["colors"][fid]] == [255, 255, 255, 255] and [round(v * 255) for v in fc["background"][:3]] == [32, 32, 32], fc)

    # ---------- a palette colour removed: what used it keeps its colour, linked to nothing
    ev(f"removePaletteColor('{lag}')"); time.sleep(0.2)
    check("Lagoon removed: the fixture keeps its colour, no longer linked", ev(f"palLink({Z}.layers[0], 'b-fxcolors', 'colors.{fid}')") is None
          and [round(v * 255) for v in ev(f"{Z}.layers[0].params['b-fxcolors'].colors['{fid}']")] == [255, 255, 255, 255])

    # ---------- files and their repair
    f = json.loads(ev("serialize()"))
    check("saved in the project: the palettes and the links", len(f["palettes"]) == 3 and f["zones"][0]["layers"][0]["pal"]["b-fxcolors"]["background"] == deep)
    f["palettes"].append({"name": "", "colors": [{"name": "x", "hex": "red"}, {"hex": "#abcdef"}]})
    f["palettes"].append("junk")
    f["zones"][0]["layers"][0]["pal"]["b-fxcolors"]["colors.zzz"] = "gone"
    ev("p => loadProject(p)", f); time.sleep(0.4)
    P = ev("olm.project.palettes")
    check("a file's palettes repaired: names given, bad colours dropped, hexes upper case", len(P) == 4 and P[3]["name"] == "Palette 4" and len(P[3]["colors"]) == 1 and P[3]["colors"][0]["hex"] == "#ABCDEF" and P[3]["colors"][0]["name"] == "Colour 1", P[3:] )
    check("…and links to colours that don't exist dropped, the others kept", ev(f"palLink({Z}.layers[0], 'b-fxcolors', 'colors.zzz')") is None and ev(f"palLink({Z}.layers[0], 'b-fxcolors', 'background')") == deep)
    check("no errors", not errs, errs[:3])
    br.close()
finally:
  bridge.terminate()
print("FAILED: " + (", ".join(fails) if fails else "none"))
