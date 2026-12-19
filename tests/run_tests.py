#!/usr/bin/env python3
"""Run nouPix's test suites, one after the other, and print one line per suite.

    python tests/run_tests.py            everything (about 12 minutes)
    python tests/run_tests.py --quick    skip the golden output, soak and fuzz runs (about 5 minutes)
    python tests/run_tests.py groups v05 only the suites named (see SUITES)

Needs: pip install playwright && playwright install chromium
The tests listen on UDP 6454 like an Art-Net node, and on 5568 like an sACN receiver, so quit other Art-Net and
sACN software first.
The golden output test also uses 127.0.0.2 and 127.0.0.3; on macOS add them once per boot with
    sudo ifconfig lo0 alias 127.0.0.2 up && sudo ifconfig lo0 alias 127.0.0.3 up
"""
import json, os, re, socket, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
OUT = tempfile.mkdtemp(prefix="olm-tests-")

def run(args, timeout, env=None):
    """Run a test script; its output goes to a log file. Returns the log's text."""
    run.n = getattr(run, "n", 0) + 1
    log = os.path.join(OUT, "%02d_%s.log" % (run.n, re.sub(r"\W+", "_", args[0])))
    e = dict(os.environ, PYTHONIOENCODING="utf-8", **(env or {}))   # the suites print → and °: UTF-8 on Windows too
    with open(log, "w", encoding="utf-8") as f:
        try: subprocess.run([PY, "-u"] + args, cwd=HERE, stdout=f, stderr=subprocess.STDOUT, timeout=timeout, env=e)
        except subprocess.TimeoutExpired: f.write("\nFAILED: timed out after %d s\n" % timeout)
    return open(log, encoding="utf-8", errors="replace").read()

def counted(text):
    passes = len(re.findall(r"^PASS", text, re.M))
    failed = re.search(r"^FAILED: (.*)$", text, re.M)
    ok = failed is not None and failed.group(1).strip() == "none"
    return ok, "%d pass, failed: %s" % (passes, failed.group(1) if failed else "? (did not finish, see the log)")

def loopbacks_ok():
    for ip in ("127.0.0.2", "127.0.0.3"):
        try: s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind((ip, 0)); s.close()
        except OSError: return False
    return True

def golden():
    if not loopbacks_ok():
        return None, "skipped: 127.0.0.2 / 127.0.0.3 are not available (see the top of this file)"
    ref = os.path.join(HERE, "golden")
    new = os.path.join(OUT, "golden_ABC.json")
    run(["golden.py", os.path.dirname(HERE), new, "8140"], 900)
    t = subprocess.run([PY, "gcompare.py", os.path.join(ref, "golden_A-C.json"), new], cwd=HERE, capture_output=True, text=True).stdout.strip().splitlines()
    abc = t[-1] if t else "no result"
    new_de = os.path.join(OUT, "golden_DE.json")
    run(["golden.py", os.path.dirname(HERE), new_de, "8142"], 900, {"ONLY": "DE", "MORE": "1", "EXTRA": "--disable-accelerated-2d-canvas"})
    try:
        a = dict(json.load(open(os.path.join(ref, "golden_D.json"))), **json.load(open(os.path.join(ref, "golden_E.json"))))
        b = json.load(open(new_de))
        de = "ALL IDENTICAL" if a == b else "DIFFERENT " + str([k for k in a if a.get(k) != b.get(k)])
    except Exception as e: de = "no result (%s)" % e
    return abc == "ALL IDENTICAL" and de == "ALL IDENTICAL", "A-C: %s · D-E: %s" % (abc, de)

def simple(script, port, timeout=900, extra=()):
    return lambda: counted(run([script, str(port), *extra], timeout))

def last_line(script, args, timeout, good):
    def f():
        t = run([script, *args], timeout).strip().splitlines()
        line = t[-1] if t else "no output"
        return good(line), line
    return f

def bridge():
    t = run(["test_bridge.py"], 300)
    want = ["frame without output-on sent: 0", "owner frame sent: 1", "A got takeover: True", "old owner frame dropped: True",
            "after output off, frames: 0", "after owner disconnect, frames: 0", "silent window's frame sent: True",
            "after owner went silent, frames: 0", "a window that answers stays: True", "and drives the lights after 12 s: True"]
    held = re.search(r"held frames in 3 s after stall: (\d+)", t)
    missing = [w for w in want if w not in t] + ([] if held and int(held.group(1)) >= 3 else ["held frames after a stall"])
    return not missing, "output only when on, takeover, frame hold, stop on disconnect or silence" if not missing else "not as expected: " + "; ".join(missing)

def fuzz():
    t = run(["fuzz_ui.py", "8147", "7", "200"], 1200)
    m = re.search(r"^seed.*$", t, re.M)
    line = m.group(0) if m else "did not finish"
    return bool(m) and "errors 0" in line and "still ticking True" in line and "project OK" in line, line

