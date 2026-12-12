# Player mode's schedule editor (js/schedule.js), on the player's own screen: what it opens with, presets from the show,
# exceptions by date, every year and holiday, their order (dragged and by keys), the month, mistakes by their row, Save
# to schedule.csv and the lights, Cancel, a file changed by hand meanwhile, no schedule yet, and none of it on the network.
import os, sys, time, json, re, tempfile, shutil, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import CHROME_ARGS, FakeNode, start_bridge, fetch, app_error
from playwright.sync_api import sync_playwright
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8284
LAN = PORT + 1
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
SHOW = re.search(r'SHOW = """(.*?)"""', open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_player.py"), encoding="utf-8").read(), re.S).group(1)
HEAD = "rule,start,end,preset,on,off,note\n"
tmp = tempfile.mkdtemp(); folder, clock = os.path.join(tmp, "hall"), os.path.join(tmp, "clock")
os.mkdir(folder); os.environ["NOUPIX_CLOCK_FILE"] = clock
fn = os.path.join(folder, "schedule.csv")
def put(t):
    with open(fn, "w", encoding="utf-8") as f: f.write(t)
saved = lambda: open(fn, encoding="utf-8").read()
errs = []; b = None; node = FakeNode()
def lights():
    d = node.last(0); return d[0:3].hex() if d and len(d) >= 24 else None
def open_page(ctx):
    pg = ctx.new_page(); pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if app_error(m) else None)
    pg.goto(f"http://127.0.0.1:{PORT}/"); pg.wait_for_function("window.olm && olm.bridge.connected && olm.bridge.hello"); return pg
