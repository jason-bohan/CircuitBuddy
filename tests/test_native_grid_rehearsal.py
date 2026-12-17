import importlib.util
import os
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import song_simulator as sim
from native_grid import IMAGE_SHA256, NativeGrid


def play_gilt_chords(page):
    # Send simultaneous key edges through the FM-1 panel handlers, just as three
    # fingers on its keys would. Choose phases clear of the original pad hits.
    keyboard = page.frame_locator("#fm").locator("body")
    page.wait_for_function("Boolean(window.drumStart)")
    keyboard.evaluate("""async body => {
      const {ctx, at} = parent.drumStart;
      const beat=15/Number(parent.document.querySelector("#tempo").value);
      const bar=16*beat;
      let base=at+Math.floor((ctx.currentTime-at)/bar)*bar;
      if(base+2*beat < ctx.currentTime+.05)base+=bar;
      for(const [step, keys] of [[2,[6,8,10]],[10,[2,4,6]]]){
        for(const [edge, offset] of [["keydown",0],["keyup",2]]){
          await new Promise(done=>setTimeout(done,1000*(base+(step+offset)*beat-ctx.currentTime)));
          for(const k of keys)body.querySelector('[aria-label="White key '+k+'"]')
            .dispatchEvent(new KeyboardEvent(edge,{key:'Enter',bubbles:true}));
        }
      }
    }""")


