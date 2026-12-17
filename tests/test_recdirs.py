# Where recordings and exports go: Documents/JGPix/Recordings and Documents/JGPix/Exports at first (in a home of the
# test's own, so the real Documents is never touched), made when the Record window opens; the folder buttons beside
# Folder and Exports to (the computer's own window, answered by NOUPIX_CHOOSE_FOLDER here), what they choose kept after
# a reload; recordings and .fseq and .scn exports going to the folders chosen; Cancel changing nothing.
import os, sys, time, json, shutil, subprocess, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import CHROME_ARGS, FakeNode, bridge_script, WEFT
from playwright.sync_api import sync_playwright
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8299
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
SHOW = """(() => { const p = blankProject('Wall'); p.settings.compW = 200; p.settings.compH = 50; p.settings.fade = 0;
  const L = newLayer('b-solid'); L.params['b-solid'] = { color: [1, 0.5, 0, 1] };
  p.zones = [newZone({ name: 'All', x: 0, y: 0, w: 200, h: 50, layers: [L] })]; p.controllers = [newController({ name: 'North', ip: '127.0.0.1', startUniverse: 0 })];
  p.fixtures = [newFixture('line', { x1: 80, y1: 25, x2: 120, y2: 25, pixels: 4 })];
  return p; })()"""

