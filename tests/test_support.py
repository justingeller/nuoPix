# Supporting nouPix: the occasional window (never by itself in a test browser; not before 5 days of use and 14 since the
# first; not without 2 minutes of output, while a playlist, a cue or the timeline plays, while typing or with another
# window open), Later (30 days), Support nouPix (the sponsor page, then 180 days), Esc as Later, Don't ask again, all
# kept after a reload; never on a device's page (/app); Settings' Support nouPix (the button, Ask me now and then); the
# update window's line; nothing asked of any other address for any of it.
import os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import CHROME_ARGS, start_bridge, app_error
from playwright.sync_api import sync_playwright
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8280
RP = PORT + 1
SPONSOR = "https://github.com/sponsors/nouled-studio"
DAY = 864e5
fails = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("  " + " ".join(str(detail).split())[:300] if detail != "" else ""), flush=True); ok or fails.append(name)

bridge = start_bridge(PORT)
try:
  with sync_playwright() as pw:
    br = pw.chromium.launch(args=CHROME_ARGS)
    # a screen larger than the window, as on a desk (a window as large as its screen counts as full screen)
    ctx = br.new_context(viewport={"width": 1440, "height": 900}, screen={"width": 2560, "height": 1440})
    outside = []   # every request to anywhere but this computer
    def seen(r):
        if not r.url.startswith(("http://127.0.0.1", "ws://127.0.0.1", "data:", "blob:", "about:")): outside.append(r.url)
    ctx.on("request", seen)
    ctx.route("https://github.com/**", lambda r: r.fulfill(status=200, content_type="text/html", body="<p>sponsors</p>"))
    pg = ctx.new_page()
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if app_error(m) else None)
    pg.goto(f"http://127.0.0.1:{PORT}/"); pg.wait_for_function("window.olm && olm.bridge.connected")
    ev = pg.evaluate
    time.sleep(0.3)
    modal = pg.locator(".modal.support")

    check("the first start counted: one day, the first start now", ev("ui.supportDays") == 1 and abs(ev("Date.now() - ui.supportFirst")) < 60000)
    check("…and nothing asked on the first day", ev("supportWhyNot()") == "new")
    ready = f"(() => {{ ui.supportDays = 5; ui.supportFirst = Date.now() - 15 * {DAY}; ui.supportNext = 0; ui.supportNever = false; supportOut = 120; if (!ui.outputOn) setOutput(true); savePrefs(); }})()"
    ev(ready)
    check("5 days of use, the first 15 days ago, 2 minutes of output: it may ask", ev("supportWhyNot()") == "", ev("supportWhyNot()"))
    time.sleep(16.5)
    check("…but never by itself in a test browser", modal.count() == 0)
    ev("ui.supportDays = 4"); check("4 days of use: not yet", ev("supportWhyNot()") == "new")
    ev(f"(() => {{ ui.supportDays = 5; ui.supportFirst = Date.now() - 13 * {DAY}; }})()"); check("the first start 13 days ago: not yet", ev("supportWhyNot()") == "new")
    ev(ready)
    ev("supportOut = 60"); check("less than 2 minutes of output in this session: not yet", ev("supportWhyNot()") == "output")
    ev("(() => { supportOut = 120; setOutput(false); })()"); check("output off: not now", ev("supportWhyNot()") == "output")
    ev("setOutput(true)")
    # (set and asked at once: the playlist's clock lets go of one that isn't in the project)
    w = ev("(() => { const z = olm.project.zones[0]; z._play = { list: 'x', on: true, i: 0, start: 0, done: 0, ended: false }; const a = supportWhyNot(); z._play.on = false; const b = supportWhyNot(); z._play = null; return [a, b]; })()")
    check("a playlist playing: not now; paused: it may", w == ["playlist", ""], w)
    w = ev("(() => { tl.playing = true; const a = supportWhyNot(); tl.playing = false; return a; })()"); check("the timeline playing: not now", w == "timeline", w)
    ev("noteBox('Something else', 'Another window.')"); check("another window open: not now", ev("supportWhyNot()") == "dialog")
    pg.keyboard.press("Escape"); time.sleep(0.2)
    ev("(() => { ui.rightTab = 'settings'; renderRight(); })()"); time.sleep(0.2)
    pg.locator("#rightBody input[type=text], #rightBody input[type=number]").first.focus()
    check("typing in a field: not now", ev("supportWhyNot()") == "busy")
    ev("document.activeElement.blur()")
    check("all clear again", ev("supportWhyNot()") == "", ev("supportWhyNot()"))

    # ---------- the window and its three answers
    ev("supportTick()"); time.sleep(0.2)
    check("the window: Enjoying nouPix?, its text, Don't ask again, Later and Support nouPix", modal.count() == 1 and "Enjoying nouPix?" in modal.inner_text()
          and "GitHub Sponsors" in modal.inner_text() and [b.strip().lower() for b in modal.locator("footer button").all_inner_texts()] == ["don’t ask again", "later", "support noupix"], modal.inner_text()[:200] if modal.count() else "")
    check("…while it shows, it doesn't ask again", ev("supportWhyNot()") == "dialog")
    modal.locator("button", has_text="Later").click(); time.sleep(0.2)
    nxt = ev("(ui.supportNext - Date.now()) / " + str(DAY))
    check("Later: not again for 30 days", modal.count() == 0 and 29.9 < nxt <= 30, nxt)
    pg.reload(); pg.wait_for_function("window.olm && olm.bridge.connected"); time.sleep(0.3)
    check("…kept after a reload", 29.9 < ev("(ui.supportNext - Date.now()) / " + str(DAY)) <= 30 and ev("supportWhyNot()") == "waiting", ev("supportWhyNot()"))
    ev(ready); ev("supportTick()"); time.sleep(0.2)
    pg.keyboard.press("Escape"); time.sleep(0.2)
    check("Esc: as Later", modal.count() == 0 and 29.9 < ev("(ui.supportNext - Date.now()) / " + str(DAY)) <= 30)
    ev(ready); ev("supportTick()"); time.sleep(0.2)
    with pg.expect_popup() as pop: modal.locator("button", has_text="Support nouPix").click()
    p = pop.value; time.sleep(0.3)
    check("Support nouPix: the sponsor page opens", p.url == SPONSOR, p.url)
    p.close()
    nxt = ev("(ui.supportNext - Date.now()) / " + str(DAY))
    check("…then not again for 180 days", modal.count() == 0 and 179.9 < nxt <= 180, nxt)
    ev(ready); ev("supportTick()"); time.sleep(0.2)
    modal.locator("button", has_text="Don’t ask again").click(); time.sleep(0.2)
    pg.reload(); pg.wait_for_function("window.olm && olm.bridge.connected"); time.sleep(0.3)
    check("Don't ask again: never, kept after a reload", ev("ui.supportNever") is True and ev("supportWhyNot()") == "never")

    # ---------- Settings
    ev("(() => { ui.rightTab = 'settings'; showRight(true); renderRight(); })()"); time.sleep(0.3)
    sec = pg.locator("#rightBody .sec", has_text="Support nouPix")
    box = sec.locator("#supportAsk")
    check("Settings: Support nouPix, its sentence, Sponsor on GitHub, Ask me now and then (unticked after Don't ask again)",
          sec.count() == 1 and "If it helps your work" in sec.inner_text() and sec.locator("button", has_text="Sponsor on GitHub").count() == 1 and box.count() == 1 and not box.is_checked())
    box.check(); time.sleep(0.1)
    check("…ticking it asks now and then again", ev("ui.supportNever") is False and ev("JSON.parse(localStorage.getItem('noupix.ui')).supportNever") is False)
    box.uncheck(); time.sleep(0.1)
    check("…unticking it is Don't ask again", ev("ui.supportNever") is True)
    with pg.expect_popup() as pop: sec.locator("button", has_text="Sponsor on GitHub").click()
    p = pop.value; time.sleep(0.3)
    check("…Sponsor on GitHub opens the sponsor page", p.url == SPONSOR, p.url)
    p.close()

    # ---------- the update window's line
    ev("updateDialog('9.9.9', '1.0.0', { body: 'Notes.', assets: [], html_url: 'https://github.com/x' })"); time.sleep(0.2)
    line = pg.locator(".updmodal .updsup")
    check("the update window: one quiet line under the notes, its link to the sponsor page", line.count() == 1 and "nouPix is free." in line.inner_text()
          and line.locator("a").get_attribute("href") == SPONSOR and pg.locator(".updmodal footer .btn").count() >= 2)
    pg.locator(".updmodal button", has_text="Later").click(); time.sleep(0.2)

    # ---------- a device's page: never
    ev(f"(() => {{ remote.cfg = {{ on: true, port: {RP}, password: 'x' }}; remoteConfigure(); }})()")
    pg.wait_for_function("remote.status && remote.status.on", timeout=8000)
    dv = ctx.new_page(); dv.on("pageerror", lambda e: errs.append("device: " + str(e)))
    dv.goto(f"http://127.0.0.1:{RP}/"); dv.click(".role[data-role=programmer]"); dv.fill("#pw", "x"); dv.click("#go")
    dv.wait_for_function("window.olm && remote.loaded", timeout=20000); time.sleep(0.5)
    dv.evaluate(ready.replace("if (!ui.outputOn) setOutput(true); ", "ui.outputOn = true; "))
    dv.evaluate("supportTick()"); time.sleep(0.2)
    dv.evaluate("(() => { ui.rightTab = 'settings'; renderRight(); })()"); time.sleep(0.3)
    check("a device's page (/app): never asks, and no Support nouPix in its Settings", dv.evaluate("supportWhyNot()") == "device" and dv.locator(".modal.support").count() == 0
          and dv.locator("#rightBody .sec", has_text="Support nouPix").count() == 0)
    dv.close()
    ev("(() => { remote.cfg.on = false; remoteConfigure(); })()")

    check("nothing asked of any address but this computer's, other than the sponsor page opened", all(u.startswith(SPONSOR) for u in outside), outside[:5])
    check("no errors in the page", not errs, errs[:3])
    br.close()
finally:
  bridge.terminate()
print("FAILED: " + (", ".join(fails) if fails else "none"))