@unittest.skipUnless(importlib.util.find_spec("unicorn"), "Install Unicorn 2 to run shipped Thumb module")
class NativeGridRehearsal(unittest.TestCase):
    def test_guest_clock_selection_and_leds(self):
        song = sim.new_backbeat()
        grid = NativeGrid(song, 7)
        self.assertEqual(grid.snapshot()["image"], IMAGE_SHA256)
        self.assertEqual(grid.rows[1][5*4+2], song["steps"][68]["velocity"])
        grid.apply({"kind": "start"})
        for pos in range(16):
            frame = grid.apply(dict(kind="step", step=pos))
            self.assertEqual(frame["pulse"], 6*pos+5)
        def button(index, value):
            return grid.apply(dict(kind="panel", group=2, index=index, value=value))
        # A page number in Note view must not select another engine.
        self.assertNotIn(0x0f77af, button(7, 1)["midi"])
        button(7, 0)
        button(8, 1)
        button(8, 0)
        self.assertIn(0x0177af, button(0, 1)["midi"])
        button(0, 0)
        selected = button(7, 1)
        self.assertIn(0x0f77af, selected["midi"])
        self.assertGreater(selected["numbers"][7], selected["numbers"][0])
        self.assertTrue(selected["running"])
        self.assertFalse(grid.apply({"kind": "stop"})["running"])
        button(16, 1)
        self.assertIn(0x016daf, button(16, 0)["midi"])
        saved = button(25, 1)
        self.assertTrue(saved["exited"])
        self.assertEqual(saved["midi"].count(0x014baf), 1)
        self.assertEqual(button(25, 0)["midi"], [])

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Enable Chromium panel checks")
    def test_pack_to_guest_slot_to_fm_screen_while_drums_play(self):
        from playwright.sync_api import sync_playwright, expect
        song = sim.new_backbeat()
        song["padPreset"] = "golden-reese"
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp, "00_Buddy", "Buddy Backbeat")
            sim.project_store.save(folder, song, sim.IDENTITY)
            with sim.server_for(tmp, 0, native_grid=True) as server, sync_playwright() as pw:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    browser = pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                                 args=["--mute-audio"])
                    page = browser.new_page()
                    # Portable preset fixture. The native module, project, clock,
                    # panel, sample player and two audio output paths run normally.
                    program = dict(id="golden-reese", name="Gilt", source="Golden Reese", category="Bass",
                                   macros=["Attack","Decay","Sustain","Release","Cutoff","Resonance","LFO","Notch"],
                                   takes=[dict(zone=0, rr=0, root=60, noteStart=0, noteEnd=127, samplerate=48000,
                                               frames=288000, loop=1, loopStart=96000, loopEnd=240000,
                                               file="/buddy-pads/Pressure-Bloom-C4.wav")])
                    # Hold the soft velocity layer in flight during a live edit.
                    program["takes"].append(dict(program["takes"][0], velocity=64,noteEnd=63,file="/fixture-soft-gilt.wav"))
                    program["takes"].append(dict(program["takes"][0], velocity=64,noteStart=64,file="/fixture-high-soft-gilt.wav"))
                    upper_requests=[]
                    page.route("**/fixture-high-soft-gilt.wav",lambda route:upper_requests.append(route))
                    soft_requests = []
                    soft_ready = False
                    def serve_soft(route):
                        if soft_ready:
                            route.fulfill(path=sim.ROOT/"web/buddy-pads/Pressure-Bloom-C4-RR2.wav",content_type="audio/wav")
                        else:
                            soft_requests.append(route)
                    page.route("**/fixture-soft-gilt.wav",serve_soft)
                    catalog = patch.object(sim, "installed_programs", return_value={"golden-reese": program})
                    catalog.start()
                    self.addCleanup(catalog.stop)
                    page.add_init_script("""window.sources = []; window.drums = new Set(); window.padAudio=[];
                        const destinations=new WeakMap(), voices=new WeakMap();
                        const peaks=new WeakMap(), ramp=AudioParam.prototype.linearRampToValueAtTime;
                        AudioParam.prototype.linearRampToValueAtTime=function(level,time){
                          peaks.set(this,level);return ramp.call(this,level,time);
                        };
                        const connect=AudioNode.prototype.connect;
                        AudioNode.prototype.connect=function(target,...args){
                          destinations.set(this,target);return connect.call(this,target,...args);
                        };
                        const release=AudioParam.prototype.setTargetAtTime;
                        AudioParam.prototype.setTargetAtTime=function(value,time,decay){
                          if(value===0 && voices.has(this))voices.get(this).release=time;
                          return release.call(this,value,time,decay);
                        };
                        const start = AudioBufferSourceNode.prototype.start;
                        AudioBufferSourceNode.prototype.start = function(...args) {
                          if (this.buffer) {
                            window.sources.push(this.buffer.duration);
                            if (this.buffer.duration===0.5) {
                              window.drums.add(this.buffer);
                              window.drumStart ??= {ctx:this.context, at:args[0]};
                            }
                            if (this.buffer.duration>5) {
                              const voice={time:args[0],pitch:60+Math.round(12*Math.log2(this.playbackRate.value))};
                              window.padAudio.push(voice);
                              const gain=destinations.get(destinations.get(this));
                              if(gain?.gain){voices.set(gain.gain,voice);voice.peak=peaks.get(gain.gain);}
                            }
                          }
                          return start.apply(this,args);
                        };""")
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    native = page.locator("#nativeGrid")
                    expect(native).to_have_attribute("data-image", IMAGE_SHA256)
                    native.get_by_role("button", name="Packs Projects").click(modifiers=["Shift"])
                    page.get_by_role("button", name="00_Buddy", exact=True).click()
                    page.locator("#play").click()
                    expect(native).to_be_visible()
                    expect(native).to_have_attribute("data-image", IMAGE_SHA256)
                    native.get_by_role("button", name="Play", exact=True).click()
                    expect(native).to_have_attribute("data-running", "true")
                    native.get_by_role("button", name="Sample Sample Mode").click()
                    native.get_by_role("button", name="Number 1", exact=True).click()
                    expect(native.locator("output").last).to_contain_text("Slot 1 · Drum Kit")
                    native.get_by_role("button", name="Number 8", exact=True).click()
                    expect(native.locator("output").last).to_contain_text("Slot 8 · Gilt")
                    lcd = page.frame_locator("#fm").locator("[data-program]")
                    expect(lcd).to_have_text("Gilt")
                    page.wait_for_function("window.drums.size >= 2")  # kick and snare
                    before = page.evaluate("window.sources.length")
                    key = page.frame_locator("#fm").get_by_role("button", name="White key 5", exact=True)
                    key.focus()
                    page.keyboard.down("Space")
                    page.wait_for_function("window.sources.some(duration => duration > 5)")
                    page.keyboard.up("Space")
                    page.wait_for_function("(n) => window.sources.length >= n+4", arg=before)
                    expect(native).to_have_attribute("data-running", "true")
                    native.get_by_role("button", name="Stop", exact=True).click()
                    expect(native).to_have_attribute("data-running", "false")
                    self.assertEqual(sim.project_store.load(folder, sim.IDENTITY)[0], song)
                    page.evaluate("window.drumStart=null")
                    native.get_by_role("button", name="Play", exact=True).click()
                    rec = native.get_by_role("button", name="Record", exact=True)
                    rec.click()
                    expect(rec).to_have_attribute("aria-pressed", "true")
                    play_gilt_chords(page)
                    rec.click()
                    expect(rec).to_have_attribute("aria-pressed", "false")
                    native.get_by_role("button", name="Setup Save").click()
                    recall = native.get_by_role("button", name="Reload Buddy Backbeat")
                    expect(recall).to_be_visible()
                    saved, revision, _ = sim.project_store.load(folder, sim.IDENTITY)
                    self.assertEqual(revision, 2)
                    self.assertEqual(saved["steps"], song["steps"])
                    self.assertEqual(saved["padPreset"], "golden-reese")
                    chords = {}
                    for note in saved["pressureBloom"]["notes"]:
                        chords.setdefault(note["step"], set()).add(note["pitch"])
                        self.assertGreaterEqual(note["gate"], 1)
                    self.assertCountEqual(chords.values(), [{62,65,69},{55,59,62}])
                    recall.click()
                    expect(recall).to_be_hidden()
                    expect(native.get_by_role("button", name="Play", exact=True)).to_be_enabled()
                    page.evaluate("window.padAudio=[];window.drums.clear()")
                    native.get_by_role("button", name="Play", exact=True).click()
                    # Two laps without touching any FM-1 keys after reload.
                    page.wait_for_function("window.padAudio.length >= 12 && window.drums.size >= 2")
                    attacks = {}
                    for note in page.evaluate("window.padAudio.slice(0,12)"):
                        attacks.setdefault(note["time"],set()).add(note["pitch"])
                    self.assertCountEqual(attacks.values(), [{62,65,69},{55,59,62}]*2)
                    native.get_by_role("button", name="Sample Sample Mode").click()
                    native.get_by_role("button", name="Number 8").click()
                    native.get_by_role("button", name="Note Expand").click()
                    roll = page.get_by_role("region", name="Buddy Play piano roll")
                    expect(roll).to_be_visible()
                    source = next(s for s, pitches in chords.items() if 55 in pitches)
                    roll.get_by_label("Chord step").select_option(str(source))
                    roll.get_by_role("button",name="Later").click()
                    fm = page.frame_locator("#fm")
                    fm.get_by_label("Move chord").press("ArrowUp")
                    moved = source+2
                    expect(fm.locator(f"[data-buddy-roll] [data-start='{moved}']")).to_have_count(3)
                    expect(roll.locator(f"[data-start='{source}']")).to_have_count(0)
                    expect(native).to_have_attribute("data-running","true")
                    expect(rec).to_have_attribute("aria-pressed","false")
                    native.get_by_role("button", name="Setup Save").click()
                    expect(recall).to_be_visible()
                    edited, revision, _ = sim.project_store.load(folder, sim.IDENTITY)
                    expected = [dict(note, step=moved) if note["step"]==source else note
                                for note in saved["pressureBloom"]["notes"]]
                    self.assertEqual(edited, dict(saved, pressureBloom=dict(saved["pressureBloom"], notes=expected)))
                    self.assertEqual(revision,3)
                    recall.click()
                    expect(recall).to_be_hidden()
                    expect(native.get_by_role("button", name="Play", exact=True)).to_be_enabled()
                    page.evaluate("window.padAudio=[];window.drums.clear()")
                    native.get_by_role("button",name="Play",exact=True).click()
                    page.wait_for_function("window.padAudio.length >= 12 && window.drums.size >= 2")
                    replay = page.evaluate("window.padAudio.slice(0,12)")
                    triads = {}
                    for note in replay:
                        triads.setdefault(note["time"],set()).add(note["pitch"])
                    first = next(s for s, pitches in chords.items() if 69 in pitches)
                    self.assertEqual(list(triads.values()), [{62,65,69},{55,59,62}]*2)
                    times = list(triads)
                    for lap in (0,2):
                        self.assertAlmostEqual(times[lap+1]-times[lap], (moved-first)*15/song["bpm"], delta=.025)
                    native.get_by_role("button",name="Sample Sample Mode").click()
                    native.get_by_role("button",name="Number 8").click()
                    native.get_by_role("button",name="Note Expand").click()
                    top=roll.locator(f"[data-start='{moved}'][data-pitch='62']").first
                    top.click()
                    expect(roll.get_by_label("Note in chord")).to_have_value("62")
                    old_gate=int(top.get_attribute("data-gate"))
                    roll.get_by_role("button",name="Longer").click()
                    fm.get_by_label("Note gate",exact=True).press("ArrowUp")
                    expect(top).to_have_attribute("data-gate",str(old_gate+2))
                    expect(native).to_have_attribute("data-running","true")
                    expect(rec).to_have_attribute("aria-pressed","false")
                    native.get_by_role("button",name="Setup Save").click()
                    expect(recall).to_be_visible()
                    gated, revision, _ = sim.project_store.load(folder, sim.IDENTITY)
                    notes=[dict(note,gate=old_gate+2) if note["pitch"]==62 and note["step"]==moved else note
                           for note in expected]
                    self.assertEqual(gated,dict(edited,pressureBloom=dict(edited["pressureBloom"],notes=notes)))
                    self.assertEqual(revision,4)
                    recall.click()
                    expect(recall).to_be_hidden()
                    expect(native.get_by_role("button",name="Play",exact=True)).to_be_enabled()
                    page.evaluate("window.padAudio=[];window.drums.clear()")
                    native.get_by_role("button",name="Play",exact=True).click()
                    page.wait_for_function("window.padAudio.length>=12 && window.padAudio.slice(0,12).every(n=>n.release!==undefined) && window.drums.size>=2")
                    durations={n["pitch"]:n["gate"] for n in notes if n["step"]==moved}
                    replay=page.evaluate("window.padAudio.slice(0,12)")
                    for voice in replay[3:6]+replay[9:12]:
                        self.assertAlmostEqual(voice["release"]-voice["time"],durations[voice["pitch"]]*15/song["bpm"],delta=.025)
                    native.get_by_role("button",name="Sample Sample Mode").click()
                    native.get_by_role("button",name="Number 8").click()
                    native.get_by_role("button",name="Note Expand").click()
                    velocity=roll.get_by_role("slider",name="Note velocity")
                    expect(velocity).to_be_disabled()
                    top.click()
                    velocity.fill("65")
                    fm.get_by_label("Note velocity",exact=True).press("ArrowDown")
                    expect(velocity).to_have_value("64")
                    expect(fm.locator("[data-selected]")).to_contain_text("vel 64")
                    page.evaluate("window.padAudio=[]")
                    page.wait_for_function("window.padAudio.some(n=>n.pitch===62 && Math.abs(n.peak-.45*64/127)<.0001)")
                    self.assertTrue(soft_requests)
                    soft_ready=True
                    for route in soft_requests:
                        serve_soft(route)
                    expect(native).to_have_attribute("data-running","true")
                    expect(rec).to_have_attribute("aria-pressed","false")
                    native.get_by_role("button",name="Setup Save").click()
                    expect(recall).to_be_visible()
                    softer, revision, _ = sim.project_store.load(folder, sim.IDENTITY)
                    wanted=[dict(note,velocity=64) if note["step"]==moved and note["pitch"]==62 else note for note in notes]
                    self.assertEqual(softer,dict(gated,pressureBloom=dict(gated["pressureBloom"],notes=wanted)))
                    self.assertEqual(revision,5)
                    recall.click()
                    expect(recall).to_be_hidden()
                    expect(native.get_by_role("button",name="Play",exact=True)).to_be_enabled()
                    page.evaluate("window.padAudio=[];window.drums.clear()")
                    native.get_by_role("button",name="Play",exact=True).click()
                    page.wait_for_function("window.padAudio.length>=12 && window.padAudio.slice(0,12).every(n=>n.release!==undefined) && window.drums.size>=2")
                    replay=page.evaluate("window.padAudio.slice(0,12)")
                    for voice in replay[3:6]+replay[9:12]:
                        self.assertAlmostEqual(voice["peak"],.45*(64 if voice["pitch"]==62 else 127)/127)
                        self.assertAlmostEqual(voice["release"]-voice["time"],durations[voice["pitch"]]*15/song["bpm"],delta=.025)
                    native.get_by_role("button",name="Sample Sample Mode").click()
                    native.get_by_role("button",name="Number 8").click()
                    native.get_by_role("button",name="Note Expand").click()
                    target=roll.get_by_label("Set note pitch")
                    expect(target).to_be_disabled()
                    top.click()
                    expect(target.locator("option[value='59']")).to_have_js_property("disabled",True)
                    target.select_option("64")
                    expect(roll.locator("output")).to_contain_text("Loading E4")
                    expect(top).to_have_count(1)
                    expect(native).to_have_attribute("data-running","true")
                    expect(rec).to_have_attribute("aria-pressed","false")
                    native.get_by_role("button", name="Setup Save").click()
                    expect(native.locator("output").last).to_contain_text("Saving")
                    expect(recall).to_be_hidden()
                    self.assertTrue(upper_requests)
                    for request in upper_requests:
                        request.fulfill(path=sim.ROOT/"web/buddy-pads/Pressure-Bloom-C4-RR2.wav",content_type="audio/wav")
                    page.unroute("**/fixture-high-soft-gilt.wav")
                    page.route("**/fixture-high-soft-gilt.wav",serve_soft)
                    expect(recall).to_be_visible()
                    transposed,revision,_=sim.project_store.load(folder,sim.IDENTITY)
                    expected_notes=[dict(n,pitch=64) if n["pitch"]==62 and n["step"]==moved else n for n in wanted]
                    self.assertEqual(transposed,dict(softer,pressureBloom=dict(softer["pressureBloom"],notes=expected_notes)))
                    self.assertEqual(revision,6)
                    recall.click()
                    expect(recall).to_be_hidden()
                    expect(native.get_by_role("button",name="Play",exact=True)).to_be_enabled()
                    page.evaluate("window.padAudio=[];window.drums.clear()")
                    native.get_by_role("button",name="Play",exact=True).click()
                    page.wait_for_function("window.padAudio.length>=12 && window.padAudio.slice(0,12).every(n=>n.release!==undefined) && window.drums.size>=2")
                    replay=page.evaluate("window.padAudio.slice(0,12)")
                    for chord in (replay[3:6],replay[9:12]):
                        self.assertCountEqual([v["pitch"] for v in chord],[55,59,64])
                        for v in chord:
                            soft=v["pitch"]==64
                            self.assertAlmostEqual(v["peak"],.45*(64 if soft else 127)/127)
                            self.assertAlmostEqual(v["release"]-v["time"],durations[62 if soft else v["pitch"]]*15/song["bpm"],delta=.025)
                    native.get_by_role("button",name="Sample Sample Mode").click()
                    native.get_by_role("button",name="Number 8").click()
                    native.get_by_role("button",name="Note Expand").click()
                    roll.locator(f"[data-start='{moved}'][data-pitch='64']").first.click()
                    roll.get_by_role("button",name="Later").click()
                    fm.get_by_label("Move note").press("ArrowUp")
                    expect(fm.locator("[data-selected]")).to_contain_text(f"E4 · step {moved+3}")
                    expect(native).to_have_attribute("data-running","true")
                    expect(rec).to_have_attribute("aria-pressed","false")
                    native.get_by_role("button",name="Setup Save").click()
                    expect(recall).to_be_visible()
                    shifted,revision,_=sim.project_store.load(folder,sim.IDENTITY)
                    shifted_notes=[dict(n,step=moved+2) if n["step"]==moved and n["pitch"]==64 else n for n in expected_notes]
                    self.assertEqual(shifted,dict(transposed,pressureBloom=dict(transposed["pressureBloom"],notes=shifted_notes)))
                    self.assertEqual(revision,7)
                    recall.click()
                    expect(recall).to_be_hidden()
                    page.evaluate("window.padAudio=[];window.drums.clear()")
                    native.get_by_role("button",name="Play",exact=True).click()
                    page.wait_for_function("window.padAudio.length>=12 && window.padAudio.slice(0,12).every(n=>n.release!==undefined) && window.drums.size>=2")
                    replay=page.evaluate("window.padAudio.slice(0,12)")
                    tick=15/song["bpm"]
                    for voices in (replay[3:6],replay[9:12]):
                        g,b,e=sorted(voices,key=lambda n:n["pitch"])
                        self.assertEqual([g["pitch"],b["pitch"],e["pitch"]],[55,59,64])
                        self.assertAlmostEqual(g["time"],b["time"])
                        self.assertAlmostEqual(e["time"]-g["time"],2*tick,delta=.025)
                        for voice in voices:
                            soft=voice["pitch"]==64
                            self.assertAlmostEqual(voice["peak"],.45*(64 if soft else 127)/127)
                            self.assertAlmostEqual(voice["release"]-voice["time"],durations[62 if soft else voice["pitch"]]*tick,delta=.025)
                    native.get_by_role("button",name="Sample Sample Mode").click()
                    native.get_by_role("button",name="Number 8").click()
                    native.get_by_role("button",name="Note Expand").click()
                    duplicate=roll.get_by_role("button",name="Duplicate note")
                    copy_step=roll.get_by_label("Copy to step")
                    expect(duplicate).to_be_disabled()
                    roll.locator(f"[data-start='{moved+2}'][data-pitch='64']").first.click()
                    copy_step.fill(str(moved+3))
                    duplicate.click()
                    expect(roll.locator("output")).to_contain_text("already starts")
                    copy_step.fill("7")
                    duplicate.click()
                    expect(fm.locator("[data-selected]")).to_contain_text("E4 · step 7")
                    expect(native).to_have_attribute("data-running","true")
                    expect(rec).to_have_attribute("aria-pressed","false")
                    native.get_by_role("button",name="Setup Save").click()
                    expect(recall).to_be_visible()
                    copied,revision,_=sim.project_store.load(folder,sim.IDENTITY)
                    original=next(n for n in shifted_notes if n["pitch"]==64 and n["step"]==moved+2)
                    self.assertEqual(copied,dict(shifted,pressureBloom=dict(shifted["pressureBloom"],notes=[*shifted_notes,dict(original,step=6)])))
                    self.assertEqual(revision,8)
                    recall.click()
                    expect(recall).to_be_hidden()
                    page.evaluate("window.padAudio=[];window.drums.clear()")
                    native.get_by_role("button",name="Play",exact=True).click()
                    page.wait_for_function("window.padAudio.filter(n=>n.pitch===64 && n.release!==undefined).length>=4 && window.drums.size>=2")
                    replay=page.evaluate("window.padAudio")
                    anchor=next(v["time"] for v in replay if v["pitch"]==55)-moved*tick
                    e_notes=[v for v in replay if v["pitch"]==64][:4]
                    self.assertEqual([round((v["time"]-anchor)/tick) for v in e_notes],
                                     [6,moved+2,6+16,moved+2+16])
                    for voice in e_notes:
                        self.assertAlmostEqual(voice["peak"],.45*64/127)
                        self.assertAlmostEqual(voice["release"]-voice["time"],original["gate"]*tick,delta=.025)
                    native.get_by_role("button", name="Stop", exact=True).click()
                    browser.close()
                finally:
                    server.shutdown()
                    thread.join()