H = tempfile.mkdtemp(prefix="noupix-recdirs-")
DOCS = os.path.join(H, "Documents", "JGPix")
REC, OUT = os.path.join(DOCS, "Recordings"), os.path.join(DOCS, "Exports")
OTHER_REC, OTHER_OUT = os.path.join(H, "Show recordings"), os.path.join(H, "For the PixLite")
ANSWER = os.path.join(H, "answer")   # what the folder window answers next (the bridge reads it through a wrapper)
env = {k: v for k, v in os.environ.items() if k not in ("NOUPIX_RECORDINGS_DIR", "NOUPIX_EXPORTS_DIR")}
env.update(HOME=H, USERPROFILE=H, NOUPIX_STARTUP_FILE=os.path.join(H, "startup.noupix"), NOUPIX_MEDIA_DIR=os.path.join(H, "media"))
# The bridge runs in a small wrapper that answers the folder window from ANSWER, so each step can choose another folder.
wrap = os.path.join(H, "bridge.py")
open(wrap, "w").write(f"""import os, runpy, sys
sys.path.insert(0, {os.path.dirname(bridge_script(WEFT))!r})
import recording
def ask(start, prompt):
    a = open({ANSWER!r}).read()
    open({ANSWER!r} + '.asked', 'w').write(start + '\\n' + prompt)
    return a or None
recording.choose_folder = ask
sys.argv = [{bridge_script(WEFT)!r}] + sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
""")
open(ANSWER, "w").write("")
b = subprocess.Popen([sys.executable, wrap, "--no-browser", "--bind-port", "0", "--port", str(PORT)], stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
node = FakeNode(); time.sleep(0.8)
asked = lambda: open(ANSWER + ".asked").read().split("\n") if os.path.exists(ANSWER + ".asked") else None
try:
    with sync_playwright() as p:
        br = p.chromium.launch(args=CHROME_ARGS); pg = br.new_page(); ev = pg.evaluate
        pg.goto(f"http://127.0.0.1:{PORT}/"); pg.wait_for_function("window.olm && olm.bridge && olm.bridge.hello", timeout=20000)
        ev("localStorage.removeItem('noupix.ui')")
        ev(f"olm.loadProject({SHOW}); project.fixtures.forEach(f => assign(f.id, project.controllers[0], 0)); computePatch(); commit()")
        idle = lambda t=30: wait(lambda: not ev("recOn()"), t)

        # ---------- the defaults
        pg.click("#btnRec"); pg.click(".recmodal >> text=Live")
        dirIn = pg.locator(".recmodal [aria-label=Folder]")
        wait(lambda: dirIn.get_attribute("placeholder") == REC)
        check("Folder: Documents/JGPix/Recordings at first, made when the window opens", dirIn.get_attribute("placeholder") == REC and os.path.isdir(REC), dirIn.get_attribute("placeholder"))
        pick = pg.locator(".recmodal .recrow:has([aria-label=Folder]) button[aria-label='Choose the recordings folder']")
        check("a folder button beside it, with its icon", pick.count() == 1 and pick.locator("svg.li").count() == 1)
        pg.fill(".recmodal [aria-label=Name]", "Evening"); pg.click(".recmodal footer .primary"); time.sleep(1.2); ev("recStop()"); idle()
        check("a recording goes there", wait(lambda: os.path.exists(os.path.join(REC, "Evening.npxrec"))), os.listdir(REC))

        # ---------- Export: Documents/JGPix/Exports
        pg.click("#btnRec"); row = pg.locator(".recone", has_text="Evening"); row.wait_for(timeout=5000)
        row.locator("button", has_text="Export").click()
        outIn = pg.locator(".recmodal [aria-label='Exports folder']"); outIn.wait_for(timeout=5000)
        check("Exports to: Documents/JGPix/Exports at first", outIn.get_attribute("placeholder") == OUT, outIn.get_attribute("placeholder"))
        check("a folder button beside it", pg.locator(".recmodal button[aria-label='Choose the exports folder'] svg.li").count() == 1)
        pg.locator(".recexp button.primary", has_text="Export").click()
        check(".fseq and its table go to Exports, not beside the recording", wait(lambda: os.path.exists(os.path.join(OUT, "Evening.fseq")) and os.path.exists(os.path.join(OUT, "Evening channels.csv")))
              and not os.path.exists(os.path.join(REC, "Evening.fseq")), os.listdir(DOCS))
        check("…and the window says where", wait(lambda: OUT in pg.inner_text(".recexp")), pg.inner_text(".recexp"))

        # ---------- choosing another exports folder
        os.makedirs(OTHER_OUT); open(ANSWER, "w").write(OTHER_OUT)
        pg.click(".recmodal button[aria-label='Choose the exports folder']")
        wait(lambda: outIn.input_value() == OTHER_OUT)
        check("the exports folder button: the window opens at Exports, and the folder chosen is filled in", outIn.input_value() == OTHER_OUT and asked() and asked()[0] == OUT, asked())
        pg.locator(".recmore .seg button", has_text="PixLite").click(); b2 = pg.locator(".recexp button.primary", has_text="Export"); b2.wait_for(timeout=5000); b2.click()
        check("a .scn goes to the folder chosen", wait(lambda: os.path.exists(os.path.join(OTHER_OUT, "Evening.scn"))), os.listdir(OTHER_OUT))

        # ---------- choosing another recordings folder; Cancel
        os.makedirs(OTHER_REC); open(ANSWER, "w").write(OTHER_REC)
        pick.click(); wait(lambda: dirIn.input_value() == OTHER_REC)
        check("the recordings folder button: the folder chosen, the list of that folder", dirIn.input_value() == OTHER_REC and wait(lambda: "None in this folder yet" in pg.inner_text(".reclist")))
        open(ANSWER, "w").write(""); pick.click(); time.sleep(0.5)
        check("Cancel in the folder window changes nothing", dirIn.input_value() == OTHER_REC)
        pg.fill(".recmodal [aria-label=Name]", "Late"); pg.click(".recmodal footer .primary"); time.sleep(1.0); ev("recStop()"); idle()
        check("a recording goes to the folder chosen", wait(lambda: os.path.exists(os.path.join(OTHER_REC, "Late.npxrec"))))

        # ---------- kept
        pg.reload(); pg.wait_for_function("window.olm && olm.bridge && olm.bridge.hello", timeout=20000)
        check("both folders kept after a reload", ev("[ui.recDir, ui.recOut]") == [OTHER_REC, OTHER_OUT], ev("[ui.recDir, ui.recOut]"))
        pg.click("#btnRec"); pg.locator(".recone", has_text="Late").wait_for(timeout=5000)
        check("…and the window opens on them", pg.locator(".recmodal [aria-label=Folder]").input_value() == OTHER_REC)
        br.close()
finally:
    b.kill(); node.close(); shutil.rmtree(H, ignore_errors=True)
print("FAILED:", fails or "none")