try:
    with sync_playwright() as p:
        br = p.chromium.launch(args=CHROME_ARGS); ctx = br.new_context(viewport={"width": 1440, "height": 900})
        b = start_bridge(PORT); pg = open_page(ctx)
        show = pg.evaluate(f"(() => {{ olm.loadProject({SHOW}); for (const f of project.fixtures) assign(f.id, project.controllers[0], 0); computePatch(); return projectText(); }})()")
        pg.evaluate("reloadPage.now = true"); pg.close(); b.terminate(); b.wait()
        with open(os.path.join(folder, "show.noupix"), "w", encoding="utf-8") as f: f.write(show)
        put("# by hand\n" + HEAD + "default,,,warm white,16:30,23:00,Every day\n# winter\nrange,*-12-01,*-12-26,Holiday,16:00,00:30,December\nholiday,thanksgiving+1,,Left only,,,\n")
        with open(clock, "w") as f: f.write(str(dt.datetime(2026, 12, 12, 18).timestamp() - time.time()))
        b = start_bridge(PORT, ("--player", folder, "--status-port", str(LAN))); pg = open_page(ctx)
        wait(lambda: lights() == "ff0000")
        settled = lambda: wait(lambda: pg.evaluate("document.querySelectorAll('.pv-night').length === 42 && !document.querySelector('.pv-month.old')")) and time.sleep(0.5)
        def edit(): pg.click("text=Edit schedule"); pg.wait_for_selector("#schedule"); settled()
        night = lambda d: pg.locator(f".pv-night[data-date='{d}']").get_attribute("aria-label")
        rule = lambda i: pg.locator(".pv-rules .pv-rule").nth(i)
        before = saved()
        edit()
        if os.environ.get("SHOTS"): pg.screenshot(path=os.path.join(os.environ["SHOTS"], "editor.png"))
        base = pg.locator(".pv-rule").first
        check("opens with the schedule: the default by the show's own name, and the exceptions", base.get_by_label("Preset").input_value() == "Warm White" and base.get_by_label("On at").input_value() == "4:30 PM" and pg.locator(".pv-rules .pv-rule").count() == 2
              and rule(0).get_by_label("First night: month").input_value() == "12" and rule(1).get_by_label("First night: holiday").input_value() == "thanksgiving" and rule(1).get_by_label("First night: days").input_value() == "1" and rule(1).get_by_label("First night: before or after").input_value() == "after")
        check("no stray words on it", not re.search(r"null|undefined|NaN", pg.inner_text("#schedule")))
        check("the status makes room", not pg.locator("#playerView").is_visible())
        check("presets to pick are the show's, and Off", rule(0).get_by_label("Preset").locator("option").all_inner_texts() == ["Warm White", "Holiday", "Left only", "Green", "Off (dark)"], rule(0).get_by_label("Preset").locator("option").all_inner_texts())
        check("the month: each night's preset and times", "December 2026" in pg.text_content(".pv-turn") and "Holiday, 4:00 PM – 12:30 AM" in night("2026-12-12") and "Warm White, 4:30 PM – 11:00 PM" in night("2026-12-27"), night("2026-12-12"))
        check("each exception's next night", "Dec 12, 2026" in rule(0).inner_text() and "Nov 26, 2027" in rule(1).inner_text(), (rule(0).inner_text(), rule(1).inner_text()))
        pg.get_by_label("The month before").click(); settled()
        check("another month", "November 2026" in pg.text_content(".pv-turn") and "Left only" in night("2026-11-27"), night("2026-11-27"))
        pg.click(".pv-turn >> text=Today"); settled()
        pg.locator(".pv-night[data-date='2026-12-12']").click()
        check("a night clicked shows the row that decides it", "on" in rule(0).get_attribute("class").split() and pg.locator(".pv-night.on").count() == 26)

        pg.click("text=+ Exception"); wait(lambda: "Choose a preset" in rule(2).inner_text())
        check("a new one starts on that night, at the bottom, and asks for its preset", rule(2).get_by_label("First night: date").input_value() == "2026-12-12" and "Choose a preset" in rule(2).inner_text())
        rule(2).get_by_label("Preset").select_option("OFF"); settled()
        check("dark that night, its times not asked for", "Off" in night("2026-12-12") and rule(2).get_by_label("On at").is_disabled(), night("2026-12-12"))
        check("nothing changed yet, not the file nor the lights", saved() == before and lights() == "ff0000")
        rule(2).locator(".pv-grip").focus(); pg.keyboard.press("ArrowUp"); pg.keyboard.press("ArrowUp"); settled()
        check("moved up with the keys, December covers it; it says so", "Holiday" in night("2026-12-12") and "Decides no night" in rule(0).inner_text() and pg.evaluate("document.activeElement.className") == "pv-grip", rule(0).inner_text())
        g = rule(0).locator(".pv-grip").bounding_box(); last = rule(2).bounding_box()
        pg.mouse.move(g["x"] + 10, g["y"] + 10); pg.mouse.down(); pg.mouse.move(g["x"] + 10, last["y"] + last["height"] / 2, steps=12); pg.mouse.move(g["x"] + 10, last["y"] + last["height"] + 20, steps=4); pg.mouse.up(); settled()
        check("dragged back to the bottom, it is dark again", "Off" in night("2026-12-12") and rule(2).get_by_label("Preset").input_value() == "OFF", night("2026-12-12"))
        check("a hand on it doesn't stop the output", pg.evaluate("olm.bridge.connected") and lights() == "ff0000")

        rule(2).get_by_label("Last night", exact=True).last.select_option("date"); rule(2).get_by_label("Last night: date").fill("2026-12-14"); settled()
        check("over three nights", ["Off" in night(f"2026-12-{d}") for d in (12, 13, 14, 15)] == [True, True, True, False])
        rule(2).get_by_label("Last night: date").fill("2026-12-01")
        check("an end before its start: told at the row", wait(lambda: "ends before it starts" in rule(2).inner_text()), rule(2).inner_text())
        pg.click("#schedule >> text=Save >> nth=0"); time.sleep(0.6)
        check("Save keeps the editor open and the file as it was", pg.locator("#schedule").count() == 1 and saved() == before)
        rule(2).get_by_label("First night", exact=True).last.select_option("yearly"); settled()
        check("made yearly, its end is too, and may run over New Year", rule(2).get_by_label("Last night", exact=True).last.input_value() == "yearly" and "Off" in night("2026-12-31"), rule(2).inner_text())
        rule(2).get_by_label("Last night", exact=True).last.select_option("none"); settled()
        rule(2).get_by_label("First night", exact=True).last.select_option("holiday"); rule(2).get_by_label("First night: holiday").select_option("christmas"); rule(2).get_by_label("First night: days").fill("2"); rule(2).get_by_label("First night: before or after").select_option("before"); settled()
        check("two days before Christmas", "Off" in night("2026-12-23") and "Holiday" in night("2026-12-24"))
        rule(0).get_by_label("On at").fill("teatime"); check("a time that is none: told at its row", wait(lambda: "teatime" in rule(0).locator(".pv-said").inner_text()))
        rule(0).get_by_label("On at").fill("5pm"); rule(0).get_by_label("Preset").select_option("Green"); rule(0).get_by_label("Note").fill("Green, then \"red\""); settled()
        check("5pm is one", "Green, 5:00 PM" in night("2026-12-12"), night("2026-12-12"))
        rule(1).get_by_label("Delete this exception").click(); settled()
        pg.click("#schedule .pv-main"); wait(lambda: pg.locator("#schedule").count() == 0)
        check("Save: the same file format, comments kept, the status back", saved() == HEAD + "# by hand\ndefault,,,Warm White,16:30,23:00,Every day\n# winter\nrange,*-12-01,*-12-26,Green,17:00,00:30,\"Green, then \"\"red\"\"\"\nholiday,christmas-2,,OFF,,,\n" and pg.locator("#playerView").is_visible(), saved())
        check("the lights follow", wait(lambda: lights() == "000000") and wait(lambda: "Green" in pg.inner_text(".pv-now")), pg.inner_text("#playerView"))
        before = saved()

        edit(); pg.keyboard.press("Escape")
        check("Escape with nothing changed closes it", pg.locator("#schedule").count() == 0)
        edit(); base.get_by_label("Preset").select_option("Holiday"); pg.click("text=Cancel")
        check("Cancel after a change asks first", pg.locator("#schedule").count() == 1 and "not saved" in pg.inner_text(".pv-top"))
        pg.click("text=Discard my changes"); check("discarded", pg.locator("#schedule").count() == 0 and saved() == before)
        edit(); base.get_by_label("Preset").select_option("Holiday"); put(HEAD + "default,,,Left only,,,\n"); settled(); pg.click("#schedule .pv-main")
        check("changed by hand meanwhile: told, not overwritten", wait(lambda: "changed by hand" in pg.inner_text(".pv-top")) and "Left only" in saved())
        if os.environ.get("SHOTS"): pg.screenshot(path=os.path.join(os.environ["SHOTS"], "editor2.png"))
        pg.click("text=Open the changed one"); wait(lambda: pg.locator("#schedule").count() == 1 and base.get_by_label("Preset").input_value() == "Left only"); settled()
        check("the changed one opened, on all day", base.get_by_label("Preset").input_value() == "Left only" and base.get_by_label("On at").get_attribute("placeholder") == "All day" and "All day" in night("2026-12-12"))
        base.get_by_label("Preset").select_option("Holiday"); settled(); put(HEAD + "default,,,Green,,,\n"); pg.click("#schedule .pv-main"); pg.click("text=Save mine over it")
        check("or mine saved over it", wait(lambda: saved() == HEAD + "default,,,Holiday,,,\n"), saved())

        pg.set_viewport_size({"width": 800, "height": 700}); put(HEAD + "default,,,Gone,16:30,23:00,\n" + "range,2027-01-01,thanksgiving+1,Holiday,,,\n"); time.sleep(1); edit()
        check("on a small screen nothing sticks out", pg.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        check("a preset the show hasn't is said, and kept", "Gone (not in the show)" in base.get_by_label("Preset").locator("option").all_inner_texts() and base.get_by_label("Preset").input_value() == "Gone")
        pg.click("text=Cancel"); pg.close(); b.terminate(); b.wait()

        os.remove(fn); os.remove(os.path.join(folder, "schedule.good.csv"))
        b = start_bridge(PORT, ("--player", folder, "--status-port", str(LAN))); pg = open_page(ctx); time.sleep(1)
        pg.click("text=Edit schedule"); pg.wait_for_selector("#schedule"); pg.locator(".pv-rule").first.get_by_label("Preset").select_option("Holiday"); settled(); pg.click("#schedule .pv-main")
        check("no schedule yet: made here, and it plays", wait(lambda: os.path.exists(fn) and saved() == HEAD + "default,,,Holiday,,,\n") and wait(lambda: lights() == "ff0000"))
        check("none of it on the network", [fetch(f"http://127.0.0.1:{LAN}{x}").status for x in ("/player/edit", "/js/schedule.js")] + [fetch(f"http://127.0.0.1:{LAN}{x}", data=b"{}").status for x in ("/player/save", "/player/preview")] == [404] * 4)
        check("nonsense is refused, not fatal", [fetch(f"http://127.0.0.1:{PORT}/player/save", data=x).status for x in (b"nope", b"[]", b'{"rows":[1]}')] == [400] * 3 and fetch(f"http://127.0.0.1:{PORT}/status.json").status == 200)
        check("no errors in the page", errs == [], errs)
        br.close()
except Exception as e:
    import traceback; traceback.print_exc(); fails.append("stopped: %s" % str(e)[:200])
finally:
    if b: b.terminate()
    node.close(); shutil.rmtree(tmp, ignore_errors=True)
print("FAILED:", fails or "none")
