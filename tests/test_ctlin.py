# OSC and DMX in: other programs and lighting desks drive nouPix as MIDI controllers do. Real UDP packets go to a real
# bridge: OSC messages and bundles on its OSC port, ArtDmx on its Art-Net port, E1.31 on its sACN port (NOUPIX_SACN_IN_PORT).
# Checked: the bridge's readers; OSC's own addresses (master, blackout, zones, scenes by name and number, next, stop,
# playlists started and stepped, a cue list's GO firing cue after cue, Back, timelines); an OSC address learnt and mapped,
# a press with no value; DMX in (the first packet moving nothing, a mapped channel, Pickup, another universe left alone,
# learning the channel moved most, sACN, nouPix's own sACN ignored, the desk going quiet); MIDI onto a cue list's GO and a
# playlist's next step; the Control window (off: three ways in, the inputs' sections, the filter by protocol, the colours,
# the addresses' help, Turn off); files and their repair; the mappings' file with every protocol.
import os, sys, time, json, socket, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from harness import CHROME_ARGS, start_bridge, app_error, FAKE_MIDI
import noupix as N
from playwright.sync_api import sync_playwright
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8288
OSC = PORT + 1000
SACN = PORT + 1001
os.environ["NOUPIX_SACN_IN_PORT"] = str(SACN)
fails = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("  " + " ".join(str(detail).split())[:300] if detail != "" else ""), flush=True); ok or fails.append(name)
def settle(t=0.3): time.sleep(t)

# ---------- the bridge's readers, on their own
m = N.osc_message("/fader/3", 0.5, 3, "hi", True, False)
check("OSC: a message with a float, an int, a string, true and false", N.parse_osc(m) == [("/fader/3", [0.5, 3, "hi", True, False])], N.parse_osc(m))
bundle = b"#bundle\x00" + b"\x00" * 8
for x in (N.osc_message("/a", 1.0), N.osc_message("/b")):
    bundle += struct.pack(">i", len(x)) + x
check("OSC: a bundle gives each of its messages; no arguments is an empty list", N.parse_osc(bundle) == [("/a", [1.0]), ("/b", [])], N.parse_osc(bundle))
check("OSC: what is no OSC, or cut short, gives nothing", N.parse_osc(b"hello") == [] and N.parse_osc(b"/x\x00\x00,f\x00\x00") == [])
dmx = N.ARTNET_ID + struct.pack("<H", N.OP_DMX) + bytes((0, 14, 0, 0, 0x23, 0x01)) + struct.pack(">H", 4) + bytes((1, 2, 3, 4))
check("Art-Net: an ArtDmx's universe (net, sub-net and universe) and channels", N.parse_artdmx(dmx) == (0x123, bytes((1, 2, 3, 4))), N.parse_artdmx(dmx))
pk = N.sacn_packet(5, bytes((9, 8, 7)), 1)
check("sACN: a data packet's universe, one lower as nouPix counts, and channels", N.parse_sacn(pk) == (4, bytes((9, 8, 7))), N.parse_sacn(pk))
check("sACN: a stream that ends, and preview data, are left alone",
      N.parse_sacn(N.sacn_packet(5, bytes(3), 1, options=0x40)) is None and N.parse_sacn(N.sacn_packet(5, bytes(3), 1, options=0x80)) is None)

u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
def osc(addr, *a): u.sendto(N.osc_message(addr, *a), ("127.0.0.1", OSC))
def artdmx(port, uni, vals):
    u.sendto(N.ARTNET_ID + struct.pack("<H", N.OP_DMX) + bytes((0, 14, 0, 0, uni & 255, uni >> 8)) + struct.pack(">H", 512) + bytes(vals).ljust(512, b"\x00"), ("127.0.0.1", port))
def sacn(uni, vals, own=False):
    p = bytearray(N.sacn_packet(uni + 1, bytes(vals).ljust(512, b"\x00"), 1))
    if not own: p[22:38] = b"desk-cid-0000000"   # another source than this computer's nouPix
    u.sendto(bytes(p), ("127.0.0.1", SACN))

