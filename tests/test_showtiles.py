# Cue lists and timelines in the Scenes panel (ui-dock.js showRow, cues.js, timeline.js) and a cue's Stop scene:
# Add to Scenes from the cue list's and the timeline's bar, the Cue lists and Timelines rows (only with a tile), a cue
# list's tile (the cue playing and on standby, a click is GO, ‹ › move the standby without playing), a timeline's tile
# (plays from the start, once or looping), each row's master (the light of the zones they play, not the others), ■ on
# a row, Stop the other zones with the ones kept, a scene picked by hand taking a zone back from the timeline, a stop
# fading out as its content keeps playing and stopping at the end, one scene played or stopped per zone in a cue, MIDI
# onto a tile and a master, undo, files and their repair.
import os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import start_bridge, CHROME_ARGS, app_error
from playwright.sync_api import sync_playwright
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8286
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
    E("(() => { olm.loadProject(demoProject()); for (const z of project.zones) { z.scenes = []; z.playlists = []; } for (const z of project.zones) { storeScene(z); storeScene(z); for (const sc of z.scenes) sc.fade = 0; } ui.dockH = 460; ui.dockCollapsed = false; renderDock(); })()")
    time.sleep(0.5)
    NZ = E("project.zones.length")
    check("a project with three zones or more", NZ >= 3, NZ)
    Z = E("project.zones.map(z => z.id)")
    sc = lambda zi, i: E(f"project.zones[{zi}].scenes[{i}].id")
    # a cue list on zones 0 and 1, two cues; a timeline on zone 1
    E(f"""(() => {{
      addCueList(); const L = project.cueLists[0];
      L.cues = [{{ id: 'c1', num: '1', name: 'Open', actions: [newCueAction('{Z[0]}', {{ scene: '{sc(0, 0)}', fade: 0 }}), newCueAction('{Z[1]}', {{ scene: '{sc(1, 0)}', fade: 0 }})], then: 'wait', wait: 0, target: '' }},
                {{ id: 'c2', num: '2', name: 'Next', actions: [newCueAction('{Z[0]}', {{ scene: '{sc(0, 1)}', fade: 0 }})], then: 'wait', wait: 0, target: '' }},
                {{ id: 'c3', num: '3', name: 'Last', actions: [{{ zone: '{Z[0]}', kind: 'stop', fade: 0 }}], then: 'wait', wait: 0, target: '' }}];
      addTimeline(); const T = project.timelines[0];
      T.length = 4; T.tracks['{Z[1]}'] = [newClip('{sc(1, 1)}', 0, 4)];
      commit();
      for (const z of project.zones) {{ z.layers = []; z.scene = null; z.opacity = 1; }}
      renderDock();
    }})()""")
    time.sleep(0.3)
    check("no Cue lists or Timelines rows while none is in Scenes", pg.locator("#dockBody [data-vrow]").count() == 0)

    # ---------- Add to Scenes from the cue list's bar
    pg.click("#dockTabs [data-tab=cues]"); time.sleep(0.3)
    pg.locator("#dockBody .cuetabs button[aria-label='Add to Scenes']").click(); time.sleep(0.3)
    check("the cue list's Scenes button adds its tile", E("!!project.cueLists[0].tile") and pg.locator("#dockBody .cuetabs button[aria-label='In Scenes']").count() == 1)
    pg.click("#dockTabs [data-tab=timeline]"); time.sleep(0.3)
    pg.locator("#dockBody .cuetabs button[aria-label='Add to Scenes']").click(); time.sleep(0.3)
    check("…and the timeline's", E("!!project.timelines[0].tile"))
    pg.click("#dockTabs [data-tab=scenes]"); time.sleep(0.3)
    check("the Scenes panel shows a Cue lists row and a Timelines row, after the zones", pg.locator("#dockBody [data-vrow=cues]").count() == 1 and pg.locator("#dockBody [data-vrow=tl]").count() == 1
          and E("(() => { const b = [...$$('#dockBody .zoneblock')]; return b.indexOf($('#dockBody [data-vrow]')) === b.length - 2; })()"))

    # ---------- the cue list's tile
    tile = pg.locator("#dockBody .vtile[data-cl]")
    t0 = tile.inner_text()
    check("its tile: as a scene's, nothing playing, cue 1 on standby", "→ 1 Open" in t0 and "Cue list 1" in t0 and E("(() => { const a = $('#dockBody .vtile[data-cl]').getBoundingClientRect(), b = $('#dockBody .scene:not(.vtile)').getBoundingClientRect(); return a.width === b.width && a.height === b.height; })()"), t0.replace(chr(10), ' | '))
    tile.click(); time.sleep(0.3)
    check("a click is GO: cue 1 plays its zones", E(f"[project.zones[0].scene, project.zones[1].scene]") == [sc(0, 0), sc(1, 0)])
    t1 = pg.locator("#dockBody .vtile[data-cl]").inner_text()
    check("…the tile says what plays and what is on standby", "Open" in t1 and "→ 2 Next" in t1 and pg.locator("#dockBody .vtile[data-cl].live").count() == 1, t1.replace(chr(10), ' | '))
    check("…the zones it plays are the cue lists' now", E(f"[project.zones[0]._by, project.zones[1]._by, project.zones[2]._by]") == ["cues", "cues", None])
    pg.locator("#dockBody .vtile[data-cl] button[aria-label='Cue after on standby']").click(); time.sleep(0.2)
    check("› puts the cue after on standby without playing", E("cueProgress(project.cueLists[0]).standby.num") == "3" and E("project.zones[0].scene") == sc(0, 0))
    pg.locator("#dockBody .vtile[data-cl] button[aria-label='Cue before on standby']").click(); time.sleep(0.2)
    check("‹ the one before", E("cueProgress(project.cueLists[0]).standby.num") == "2" and E("project.zones[0].scene") == sc(0, 0))

    # ---------- the row's master
    E("setRowMaster('cues', 0.5); commitSoft()"); time.sleep(0.2)
    lv = E("project.zones.map(z => Math.round(zoneLevel(z) * 100) / 100)")
    check("the Cue lists master dims the zones the cue lists play, not the others", lv[0] == 0.5 and lv[1] == 0.5 and lv[2] == 1, lv)
    check("…its slider and percentage follow", abs(float(pg.locator("#dockBody [data-vm=cues]").input_value()) - 0.5) < 1e-6 and pg.locator("#dockBody [data-vm-pct=cues]").inner_text() == "50%")
    E("setRowMaster('cues', 1)")

    # ---------- the timeline's tile
    pic = E("(() => { const t = $('#dockBody .vtile[data-tlp]'); return [t.classList.contains('shot'), t.style.getPropertyValue('--shot').slice(0, 30)]; })()")
    check("the timeline's tile shows a picture of its clips (their scenes drawn where they are in time)", pic[0] and pic[1].startswith('url("data:image/png'), pic)

    pg.locator("#dockBody .vtile[data-tlp]").click(); time.sleep(0.4)
    check("a timeline's tile plays it from the start", E("tl.playing && tl.id === project.timelines[0].id") and E("project.zones[1].scene") == sc(1, 1) and E("project.zones[1]._by") == "tl")
    E("setRowMaster('tl', 0.25)"); time.sleep(0.2)
    lv = E("project.zones.map(z => Math.round(zoneLevel(z) * 100) / 100)")
    k = E("(() => { const z = project.zones[1]; return Math.round(zoneLevel(z) / z.opacity * 100) / 100; })()")
    check("the Timelines master dims the zone it plays only", k == 0.25 and lv[0] == 1 and lv[2] == 1, (k, lv))
    E("setRowMaster('tl', 1)")
    # a scene picked by hand on the timeline's zone: it is no longer the timeline's
    E(f"goScene(project.zones[1], project.zones[1].scenes[0])"); time.sleep(0.4)
    check("a scene picked by hand takes the zone back from the timeline", E("project.zones[1].scene") == sc(1, 0) and E("project.zones[1]._by") is None and E(f"tl.free.has('{Z[1]}')"))
    time.sleep(0.3)
    check("…and the timeline leaves it alone as it plays on", E("project.zones[1].scene") == sc(1, 0) and E("tl.playing"))
    pg.locator("#dockBody .vtile[data-tlp]").click(); time.sleep(0.4)
    check("its tile again: from the start, the zone the timeline's again", E("project.zones[1].scene") == sc(1, 1) and E("project.zones[1]._by") == "tl" and E("tlPos()") < 1)
    E("(() => { const T = project.timelines[0]; tlSeek(T, 3.8); })()"); time.sleep(0.8)
    check("it plays once (no loop) and stops at its end", not E("tl.playing"))
    E("project.timelines[0].loop.mode = 'all'; commit(); tlTilePlay(project.timelines[0]); tlSeek(project.timelines[0], 3.8)"); time.sleep(0.8)
    check("looping, it goes round", E("tl.playing") and E("tlPos()") < 2)
    E("project.settings.fade = 1")
    pg.locator("#dockBody [data-vrow=tl] .zstop").click(); time.sleep(0.2)
    check("■ on the Timelines row stops it, its zone fading out", not E("tl.playing") and E("!!project.zones[1]._stopping || !project.zones[1].scene"))
    time.sleep(1.3)
    check("…and stopped at the end of the fade", E("project.zones[1].scene") is None and E("project.zones[1].layers.length") == 0)

    # ---------- Stop the other zones, keeping one
    E(f"(() => {{ for (const z of project.zones) {{ recallScene(z, z.scenes[0], 0); z._by = null; }} setTileOptions(project.timelines[0], true, ['{Z[2]}']); project.timelines[0].loop.mode = 'off'; commit(); }})()")
    E("project.settings.fade = 0.5")
    keep3 = NZ > 3
    pg.locator("#dockBody .vtile[data-tlp]").click(); time.sleep(1.0)
    st = E("project.zones.map(z => z.scene)")
    check("with Stop the other zones: the zones it doesn't play stop, the kept one plays on", st[0] is None and st[2] == sc(2, 0) and st[1] == sc(1, 1), st)
    if keep3: check("…every other zone stopped", all(s is None for s in st[3:]), st)
    E("tlStop(project.timelines[0])")
    # the options window
    pg.locator("#dockBody .vtile[data-tlp] button.x").click(); time.sleep(0.2)
    pg.locator(".menu :text('Stop the other zones…')").click(); time.sleep(0.2)
    m = pg.locator(".modal[aria-label$='in Scenes']")
    check("its menu opens the options: Stop the other zones, the zones to keep ticked", m.count() == 1 and m.locator("input[aria-label='Stop the other zones when it starts']").is_checked()
          and m.locator(".tkeep input:checked").count() == 1)
    m.locator("input[aria-label='Stop the other zones when it starts']").uncheck(); m.locator("button:has-text('Save')").click(); time.sleep(0.2)
    check("…saved: off", E("project.timelines[0].tile.stop") is False)

    # ---------- a cue's Stop scene fades out as its content plays on, then stops
    E(f"(() => {{ recallScene(project.zones[0], project.zones[0].scenes[0], 0); const L = project.cueLists[0]; L.cues[2].actions[0].fade = 1.2; commit(); cueGo(L, L.cues[2]); }})()"); time.sleep(0.6)
    mid = E("[project.zones[0].scene, Math.round(zoneLevel(project.zones[0]) * 100) / 100, project.zones[0].opacity]")
    check("Stop scene: the zone fades out while what it plays stays (and moves)", mid[0] == sc(0, 0) and 0.2 < mid[1] < 0.8 and mid[2] == 1, mid)
    time.sleep(1.0)
    check("…and stops at the end of its fade, the zone's own level untouched", E("[project.zones[0].scene, project.zones[0].layers.length, project.zones[0].opacity]") == [None, 0, 1])
    E(f"recallScene(project.zones[0], project.zones[0].scenes[1], 0)"); time.sleep(0.2)
    check("a scene played after shows at full", E("Math.round(zoneLevel(project.zones[0]) * 100)") == 100)
    E(f"(() => {{ const L = project.cueLists[0], a = L.cues[2].actions[0]; a.fade = 0.4; a.level = 0.3; commit(); cueGo(L, L.cues[2]); }})()"); time.sleep(0.9)
    st = E("[project.zones[0].scene, Math.round(project.zones[0].opacity * 100)]")
    check("Stop scene with a level: stopped, and the zone's level then at that (30%) for what plays next", st == [None, 30], st)
    E("setZoneOpacity(project.zones[0], 1); project.cueLists[0].cues[2].actions[0].level = null; project.cueLists[0].cues[2].actions[0].fade = 1.2; commit()")

    # ---------- the cue editor: Stop scene, one scene per zone
    pg.click("#dockTabs [data-tab=cues]"); time.sleep(0.3)
    E("ui.cueSel = 'c1'; refreshCues()"); time.sleep(0.2)
    ed = pg.locator("#dockBody .cueedit")
    kinds = ed.locator(".caction").first.locator("select[aria-label=Action] option").all_inner_texts()
    check("an action is Play scene, Stop scene or Set control", kinds == ["Play scene", "Stop scene", "Set control"], kinds)
    zopts = ed.locator(".caction").nth(1).locator("select[aria-label=Zone] option").all_inner_texts()
    z0 = E("project.zones[0].name")
    check("a zone another action plays in the cue isn't offered again", z0 not in zopts and len(zopts) == NZ - 1, zopts)
    ed.locator(".caction").first.locator("select[aria-label=Action]").select_option("stop"); time.sleep(0.3)
    a = E("project.cueLists[0].cues[0].actions[0]")
    check("Stop scene chosen: a stop with its fade", a.get("kind") == "stop" and "scene" not in a and "fade" in a, a)
    check("…its row: the zone, Stop scene and the fade", pg.locator("#dockBody .cueedit .caction").first.locator("select[aria-label=Scene]").count() == 0
          and pg.locator("#dockBody .cueedit .caction").first.locator("input[aria-label='Fade (s)']").count() == 1)
    row0 = pg.locator("#dockBody .cueedit .caction").first
    row0.locator(".clevel input[type=checkbox]").check(); time.sleep(0.3)
    pg.locator("#dockBody .cueedit .caction").first.locator("input[aria-label='Level %']").fill("25"); pg.locator("#dockBody .cueedit .caction").first.locator("input[aria-label='Level %']").dispatch_event("change"); time.sleep(0.3)
    check("…and a Level: ticked, the zone's level once stopped (25%)", E("project.cueLists[0].cues[0].actions[0].level") == 0.25, E("project.cueLists[0].cues[0].actions[0]"))
    n0 = E("project.cueLists[0].cues[0].actions.length")
    for _ in range(NZ + 1): pg.locator("#dockBody .cueedit button:has-text('+ Action')").click(); time.sleep(0.15)
    acts = E("project.cueLists[0].cues[0].actions.map(a => [a.zone, a.kind])")
    own = [x[0] for x in acts if x[1] != 'param']
    check("+ Action never plays a zone twice in a cue", len(own) == len(set(own)) and len(own) == NZ, acts)
    E("undo(); undo()")

    # ---------- MIDI
    E(f"(() => {{ for (const z of project.zones) {{ z.layers = []; z.scene = null; }} cueRun.clear(); }})()")
    go = E(f"(() => {{ const t = midiTarget('cl:' + project.cueLists[0].id); t.set(1); return t.label; }})()"); time.sleep(0.2)
    check("MIDI onto a cue list's tile: GO", go.endswith("GO") and E("cueProgress(project.cueLists[0]).cur.num") == "1")
    E("midiTarget('vm:cues').set(0.3)"); time.sleep(0.1)
    check("MIDI onto the Cue lists master", abs(E("project.masters.cues") - 0.3) < 1e-6)
    E("midiTarget('tlp:' + project.timelines[0].id).set(1)"); time.sleep(0.2)
    check("MIDI onto a timeline's tile: it plays", E("tl.playing"))
    E("tlStop(project.timelines[0]); setRowMaster('cues', 1)")
    check("the tiles and masters are in the MIDI targets", E("(() => { const s = midiTargetSelect({ id: 'x', key: 'midi:a:1:cc:1', to: '' }); return ['vm:cues', 'vm:tl', 'cl:' + project.cueLists[0].id, 'tlp:' + project.timelines[0].id].every(v => [...s.options].some(o => o.value === v)); })()"))

    # ---------- remove, undo, files
    pg.click("#dockTabs [data-tab=scenes]"); time.sleep(0.3)
    pg.locator("#dockBody .vtile[data-cl] button.x").click(); time.sleep(0.2)
    pg.locator(".menu :text('Remove from Scenes')").click(); time.sleep(0.3)
    check("Remove from Scenes: the Cue lists row goes", pg.locator("#dockBody [data-vrow=cues]").count() == 0 and not E("project.cueLists[0].tile"))
    E("undo()"); time.sleep(0.3)
    check("undo brings it back", pg.locator("#dockBody [data-vrow=cues]").count() == 1)
    E("setRowMaster('tl', 0.4); commit()")
    re = E(f"""(() => {{ const p = JSON.parse(serialize());
      p.masters = {{ cues: 7, tl: 0.4 }};
      p.cueLists[0].tile = {{ stop: true, keep: ['{Z[2]}', 'gone', '{Z[2]}'] }};
      p.cueLists[0].cues[0].actions = [{{ zone: '{Z[0]}', kind: 'stop', fade: 1, level: 7 }}, {{ zone: '{Z[0]}', kind: 'scene', scene: '{sc(0, 0)}', fade: 0 }}, {{ zone: '{Z[1]}', kind: 'scene', scene: '{sc(1, 0)}', fade: 0 }}];
      p.timelines[0].tile = 'yes';
      const o = hydrate(p);
      return [o.masters, o.cueLists[0].tile, o.cueLists[0].cues[0].actions.map(a => a.kind), o.timelines[0].tile || null, o.cueLists[0].cues[0].actions[0].level]; }})()""")
    check("files: masters in range, a tile's kept zones that exist once, one scene or stop per zone (the first), a broken tile dropped",
          re == [{"cues": 1, "tl": 0.4}, {"stop": True, "keep": [Z[2]]}, ["stop", "scene"], None, 1], re)
    old = E("(() => { const p = JSON.parse(serialize()); delete p.masters; for (const L of p.cueLists) delete L.tile; return hydrate(p).masters; })()")
    check("a file from before: both masters full", old == {"cues": 1, "tl": 1}, old)
    check("nothing of who plays a zone or its stop is saved", "_by" not in E("serialize()") and "_stopping" not in E("serialize()"))

    check("no page errors", not errs, errs[:5])
    br.close()
finally:
    bridge.terminate()
print("FAILED: " + (", ".join(fails) if fails else "none"))
sys.exit(1 if fails else 0)