SUITES = [   # name, function, part of --quick
    ("golden", golden, False),
    ("zones", simple("test_zones.py", 8060), True),
    ("e2e", lambda: counted(run(["test_e2e.py"], 900)), True),
    ("fade", last_line("test_fade.py", [], 600, lambda l: l.startswith("PASS")), True),
    ("ui", simple("test_ui.py", 8143, 600), True),
    ("robust", simple("test_robust.py", 8144, 1200), True),
    ("bridge", bridge, True),
    ("bridge2", last_line("test_bridge2.py", ["8145"], 300, lambda l: "ALL PASS" in l), True),
    ("soak", simple("test_soak.py", 8146, 1500, ("30",)), False),
    ("fuzz", fuzz, False),
    ("arrange", simple("test_arrange.py", 8148, 600), True),
    ("groups", simple("test_groups.py", 8149, 900), True),
    ("v05", simple("test_v05.py", 8150, 600), True),
    ("v06", simple("test_v06.py", 8152, 600), True),
    ("video", simple("test_video.py", 8153, 600), True),
    ("examples", simple("make_examples.py", 8154, 600, ("--check",)), True),
    ("options", simple("test_options.py", 8155, 1500), True),
    ("static", simple("test_static.py", 8156, 120), True),
    ("color", simple("test_color.py", 8157, 300), True),
    ("remote", simple("test_remote.py", 8160, 1200), True),
    ("rapp", simple("test_remote_app.py", 8164, 400), True),
    ("http", simple("test_http.py", 8234, 300), True),
    ("rsoak", simple("test_remote_soak.py", 8162, 2400), False),
    ("playlist", simple("test_playlist.py", 8170, 600), True),
    ("16bit", simple("test_16bit.py", 8174, 600), True),
    ("values", simple("test_values.py", 8178, 300), True),
    ("pitch", simple("test_pitch.py", 8224, 300), True),
    ("dot", simple("test_dot.py", 8228, 300), True),
    ("patchmodes", simple("test_patchmodes.py", 8270, 300), True),
    ("madmapper", simple("test_madmapper.py", 8272, 200), True),
    ("paint", simple("test_paint.py", 8276, 200), True),
    ("fxcolors", simple("test_fxcolors.py", 8278, 200), True),
    ("support", simple("test_support.py", 8280, 300), True),
    ("palettes", simple("test_palettes.py", 8284, 300), True),
    ("showtiles", simple("test_showtiles.py", 8286, 200), True),
    ("shots", simple("test_shots.py", 8232, 300), True),
    ("midi", simple("test_midi.py", 8182, 400), True),
    ("ctlin", simple("test_ctlin.py", 8288, 300), True),
    ("macros", simple("test_macros.py", 8184, 400), True),
    ("links", simple("test_links.py", 8186, 400), True),
    ("bay", simple("test_bay.py", 8188, 400), True),
    ("midirep", simple("test_midi_report.py", 8222, 400), True),
    ("flash", simple("test_flash.py", 8226, 300), True),
    ("sceneswin", simple("test_scenes_window.py", 8190, 400), True),
    ("look", simple("test_look.py", 8192, 400), True),
    ("frames", simple("test_frames.py", 8201, 300), True),
    ("drag", simple("test_drag.py", 8202, 300), True),
    ("xfade", simple("test_xfade.py", 8204, 300), True),
    ("update", simple("test_update.py", 8206, 200), True),
    ("effects", simple("test_effects.py", 8208, 300), True),
    ("ndi", simple("test_ndi.py", 8212, 300), True),
    ("omt", simple("test_omt.py", 8214, 300), True),
    ("share", simple("test_share.py", 8296, 300), True),
    ("sacn", simple("test_sacn.py", 8220, 300), True),
    ("tempo", simple("test_tempo.py", 8236, 300), True),
    ("audiofx", simple("test_audiofx.py", 8238, 300), True),
    ("touch", simple("test_touch.py", 8240, 300), True),
    ("wled", simple("test_wled.py", 8242, 200), True),
    ("ddp", simple("test_ddp.py", 8250, 200), True),
    ("discovery", simple("test_discovery.py", 8266, 120), True),
    ("videoin", simple("test_videoin.py", 8268, 300), True),
    ("keep", simple("test_keep.py", 8252, 200), True),
    ("panels", simple("test_panels.py", 8254, 120), True),
    ("side", simple("test_scenes_side.py", 8256, 180), True),
    ("cues", simple("test_cues.py", 8258, 200), True),
    ("timeline", simple("test_timeline.py", 8260, 300), True),
    ("tlkeys", simple("test_timeline_keys.py", 8262, 300), True),
    ("tlmore", simple("test_timeline_more.py", 8264, 300), True),
    ("startup", simple("test_startup.py", 8216, 300), True),
    ("schedule", simple("test_schedule.py", 0, 60), True),
    ("player", simple("test_player.py", 8280, 300), True),
    ("schededit", simple("test_schedule_edit.py", 8284, 300), True),
    ("recfile", simple("test_recfile.py", 0, 120), True),
    ("recording", simple("test_recording.py", 8292, 400), True),
    ("trigger", simple("test_trigger.py", 8298, 200), True),
    ("recdirs", simple("test_recdirs.py", 8311, 120), True),
    ("loop", simple("test_loop.py", 8313, 400), True),
    ("media", simple("test_media.py", 8218, 400), True),
    ("stability", simple("test_stability.py", 8210, 900, ("5",)), False),
    ("profile", last_line("test_profile_move.py", [], 60, lambda l: "ALL PASS" in l), True),
]

if __name__ == "__main__":
    try: sys.stdout.reconfigure(errors="replace")   # a console that can't show → or ° (Windows) shows ? instead of crashing
    except (AttributeError, ValueError): pass
    args = sys.argv[1:]
    quick = "--quick" in args
    names = [a for a in args if not a.startswith("--")]
    if "--midi" in args:   # a change to MIDI, the macros or the MIDI window only: their suites, and the page's files
        names = names or ["static", "midi", "ctlin", "macros", "links", "bay", "midirep", "flash"]
    todo = [s for s in SUITES if (s[0] in names if names else (s[2] or not quick))]
    print("Logs in", OUT)
    bad = 0
    for name, fn, _ in todo:
        t0 = time.time()
        ok, line = fn()
        bad += ok is False
        print("%-8s %-4s %5.0f s  %s" % (name, "ok" if ok else "SKIP" if ok is None else "FAIL", time.time() - t0, line[:220]), flush=True)
    print("ALL PASS" if not bad else "%d suite(s) failed" % bad)
    sys.exit(1 if bad else 0)