bridge = start_bridge(PORT)
try:
  with sync_playwright() as pw:
    br = pw.chromium.launch(args=CHROME_ARGS); ctx = br.new_context(viewport={"width": 1440, "height": 950}); ctx.add_init_script(FAKE_MIDI)
    pg = ctx.new_page()
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if app_error(m) else None)
    pg.goto(f"http://127.0.0.1:{PORT}/"); pg.wait_for_function("window.olm && olm.bridge.connected")
    ev = pg.evaluate
    ev("""(() => { const p = blankProject('Ctl'); p.fixtures.push(newFixture('line', { x1: 100, y1: 300, x2: 900, y2: 300, pixels: 20 }));
      const z = p.zones[0]; z.name = 'Main'; z.layers = [newLayer('b-bars')];
      z.scenes = [{ id: 's1', name: 'Bars', fade: 0, layers: [newLayer('b-bars')] }, { id: 's2', name: 'Strobe Hit', fade: 0, layers: [newLayer('b-rainbow')] },
        { id: 's3', name: 'Third', fade: 0, layers: [newLayer('b-bars')] }];
      z.playlists = [newPlaylist({ id: 'pl1', name: 'Show', steps: [newStep('s1', 60), newStep('s2', 60), newStep('s3', 60)] })];
      const L = newCueList({ id: 'cl1', name: 'Main show' });
      L.cues = ['s1', 's2', 's3'].map((s, i) => newCue({ num: String(i + 1), name: 'Q' + (i + 1), actions: [newCueAction(z.id, { scene: s, fade: 0 })] }));
      p.cueLists = [L];
      olm.loadProject(JSON.parse(JSON.stringify(p, replacer))); })()""")
    settle(0.4)
    Z = "project.zones[0]"

    # ---------- the window, off
    with pg.expect_popup() as pi: pg.click("#btnMidi")
    W = pi.value; W.set_viewport_size({"width": 1280, "height": 800}); settle(0.6)
    W.on("pageerror", lambda e: errs.append(str(e)))
    ev("setMidiOn(false)"); settle(0.4)
    offb = W.locator(".midipanel.off button").all_inner_texts()
    check("off, the Control window offers MIDI, OSC and DMX in", [t.strip().lower() for t in offb] == ["turn midi on", "turn osc on", "turn dmx in on"], offb)
    check("its title says Control", W.inner_text(".mwtitle").strip() == "Control")
    W.locator(".midipanel.off button", has_text="Turn OSC on").click(); settle(0.5)
    check("Turn OSC on: the window opens on its inputs, MIDI off, OSC on", ev("ui.oscOn && !ui.midiOn") and W.locator(".cin.p-osc").count() == 1
          and "turn midi on" in W.inner_text(".mports").lower())
    ev(f"setCtlIn({{ oscPort: {OSC} }})"); pg.wait_for_function(f"ctlin.osc.on && ctlin.osc.port === {OSC}", timeout=5000); settle(0.3)
    check("the bridge listens on the port set, and the window says where to send", f"port {OSC}" in W.inner_text(".cin.p-osc"), W.inner_text(".cin.p-osc"))

    # ---------- OSC's own addresses
    osc("/noupix/master", 0.25); settle()
    check("/noupix/master 0.25 sets the master", abs(ev("project.settings.master") - 0.25) < 1e-6, ev("project.settings.master"))
    osc("/noupix/master", 1.0); osc("/noupix/blackout"); settle()
    check("/noupix/blackout with no value turns it on", ev("ui.blackout") is True)
    osc("/noupix/blackout", 0); settle()
    check("/noupix/blackout 0 turns it off", ev("ui.blackout") is False)
    osc("/noupix/zone/Main/level", 0.5); settle()
    check("/noupix/zone/Main/level 0.5 sets the zone's level", abs(ev(f"{Z}.opacity") - 0.5) < 1e-6)
    osc("/noupix/zone/main/scene", "strobe hit"); settle()
    check("a scene by its name, in any case", ev(f"{Z}.scene") == "s2")
    osc("/noupix/zone/1/scene", 3); settle()
    check("a zone and a scene by their numbers from 1", ev(f"{Z}.scene") == "s3")
    osc("/noupix/zone/Main/scene/Bars"); settle()
    check("a scene in the address", ev(f"{Z}.scene") == "s1")
    osc("/noupix/zone/Main/next"); settle()
    check("next plays the scene after", ev(f"{Z}.scene") == "s2")
    osc("/noupix/zone/Main/next", 0); settle()
    check("a trigger let go (value 0) does nothing", ev(f"{Z}.scene") == "s2")
    osc("/noupix/zone/Main/playlist/Show/next"); settle()
    check("a playlist's next step starts it when it isn't playing", ev(f"playingList({Z}) && {Z}._play.on && {Z}.scene === 's1'"), ev(f"{Z}.scene"))
    osc("/noupix/zone/Main/playlist/Show/next"); settle()
    check("and plays the next step when it is", ev(f"{Z}.scene") == "s2" and ev(f"{Z}._play.on"))
    osc("/noupix/zone/Main/playlist/Show", 0); settle()
    check("a playlist with 0 pauses", not ev(f"{Z}._play.on"))
    for i, want in enumerate(["s1", "s2", "s3"]):
        osc("/noupix/cue/Main show/go"); settle(0.35)
        if want != ev(f"{Z}.scene"): break
    check("a cue list's GO, again and again, fires one cue after another", ev(f"{Z}.scene") == "s3", ev(f"{Z}.scene"))
    st = ev("cueState(project.cueLists[0]).standby")
    osc("/noupix/cue/1/back"); settle()
    check("Back puts the cue before on standby (the list by its number)", ev("cueState(project.cueLists[0]).standby") != st)
    osc("/noupix/zone/Main/stop"); settle(0.2)
    check("stop fades the zone out", ev(f"!!{Z}._stopping || !{Z}.scene"))
    log = ev("JSON.stringify(midi.log.slice(0, 20).map(e => [e.text, e.to, e.note]))")
    osc("/noupix/nothing"); settle()
    check("an address it doesn't know says so in the monitor", "Nothing called nothing" in ev("midi.log[0].note"), ev("midi.log[0].note"))
    osc("/noupix/zone/Nope/level", 1); settle()
    check("a zone that isn't there says so", "No zone called Nope" in ev("midi.log[0].note"))

    # ---------- an address learnt
    ev("midiSetLearn(true)"); osc("/fader/3", 0.6); settle(0.4)
    check("learning: an address sent is the control waiting", ev("midi.learn.pending") == "osc:/fader/3")
    W.locator(".mmap.new .mk").wait_for(timeout=3000)
    check("it shows at the top of the list", "OSC /fader/3" in W.inner_text(".mmap.new .mk"))
    col = W.evaluate("getComputedStyle(document.querySelector('.mmap.new .mk')).color")
    check("cyan, not MIDI's yellow", col in ("rgb(63, 208, 255)", "rgb(0, 112, 143)"), col)
    ev(f"midiLearnTarget('z:' + {Z}.id)"); ev("midiSetLearn(false)"); settle()
    check("clicked onto Main's level: mapped", ev("project.midi.maps.some(w => w.key === 'osc:/fader/3' && w.to === 'z:' + project.zones[0].id)"))
    ev(f"setZoneOpacity({Z}, 0.6)"); osc("/fader/3", 0.6); settle(0.2); osc("/fader/3", 0.3); settle()
    check("the address moves the level (Pickup: from where it is)", abs(ev(f"{Z}.opacity") - 0.3) < 1e-6, ev(f"{Z}.opacity"))
    ev(f"midiAddMap('osc:/qlab/next', 'nx:' + {Z}.id)"); ev(f"goScene({Z}, {Z}.scenes[0])"); settle()
    osc("/qlab/next"); settle(); osc("/qlab/next"); settle()
    check("an address with no value is a press: twice, two scenes on", ev(f"{Z}.scene") == "s3", ev(f"{Z}.scene"))
    ev(f"midiAddMap('osc:/btn/go', 'cl:cl1')"); ev("cueStop(project.cueLists[0]); cueStandby(project.cueLists[0], project.cueLists[0].cues[0])")
    osc("/btn/go", 1.0); settle(0.1); osc("/btn/go", 0.0); settle(0.3); osc("/btn/go", 1.0); settle(0.1); osc("/btn/go", 0.0); settle(0.3)
    check("a TouchOSC button (1 then 0) on a cue list's GO: two presses, two cues", ev(f"{Z}.scene") == "s2", ev(f"{Z}.scene"))

    # ---------- MIDI onto a cue list and a playlist's next step
    ev("setMidiOn(true)"); settle(0.3)
    ev("midiAddMap('midi:K:1:note:40', 'clb:cl1'); midiAddMap('midi:K:1:note:41', 'pn:' + project.zones[0].id + ':pl1')")
    ev(f"pausePlaylist({Z}); goScene({Z}, {Z}.scenes[2])"); settle()
    ev("midiIn({ port: 'K', ch: 1, type: 'on', num: 41, val: 127 }); midiIn({ port: 'K', ch: 1, type: 'off', num: 41, val: 0 })"); settle()
    check("a pad on a playlist's next step: it plays", ev(f"playingList({Z}) && {Z}._play.on"))
    s0 = ev(f"{Z}.scene")
    ev("midiIn({ port: 'K', ch: 1, type: 'on', num: 41, val: 127 }); midiIn({ port: 'K', ch: 1, type: 'off', num: 41, val: 0 })"); settle()
    check("pressed again: the next step", ev(f"{Z}.scene") != s0)
    sb = ev("cueState(project.cueLists[0]).standby")
    ev("midiIn({ port: 'K', ch: 1, type: 'on', num: 40, val: 127 })"); settle()
    check("a pad on a cue list's Back", ev("cueState(project.cueLists[0]).standby") != sb)
    targets = W.evaluate("[...document.querySelectorAll('.mmap select.mtarget')[0].options].map(o => o.textContent)")
    check("the targets offer a cue list's GO and Back, and a playlist's next step", "Main show · GO" in targets and "Main show · Back" in targets and "Main · Show · next step" in targets, [t for t in targets if "Show" in t])

    # ---------- DMX in, Art-Net
    bp = ev("bridge.hello.bindPort")
    ev("setCtlIn({ dmxInOn: true, dmxInProto: 'artnet', dmxInUni: 2 })"); pg.wait_for_function("ctlin.dmx.on", timeout=5000)
    ev("midiAddMap('dmx:2:5', 'master'); project.midi.maps.find(w => w.key === 'dmx:2:5').takeover = 'jump'; midiSetMaster(1)")
    v = [0] * 512; v[4] = 64
    artdmx(bp, 2, v); settle(0.4)
    check("the desk's first packet moves nothing: it says where everything is", ev("project.settings.master") == 1 and ev("ctlin.dmxVals[4]") == 64)
    pg.wait_for_function("ctlin.dmx.live", timeout=3000)
    check("the window says it receives, and from where", "Receiving from 127.0.0.1" in W.inner_text(".cin.p-dmx"), W.inner_text(".cin.p-dmx"))
    v[4] = 128; artdmx(bp, 2, v); settle(0.4)
    check("a mapped channel moved: the master follows (Jump)", abs(ev("project.settings.master") - 128 / 255) < 1e-6, ev("project.settings.master"))
    artdmx(bp, 3, [255] * 512); settle(0.3)
    check("another universe is left alone", abs(ev("project.settings.master") - 128 / 255) < 1e-6)
    # a program on this computer (QLC+ to 127.0.0.1): a desk, not nouPix's own packets
    own = N.ARTNET_ID + struct.pack("<H", N.OP_DMX) + bytes((0, 14, 0, 0, 2, 0)) + struct.pack(">H", 512)
    q = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); q.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    vq = list(v); vq[4] = 200; q.sendto(own + bytes(vq), ("127.0.0.1", bp)); settle(0.4)
    check("a program on this computer (QLC+ to 127.0.0.1) is heard", abs(ev("project.settings.master") - 200 / 255) < 1e-6, ev("project.settings.master"))
    q.close()
    ev("setCtlIn({ dmxInUni: 1 })"); settle(0.3)
    for _ in range(3): artdmx(bp, 2, v); settle(0.3)
    pg.wait_for_function("(ctlin.dmx.others || []).length > 0", timeout=4000)
    check("listening on the wrong universe: the window says where Art-Net arrives", "arriving on universe 2 from 127.0.0.1" in W.inner_text(".cin.p-dmx"), W.inner_text(".cin.p-dmx"))
    W.locator(".cin.p-dmx .cother button").click(); settle(0.5)
    check("its button listens there", ev("ui.dmxInUni") == 2)
    for _ in range(2): artdmx(bp, 2, v); settle(0.3)
    ev(f"midiAddMap('dmx:2:6', 'z:' + {Z}.id); setZoneOpacity({Z}, 1)"); v[5] = 30; artdmx(bp, 2, v); settle(0.3)
    check("Pickup: a desk fader far from the level moves nothing", ev(f"{Z}.opacity") == 1)
    v[5] = 255; artdmx(bp, 2, v); settle(0.3); v[5] = 100; artdmx(bp, 2, v); settle(0.3)
    check("once it reaches it, the level follows", abs(ev(f"{Z}.opacity") - 100 / 255) < 1e-6, ev(f"{Z}.opacity"))
    ev("midiSetLearn(true)"); v[9] = 40; v[10] = 200; artdmx(bp, 2, v); settle(0.4)
    check("learning: of the channels moved together, the one moved most waits", ev("midi.learn.pending") == "dmx:2:11", ev("midi.learn.pending"))
    ev("midiLearnTarget('xf'); midiSetLearn(false)")
    check("learnt onto the X-Fader", ev("project.midi.maps.some(w => w.key === 'dmx:2:11' && w.to === 'xf')"))
    nlog = ev("midi.log.length"); vv = list(v); vv[300] = 5; artdmx(bp, 2, vv); settle(0.3)
    check("a channel that drives nothing: one quiet line in the monitor", ev("midi.log[0].note") == "not mapped" and ev("midi.controls.has('dmx:2:301')") is False)

    # ---------- DMX on things played: where it fires, a fader already up, picking by value
    ev("setCtlIn({ dmxInUni: 2 })"); settle(0.3)
    def send(ch, val):
        v[ch - 1] = val; artdmx(bp, 2, v); settle(0.35)
    ev(f"goScene({Z}, {Z}.scenes[0])"); send(20, 255)
    ev(f"midiAddMap('dmx:2:20', 'nx:' + {Z}.id)"); s0 = ev(f"{Z}.scene"); send(20, 250)
    check("a desk fader already up when mapped is no fresh press: nudged, nothing plays", ev(f"{Z}.scene") == s0)
    send(20, 0); send(20, 200)
    check("down and up again past 128: the next scene", ev(f"{Z}.scene") != s0)
    s1 = ev(f"{Z}.scene"); send(20, 115)
    check("a slow fade back just under 128 doesn't play again (a margin of 25)", ev(f"{Z}.scene") == s1)
    send(20, 160); send(20, 90); send(20, 140)
    check("below the margin and up again: it plays again", ev(f"{Z}.scene") != s1)
    ev(f"midiAddMap('dmx:2:21', 'sc:' + {Z}.id + ':s1'); goScene({Z}, {Z}.scenes[2])"); settle(0.2)
    ev("ui.midiView = 'list'; ui.ctlShow = 'all'; updateMidiUI()"); settle(0.4)
    row = W.locator(".mmap", has_text="DMX U2 · ch 21")
    check("a DMX mapping on a scene says where it fires, 128 at first", row.locator(".mat input").input_value() == "128", row.inner_text())
    row.locator(".mat input").fill("255"); row.locator(".mat input").press("Tab"); settle(0.4)
    check("typed 255: kept on the mapping", ev("project.midi.maps.find(w => w.key === 'dmx:2:21').at") == 255)
    send(21, 254)
    check("at 255 it doesn't play at 254", ev(f"{Z}.scene") == "s3")
    send(21, 255)
    check("only at full", ev(f"{Z}.scene") == "s1")
    ev(f"goScene({Z}, {Z}.scenes[2])"); send(21, 240); send(21, 255)
    check("and again only once it has gone down past its margin (230)", ev(f"{Z}.scene") == "s3")
    send(21, 100); send(21, 255)
    check("down and back to full: it plays", ev(f"{Z}.scene") == "s1")
    ev(f"midiAddMap('dmx:2:22', 'sv:' + {Z}.id)"); send(22, 2)
    check("scene by value: value 2 plays the second scene", ev(f"{Z}.scene") == "s2")
    send(22, 0)
    check("0 picks nothing: it stays", ev(f"{Z}.scene") == "s2")
    send(22, 3)
    check("value 3, the third", ev(f"{Z}.scene") == "s3")
    ev("midiSetMap(project.midi.maps.find(w => w.key === 'dmx:2:22').id, { step: 5 })"); send(22, 7)
    check("in steps of 5: 6–10 is the second", ev(f"{Z}.scene") == "s2")
    send(22, 9)
    check("a value in the same step plays nothing again", ev(f"{Z}.scene") == "s2" and ev("project.midi.maps.find(w => w.key === 'dmx:2:22').step") == 5)
    hw = W.locator(".mmap", has_text="DMX U2 · ch 22").inner_text()
    check("its row offers Value = number and Steps of 5", "Value = number" in hw and "Steps of 5" in hw, hw)
    ev("midiAddMap('dmx:2:23', 'cv:cl1')"); send(23, 2)
    check("cue by value: value 2 plays cue 2", ev(f"{Z}.scene") == "s2" and ev("cueOf(project.cueLists[0], cueState(project.cueLists[0]).cur).num") == "2")
    ev(f"midiAddMap('dmx:2:24', 'pv:' + {Z}.id + ':pl1')"); send(24, 3)
    check("step by value: value 3 plays the playlist's third step", ev(f"{Z}.scene") == "s3" and ev(f"playingList({Z}) && {Z}._play.on && {Z}._play.i") == 2)
    tg = W.evaluate("[...document.querySelectorAll('.mmap select.mtarget')].pop().innerText")
    check("the targets offer scene, cue and step by value", "scene by value" in tg and "cue by value" in tg and "step by value" in tg)
    ev(f"midiAddMap('dmx:2:25', 'nx:' + {Z}.id)")
    allv = list(v); allv[24] = 255
    ev(f"ctlInMessage({{ t: 'dmxin', uni: 2, from: '127.0.0.1', all: {json.dumps(allv)} }})"); v[24] = 255
    s2 = ev(f"{Z}.scene"); send(25, 250)
    check("the desk connecting with a fader up: nudged, nothing plays", ev(f"{Z}.scene") == s2)
    fixed = ev("JSON.stringify(fixMidi({ maps: [{ key: 'dmx:1:1', to: 'master', at: 255, step: 5 }, { key: 'dmx:1:2', to: 'master', at: 900, step: 3 }] }).maps.map(w => [w.at, w.step]))")
    check("files keep where it fires and steps of 5; their repair drops what is none", json.loads(fixed) == [[255, 5], [None, None]], fixed)

    # ---------- DMX in, sACN
    ev("setCtlIn({ dmxInProto: 'sacn', dmxInUni: 6 })"); settle(0.5)
    check("sACN: the universe shown as the desk counts it, from 1", W.locator(".cin.p-dmx input[aria-label='DMX in universe']").input_value() == "7")
    ev("midiAddMap('dmx:6:1', 'master'); project.midi.maps.find(w => w.key === 'dmx:6:1').takeover = 'jump'")
    sacn(6, [0]); settle(0.3); sacn(6, [51]); settle(0.4)
    check("an sACN desk on universe 7 moves the master", abs(ev("project.settings.master") - 0.2) < 1e-6, ev("project.settings.master"))
    sacn(6, [255], own=True); settle(0.3)
    check("nouPix's own sACN (its CID) is never taken as a desk's", abs(ev("project.settings.master") - 0.2) < 1e-6)
    time.sleep(3.6)
    check("the desk gone quiet: its values held, the window says so", ev("ctlin.dmx.live") is False and "held" in W.inner_text(".cin.p-dmx"), W.inner_text(".cin.p-dmx"))

    # ---------- the window: filter and colours
    ev("ui.midiView = 'list'; ui.ctlShow = 'all'; updateMidiUI()"); settle(0.4)
    shows = W.locator(".ctlshow button").all_inner_texts()
    check("with three kinds in use, the header filters by protocol", [s.strip() for s in shows] == ["All", "MIDI", "OSC", "DMX in"], shows)
    W.locator(".ctlshow button", has_text="DMX in").click(); settle(0.3)
    keys = W.locator(".mmap .mk").all_inner_texts()
    check("DMX in only: the list shows its mappings alone", keys and all(k.startswith("DMX") for k in keys), keys)
    ev("ui.midiView = 'bay'; updateMidiUI()"); settle(0.6)
    check("in the patch bay too, its wires violet", W.locator(".bctl").count() == W.locator(".bctl.p-dmx").count() > 0
          and W.evaluate("getComputedStyle(document.querySelector('.bwires .wire.p-dmx')).stroke") in ("rgb(192, 139, 255)", "rgb(107, 63, 184)"))
    W.locator(".ctlshow button", has_text="All").click(); ev("ui.midiView = 'list'; updateMidiUI()"); settle(0.4)
    W.locator(".cin.p-osc button", has_text="Addresses").click(); settle(0.3)
    txt = W.inner_text(".oschelp")
    check("Addresses… lists this project's: its zones, playlist and cue list", "/noupix/zone/Main/level" in txt and "/noupix/cue/Main%20show/go" in txt and "/noupix/zone/Main/playlist/Show/next" in txt)
    W.locator(".oschelp footer button").click(); settle(0.2)
    pg.wait_for_function("document.querySelector('.ftag:not([hidden])')", timeout=2000)
    check("a slider a desk channel drives has its tag in DMX's colour", ev("[...document.querySelectorAll('.master .ftag')].some(t => t.classList.contains('p-dmx') || t.classList.contains('p-osc'))")
          or ev("[...document.querySelectorAll('.ftag.p-dmx, .ftag.p-osc')].length > 0"))

    # ---------- the filter never hides what is being learnt
    ev("ui.midiView = 'bay'; ui.ctlShow = 'midi'; updateMidiUI()"); settle(0.5)
    check("MIDI only: the bay says how many others it hides, with Show all", "hidden" in W.inner_text(".bctls") and W.locator(".bctls .ctlhidden button").count() == 1, W.inner_text(".bctls")[:200])
    ev("setCtlIn({ oscOn: true })"); settle(0.3)
    ev("midiSetLearn(true)"); osc("/touch/slider", 0.4); settle(0.5)
    check("an OSC control learnt while MIDI only shows: the filter goes back to All and it shows", ev("ui.ctlShow") == "all" and W.locator('.bctl[data-key="osc:/touch/slider"]').count() == 1)
    ev("midiLearnTarget('tap'); midiSetLearn(false)"); settle(0.4)
    check("mapped, it stays in view with its wire", W.locator('.bctl[data-key="osc:/touch/slider"]').count() == 1 and W.locator(".bwires .wire.p-osc").count() >= 1)
    ev("ui.ctlShow = 'midi'; updateMidiUI()"); settle(0.3); W.locator(".bctls .ctlhidden button").click(); settle(0.4)
    check("Show all shows them again", ev("ui.ctlShow") == "all" and W.locator('.bctl[data-key="osc:/touch/slider"]').count() == 1)
    ev("ui.midiView = 'list'; updateMidiUI()"); settle(0.3)
    ev("ui.ctlShow = 'osc'; savePrefs()")
    check("the filter is never kept for the next start: nouPix always opens on All", not ev("UI_PREFS.includes('ctlShow')") and "ctlShow" not in ev("JSON.stringify(store.get('noupix.ui') || {})"))
    ev("ui.ctlShow = 'all'; updateMidiUI()")

    # ---------- files
    data = ev("serialize()")
    keys = [w["key"] for w in json.loads(data)["midi"]["maps"]]
    check("the project keeps OSC and DMX mappings", "osc:/fader/3" in keys and "dmx:2:5" in keys)
    fixed = ev("""JSON.stringify(fixMidi({ maps: [{ key: 'osc:/ok', to: 'master' }, { key: 'osc:no slash', to: 'master' }, { key: 'dmx:1:600', to: 'master' },
      { key: 'dmx:1:0', to: 'master' }, { key: 'dmx:4:512', to: 'xf' }, { key: 'osc:/a b', to: 'master' }] }).maps.map(w => w.key))""")
    check("their repair keeps addresses and channels 1 to 512 only", json.loads(fixed) == ["osc:/ok", "dmx:4:512"], fixed)
    f = json.loads(ev("midiMapsFile()"))
    check("a mappings file holds them too", any(w["key"].startswith("osc:") for w in f["maps"]) and any(w["key"].startswith("dmx:") for w in f["maps"]))
    n0 = ev("project.midi.maps.length"); ev("midiClearMaps()"); ev(f"midiLoadMaps({json.dumps(f)}, false)")
    check("and load back", ev("project.midi.maps.length") == n0)
    ev("undo(); undo()"); settle(0.2)

    # ---------- the virtual controller in every protocol
    ev("ui.midiVc = true; ui.ctlShow = 'all'; setVc({ vcMode: 'midi' })"); settle(0.4)
    modes = W.locator(".vchead .vcmode button").all_inner_texts()
    check("the virtual controller sends MIDI, OSC or DMX in", [m.strip() for m in modes] == ["MIDI", "OSC", "DMX in"], modes)
    def vfader(i, frac):
        t = W.locator(".vtrack").nth(i); t.wait_for(state="visible", timeout=3000); b = t.bounding_box(); x = b["x"] + b["width"] / 2
        W.mouse.move(x, b["y"] + b["height"] / 2); W.mouse.down(); W.mouse.move(x, b["y"] + 8 + (1 - frac) * (b["height"] - 16), steps=4); W.mouse.up(); settle(0.2)
    def vpad(i):
        p = W.locator(".vpad").nth(i); p.wait_for(state="visible", timeout=3000); b = p.bounding_box(); W.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2); W.mouse.down(); settle(0.05); W.mouse.up(); settle(0.25)
    W.locator(".vchead .vcch input").fill("5"); W.locator(".vchead .vcch input").press("Enter"); settle(0.3)
    ev("midi.log = []"); vfader(0, 0.5)
    check("MIDI: on the channel set, its CC as named", ev("midi.log[0].text") == "CC 21 · ch5", ev("midi.log[0] && midi.log[0].text"))
    W.locator(".vchead .vcmode button", has_text="OSC").click(); settle(0.4)
    check("OSC: its faders named by their address, in OSC's colour", W.locator(".vf .nm").first.inner_text() == "/vc/fader/1" and W.locator(".vc.p-osc").count() == 1)
    W.locator(".vf .nm").first.click(); settle(0.2)
    inp = W.locator(".vf .vcin"); check("a name clicked can be typed in", inp.count() == 1)
    inp.fill("/noupix/master"); inp.press("Enter"); settle(0.4)
    check("an address typed is kept, on this computer", ev("ui.vcSet.osc.f[0]") == "/noupix/master" and ev("store.get('noupix.ui').vcSet.osc.f[0]") == "/noupix/master")
    vfader(0, 0.3); settle(0.2)
    check("the fader then sets the master through nouPix's own address", abs(ev("project.settings.master") - round(round(0.3 * 127) / 127, 3)) < 0.01, ev("project.settings.master"))
    check("its value shown as OSC sends it, 0 to 1", W.locator(".vf .v").first.inner_text().startswith("0."), W.locator(".vf .v").first.inner_text())
    W.locator(".vpw .nm").first.click(); settle(0.2); W.locator(".vpw .vcin").fill("/noupix/zone/Main/next"); W.locator(".vpw .vcin").press("Enter"); settle(0.3)
    s0 = ev(f"{Z}.scene"); vpad(0)
    check("a pad on /noupix/zone/Main/next plays the next scene", ev(f"{Z}.scene") != s0, (s0, ev(f"{Z}.scene")))
    W.locator(".vf .nm").nth(1).click(); settle(0.2); W.locator(".vf .vcin").fill("no address"); W.locator(".vf .vcin").press("Enter"); settle(0.3)
    check("what is no address isn't kept", ev("ui.vcSet.osc.f[1]") == "/vc/fader/2")
    ev("midiSetLearn(true)"); vfader(2, 0.6)
    check("learning: the virtual fader is the OSC address waiting", ev("midi.learn.pending") == "osc:/vc/fader/3")
    ev("midiSetLearn(false)")
    W.locator(".vchead .linkbtn", has_text="Reset addresses").click(); settle(0.3)
    check("Reset addresses brings back /vc/fader/1…", ev("ui.vcSet.osc.f[0]") == "/vc/fader/1" and ev("ui.vcSet.osc.p[0]") == "/vc/pad/1")
    W.locator(".vchead .vcmode button", has_text="DMX in").click(); settle(0.4)
    uni = ev("ui.dmxInUni")
    ev(f"midiAddMap('dmx:{uni}:3', 'xf'); project.midi.maps.find(w => w.key === 'dmx:{uni}:3').takeover = 'jump'"); vfader(2, 0.8); settle(0.2)
    check("DMX in: channel 3 of DMX in's universe moves what it is mapped to", abs(ev("project.xfade.x") - round(round(0.8 * 127) / 127 * 255) / 255) < 0.01, ev("project.xfade.x"))
    check("its value shown as DMX sends it, 0 to 255", int(W.locator(".vf .v").nth(2).inner_text()) > 127)
    check("and it is no desk: the window doesn't say a desk is sending", ev("ctlin.dmx.from") != "Virtual controller")
    W.keyboard.press("2"); settle(0.2)
    check("keys 1–8 still play the pads, whatever they send", ev("midi.log[0].text") == "DMX ch 10" or "DMX" in ev("midi.log[0].text"), ev("midi.log[0].text"))
    ev("setVc({ vcMode: 'midi' })")

    # ---------- off
    W.click(".mwhead button:text('Turn off')"); settle(0.6)
    check("Turn off stops MIDI, OSC and DMX in", not ev("ui.midiOn || ui.oscOn || ui.dmxInOn") and ev("ctlin.osc.on") is False and ev("ctlin.dmx.on") is False)
    s0 = ev("project.settings.master"); osc("/noupix/master", 0.9); settle(0.3)
    check("off, OSC does nothing", ev("project.settings.master") == s0)
    # a port taken
    busy = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); busy.bind(("0.0.0.0", OSC + 5))
    ev(f"setCtlIn({{ oscOn: true, oscPort: {OSC + 5} }})"); settle(0.6)
    check("a port another program has: the window says so", "taken" in W.inner_text(".cin.p-osc"), W.inner_text(".cin.p-osc"))
    busy.close()
    check("no errors", not errs, errs[:3])

    # ---------- 6454 taken when nouPix started: DMX in listens as soon as it is free
    hold = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        hold.bind(("0.0.0.0", 6454)); held = True
    except OSError:
        held = False
    if held:
        b2 = start_bridge(PORT + 2, ["--bind-port", "6454"])
        try:
            p2 = br.new_page(); p2.goto(f"http://127.0.0.1:{PORT + 2}/"); p2.wait_for_function("window.olm && olm.bridge.connected")
            p2.evaluate("setCtlIn({ dmxInOn: true, dmxInProto: 'artnet', dmxInUni: 0 })")
            p2.wait_for_function("ctlin.dmx.on && !!ctlin.dmx.error", timeout=5000)
            check("6454 taken: DMX in says another program has it, another nouPix first", "another nouPix" in p2.evaluate("ctlin.dmx.error"), p2.evaluate("ctlin.dmx.error"))
            hold.close(); held = False
            p2.wait_for_function("ctlin.dmx.on && !ctlin.dmx.error", timeout=8000)
            check("freed: it listens there by itself, the message gone", p2.evaluate("ctlin.dmx.error") == "")
            p2.evaluate("midiAddMap('dmx:0:1', 'master'); project.midi.maps.find(w => w.key === 'dmx:0:1').takeover = 'jump'")
            artdmx(6454, 0, [0]); settle(0.3); artdmx(6454, 0, [102]); settle(0.4)
            check("and a desk's Art-Net to 6454 arrives", abs(p2.evaluate("project.settings.master") - 0.4) < 1e-6, p2.evaluate("project.settings.master"))
            p2.close()
        finally:
            b2.terminate()
            if held: hold.close()
    else:
        print("SKIP 6454 is taken on this computer: the retry isn't checked")
    br.close()
finally:
    bridge.terminate()
print("FAILED:", fails or "none")
sys.exit(1 if fails else 0)
