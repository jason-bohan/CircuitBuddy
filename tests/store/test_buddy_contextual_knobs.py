"""Exercise one real app knob on actual guest-confirmed WTS and Kick routes."""
import importlib.util
import os
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import song_simulator as sim


AUDIO_PROBE = """
window.startTrace={scans:[],drums:[],voices:[]};
const beforeNote=AudioRig.prototype.note;
AudioRig.prototype.note=function(id,note,velocity){
  const result=beforeNote.call(this,id,note,velocity);
  if(this.engine==="WTS"&&this.voices.has(id)){
    startTrace.voices.push({note,weights:this.jacquard.layers.flatMap(layer=>layer.weights.map(param=>param.value))});
  }
  return result;
};
const beforeScan=AudioRig.prototype.setScan;
AudioRig.prototype.setScan=function(scan){
  const params=new Set(this.jacquard?.layers.flatMap(layer=>layer.weights)??[]);
  const original=AudioParam.prototype.setTargetAtTime, weights=[];
  AudioParam.prototype.setTargetAtTime=function(value,time,tau){
    if(params.has(this))weights.push(value);
    return original.call(this,value,time,tau);
  };
  try {return beforeScan.call(this,scan);}
  finally {
    AudioParam.prototype.setTargetAtTime=original;
    startTrace.scans.push({scan,weights,voices:this.voices.size});
  }
};
const beforeDrum=AudioRig.prototype.drum;
AudioRig.prototype.drum=function(sound,velocity,at,macro,lane){
  const original=AudioBufferSourceNode.prototype.start,filters=[],waves=[];
  const filter=this.ctx.createBiquadFilter,shaper=this.ctx.createWaveShaper;
  let entry;
  this.ctx.createBiquadFilter=function(){const node=filter.call(this);filters.push(node);return node;};
  this.ctx.createWaveShaper=function(){const node=shaper.call(this);waves.push(node);return node;};
  AudioBufferSourceNode.prototype.start=function(when,offset,duration){
    entry={lane,sound,offset,duration};
    startTrace.drums.push(entry);
    return original.call(this,when,offset,duration);
  };
  try {
    const source=beforeDrum.call(this,sound,velocity,at,macro,lane);
    if(entry){entry.cutoff=filters.find(n=>n.type==="lowpass")?.frequency.value;
      entry.drive=waves[0]?.curve?.[80]??null;}
    return source;
  } finally {
    AudioBufferSourceNode.prototype.start=original;
    this.ctx.createBiquadFilter=filter;this.ctx.createWaveShaper=shaper;
  }
};
"""


@unittest.skipUnless(importlib.util.find_spec("unicorn") and os.getenv("CB_BROWSER_BUDDY_KNOBS_TEST"),
                     "Install Unicorn and set CB_BROWSER_BUDDY_KNOBS_TEST to run Chromium")
class BuddyContextualKnobs(unittest.TestCase):
    @contextmanager
    def panel(self,allow_save=False,pattern=None):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, sync_playwright() as pw:
            folder = Path(card, "00_Buddy", "Buddy Backbeat")
            original = sim.new_backbeat() if pattern is None else pattern
            sim.project_store.save(folder, original, sim.IDENTITY)
            def saved_bytes():
                return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}
            before = saved_bytes()
            with sim.server_for(card, 0, native_grid=True) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                            args=["--mute-audio"]) as browser:
                        page = browser.new_page()
                        page.set_default_timeout(5000)
                        def observe_real_audio(route):
                            response = route.fetch()
                            route.fulfill(response=response, body=response.text() + AUDIO_PROBE)
                        page.route("**/audio.js", observe_real_audio)
                        receipts, held, control = [], [], {"defer":False}
                        def observe_real_guest(route):
                            payload = route.request.post_data_json
                            if payload.get("kind")=="panel" and payload.get("group")==5:
                                response = route.fetch()
                                self.assertEqual(response.status, 200, response.text())
                                word = [n for n in response.json()["midi"] if n & 0xffff == 0x6faf]
                                receipts.append((payload["index"], payload["value"], word))
                                if control["defer"]:
                                    held.append((route,response))
                                    return
                                route.fulfill(response=response)
                            else:
                                route.continue_()
                        page.route("**/api/simulator/native-grid?*", observe_real_guest)
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        rhythm = page.locator("#nativeGrid")
                        expect(rhythm.locator("output").last).to_contain_text("Drum Kit")
                        knob = rhythm.locator(".macros .dial:not(.global-knob)").nth(1)
                        yield page, rhythm, knob, receipts, held, control
                        saved, revision, _ = sim.project_store.load(folder, sim.IDENTITY)
                        if not allow_save:
                            self.assertEqual((saved,revision),(original,1))
                            self.assertEqual(saved_bytes(), before)
                finally:
                    server.shutdown()
                    thread.join()

    @staticmethod
    def number(rhythm,n):
        return rhythm.get_by_role("button",name=f"Number {n}",exact=True)

    @staticmethod
    def sample(rhythm):
        rhythm.get_by_role("button",name="Sample Sample Mode",exact=True).click()

    @staticmethod
    def turn(page,knob,delta):
        pointer = knob.locator("i")
        pointer.scroll_into_view_if_needed()
        box = pointer.bounding_box()
        x, y = box["x"]+box["width"]/2, box["y"]+box["height"]/2
        page.mouse.move(x,y); page.mouse.down()
        page.mouse.move(x,y-delta); page.mouse.up()

    def test_one_visible_start_changes_real_wts_morph_or_kick_seek_only(self):
        from playwright.sync_api import expect

        with self.panel() as (page,rhythm,knob,receipts,_,__):
            slider = knob.locator("input")
            status = rhythm.locator("output").last
            self.sample(rhythm)
            self.number(rhythm,1).click()
            expect(status).to_contain_text("Slot 1 · Drum Kit")
            expect(slider).to_be_enabled()  # Previously the visible Start control was disabled.
            expect(slider).to_have_attribute("aria-valuetext","Kick Start 0")
            rhythm.get_by_role("button",name="Play",exact=True).click()
            expect(rhythm).to_have_attribute("data-running","true")
            page.wait_for_function("startTrace.drums.some(x=>x.lane===0&&x.offset===0) && startTrace.drums.some(x=>x.lane===1&&x.offset===0)")
            self.number(rhythm,2).click()
            expect(status).to_contain_text("Slot 2 · WTS")
            expect(slider).to_have_attribute("aria-valuetext","WTS Scan 48")
            key = page.frame_locator("#fm").get_by_role("button",name="White key 8",exact=True)
            key.dispatch_event("keydown",{"key":"Enter"})
            page.wait_for_function("startTrace.voices.length > 0")
            baseline_weights = page.evaluate("startTrace.voices.at(-1).weights")
            scan_len = page.evaluate("startTrace.scans.length")
            drum_len = page.evaluate("startTrace.drums.length")
            self.turn(page,knob,8)
            expect(slider).to_have_attribute("aria-valuetext","WTS Scan 56")
            self.turn(page,knob,-8)
            expect(slider).to_have_attribute("aria-valuetext","WTS Scan 48")
            self.assertEqual(receipts,[(1,8,[0x486faf]),(1,-8,[0x386faf])])
            scans = page.evaluate("n=>startTrace.scans.slice(n)",scan_len)
            self.assertEqual([x["scan"] for x in scans],[56,48])
            self.assertTrue(all(x["voices"] > 0 and x["weights"] for x in scans),scans)
            self.assertNotEqual(scans[0]["weights"],scans[1]["weights"])
            self.assertEqual(len(baseline_weights),len(scans[1]["weights"]))
            for actual, restored in zip(baseline_weights,scans[1]["weights"]):
                self.assertAlmostEqual(actual,restored,places=6)
            key.dispatch_event("keyup",{"key":"Enter"})
            page.wait_for_function("n=>startTrace.drums.slice(n).some(x=>x.lane===0&&x.offset===0)",arg=drum_len)
            self.assertTrue(page.evaluate("n=>startTrace.drums.slice(n).filter(x=>x.lane===0||x.lane===1).every(x=>x.offset===0)",drum_len))

            self.number(rhythm,1).click()
            expect(status).to_contain_text("Slot 1 · Drum Kit")
            expect(slider).to_have_attribute("aria-valuetext","Kick Start 0")
            self.turn(page,knob,8)
            expect(slider).to_have_attribute("aria-valuetext","Kick Start 8")
            self.assertEqual(receipts[-1],(1,8,[0x486faf]))
            self.assertEqual(len(receipts),3)
            page.wait_for_function("startTrace.drums.some(x=>x.lane===0&&x.sound===0&&x.offset===.03125)")
            self.assertTrue(page.evaluate("startTrace.drums.filter(x=>x.lane===1).every(x=>x.offset===0)"))
            self.assertEqual(page.evaluate("startTrace.scans.length"),scan_len+2)
            expect(rhythm).to_have_attribute("data-running","true")

    def test_stale_reply_cannot_cross_slot_or_mixer_and_note_does_not_send(self):
        from playwright.sync_api import expect

        with self.panel() as (page,rhythm,knob,receipts,held,control):
            slider = knob.locator("input")
            status = rhythm.locator("output").last
            fm = page.frame_locator("#fm")
            self.sample(rhythm)
            self.number(rhythm,2).click()
            expect(status).to_contain_text("Slot 2 · WTS")
            expect(slider).to_have_attribute("aria-valuetext","WTS Scan 48")
            scan_len = page.evaluate("startTrace.scans.length")

            def wait_real_reply():
                for _ in range(100):
                    if held:
                        break
                    page.wait_for_timeout(25)
                self.assertEqual(len(held),1)
                self.assertEqual(receipts[-1],(1,8,[0x486faf]))

            control["defer"]=True
            self.turn(page,knob,8)
            wait_real_reply()
            expect(slider).to_have_attribute("aria-valuetext","WTS Scan 48")
            self.number(rhythm,1).click()
            route, response = held.pop()
            route.fulfill(response=response)
            expect(status).to_contain_text("Slot 1 · Drum Kit")
            expect(slider).to_have_attribute("aria-valuetext","Kick Start 0")
            self.assertEqual(page.evaluate("startTrace.scans.length"),scan_len)

            # Even returning to the same route after a view change cannot resurrect a turn.
            self.turn(page,knob,8)
            wait_real_reply()
            glo = fm.get_by_role("button",name="GLO",exact=True)
            glo.press("Enter")
            expect(page.locator("#panelMixer")).to_be_visible()
            expect(slider).to_be_disabled()
            glo.press("Enter")
            expect(page.locator("#panelMixer")).to_be_hidden()
            expect(slider).to_have_attribute("aria-valuetext","Kick Start 0")
            route, response = held.pop()
            route.fulfill(response=response)
            rhythm.get_by_role("button",name="Note Expand").click()
            expect(slider).to_be_disabled()
            self.turn(page,knob,8)
            self.sample(rhythm)
            self.number(rhythm,1).click()
            expect(slider).to_have_attribute("aria-valuetext","Kick Start 0")
            pad = rhythm.get_by_role("button",name="Row 1 pad 1",exact=True)
            pad.focus()
            page.keyboard.down("Space")
            try:
                expect(slider).to_be_disabled()
                self.turn(page,knob,8)
            finally:
                page.keyboard.up("Space")
            expect(slider).to_have_attribute("aria-valuetext","Kick Start 0")
            self.assertEqual(len(receipts),2)
            control["defer"]=False
            slider.press("ArrowRight")
            expect(slider).to_have_attribute("aria-valuetext","Kick Start 1")
            self.assertEqual(receipts[-1],(1,1,[0x416faf]))
            self.assertEqual(page.evaluate("startTrace.scans.length"),scan_len)
            expect(rhythm).to_have_attribute("data-running","false")

            control["defer"]=True
            self.turn(page,knob,8)
            wait_real_reply()
            page.locator("#load").click()
            expect(status).to_have_text("00_Buddy · Buddy Backbeat · Drum Kit")
            expect(slider).to_be_disabled()
            route, response = held.pop()
            route.fulfill(response=response)
            self.sample(rhythm)
            self.number(rhythm,1).click()
            expect(slider).to_have_attribute("aria-valuetext","Kick Start 0")
            self.assertEqual(len(receipts),4)

    def test_held_native_kit_start_locks_only_nearest_hit_and_release_restores_base(self):
        from playwright.sync_api import expect
        with self.panel(allow_save=True) as (page,rhythm,knob,receipts,_,__):
            slider=knob.locator("input")
            self.sample(rhythm)
            self.number(rhythm,1).click()
            expect(slider).to_have_attribute("aria-valuetext","Kick Start 0")
            kick=rhythm.get_by_role("button",name="Row 3 pad 5",exact=True)
            snare=rhythm.get_by_role("button",name="Row 3 pad 6",exact=True)
            kick.hover()
            page.mouse.down()
            try:
                expect(slider).to_have_attribute("aria-valuetext","Kick LOCK step 1 Start 0")
                slider.press("End")
                expect(slider).to_have_attribute("aria-valuetext","Kick LOCK step 1 Start 16")
                self.assertEqual(receipts[-1],(1,16,[0x506faf]))
                snare.dispatch_event("keydown",{"key":"Enter"})
                try:
                    expect(slider).to_have_attribute("aria-valuetext","Snare LOCK step 13 Start 0")
                    slider.press("End")
                    expect(slider).to_have_attribute("aria-valuetext","Snare LOCK step 13 Start 16")
                finally:
                    snare.dispatch_event("keyup",{"key":"Enter"})
                expect(slider).to_have_attribute("aria-valuetext","Kick LOCK step 1 Start 16")
                slider.press("ArrowRight")
                expect(slider).to_have_attribute("aria-valuetext","Kick LOCK step 1 Start 17")
            finally:
                page.mouse.up()
            expect(slider).to_have_attribute("aria-valuetext","Kick Start 0")
            slider.press("ArrowRight")
            expect(slider).to_have_attribute("aria-valuetext","Kick Start 1")
            offset_start=page.evaluate("startTrace.drums.length")
            rhythm.get_by_role("button",name="Play",exact=True).click()
            page.wait_for_function("n=>startTrace.drums.slice(n).filter(x=>x.lane===1).length>=2",arg=offset_start)
            entries=page.evaluate("n=>startTrace.drums.slice(n)",offset_start)
            kicks=[x["offset"] for x in entries if x["lane"]==0]
            snares=[x["offset"] for x in entries if x["lane"]==1]
            self.assertEqual(kicks[:3],[17/256,1/256,1/256])
            self.assertEqual(snares[:2],[0,16/256])
            rhythm.get_by_role("button",name="Stop",exact=True).click()
            before=page.evaluate("fetch('/api/simulator/buddy-backbeat').then(r=>r.json())")
            self.assertEqual(before["revision"],1)
            self.assertTrue(all("buddyKitStart" not in s for s in before["pattern"]["steps"]))
            rhythm.get_by_role("button",name="Setup Save",exact=True).click()
            expect(rhythm.locator("output").last).to_contain_text("Saved Buddy Backbeat")
            saved=page.evaluate("fetch('/api/simulator/buddy-backbeat').then(r=>r.json())")
            self.assertEqual(saved["revision"],2)
            self.assertEqual([(i,s["buddyKitStart"]) for i,s in enumerate(saved["pattern"]["steps"])
                              if "buddyKitStart" in s],[(0,17),(64+12,16)])
            self.assertEqual(saved["pattern"]["tracks"][0]["macro"][1],1)
            self.assertEqual(saved["pattern"]["tracks"][1]["macro"][1],0)
            rhythm.get_by_role("button",name="Reload Buddy Backbeat",exact=True).click()
            expect(rhythm.locator("output").last).to_contain_text("Drum Kit")
            self.sample(rhythm)
            self.number(rhythm,1).click()
            kick.hover();page.mouse.down()
            try:
                expect(slider).to_have_attribute("aria-valuetext","Kick LOCK step 1 Start 17")
            finally:
                page.mouse.up()
            expect(slider).to_have_attribute("aria-valuetext","Kick Start 1")


    def test_late_held_lock_turn_does_not_redirect_to_released_sound(self):
        from playwright.sync_api import expect
        with self.panel() as (page,rhythm,knob,receipts,held,control):
            slider=knob.locator("input")
            self.sample(rhythm)
            self.number(rhythm,1).click()
            kick=rhythm.get_by_role("button",name="Row 3 pad 5",exact=True)
            kick.hover();page.mouse.down()
            expect(slider).to_have_attribute("aria-valuetext","Kick LOCK step 1 Start 0")
            control["defer"]=True
            slider.press("End")
            for _ in range(100):
                if held:
                    break
                page.wait_for_timeout(25)
            self.assertEqual(receipts[-1],(1,16,[0x506faf]))
            self.assertEqual(len(held),1)
            page.mouse.up()
            route,response=held.pop()
            route.fulfill(response=response)
            control["defer"]=False
            expect(slider).to_have_attribute("aria-valuetext","Kick Start 0")
            kick.hover();page.mouse.down()
            try:
                expect(slider).to_have_attribute("aria-valuetext","Kick LOCK step 1 Start 0")
            finally:
                page.mouse.up()
            hat=rhythm.get_by_role("button",name="Row 3 pad 7",exact=True)
            hat.hover();page.mouse.down()
            try:
                expect(slider).to_have_attribute("aria-valuetext","Hat Start 0")
                slider.press("ArrowRight")
                expect(slider).to_have_attribute("aria-valuetext","Hat Start 1")
            finally:
                page.mouse.up()
            expect(slider).to_have_attribute("aria-valuetext","Hat Start 1")


    def test_held_kit_fill_lock_is_section_local_and_saved(self):
        import re
        from playwright.sync_api import expect
        with self.panel(allow_save=True) as (page,rhythm,knob,receipts,_,__):
            slider=knob.locator("input")
            drive=rhythm.get_by_role("slider",name="Drive",exact=True)
            cutoff=rhythm.get_by_role("slider",name="Cutoff",exact=True)
            self.sample(rhythm);self.number(rhythm,1).click()
            expect(slider).to_have_attribute("aria-valuetext","Kick Start 0")
            rhythm.get_by_role("button",name="Play",exact=True).click()
            page.get_by_role("button",name="Cue Fill",exact=True).click()
            expect(page.locator("#cueStatus")).to_contain_text("Live: Fill",timeout=7000)
            kick=rhythm.get_by_role("button",name="Row 3 pad 5",exact=True)
            kick.dispatch_event("keydown",{"key":"Enter"})
            try:
                expect(slider).to_have_attribute("aria-valuetext",re.compile(r"Kick Fill LOCK step (1|9|11) Start 0"))
                step=int(slider.get_attribute("aria-valuetext").split()[-3])-1
                slider.press("End");drive.press("End");cutoff.press("Home")
                expect(slider).to_have_attribute("aria-valuetext",f"Kick Fill LOCK step {step+1} Start 16")
                expect(drive).to_have_attribute("aria-valuetext",f"Kick Fill LOCK step {step+1} Drive 16")
                expect(cutoff).to_have_attribute("aria-valuetext",f"Kick Fill LOCK step {step+1} Cutoff 111")
                self.assertTrue(receipts)
                before=page.evaluate("startTrace.drums.length")
                page.wait_for_function("n=>startTrace.drums.slice(n).some(x=>x.lane===0&&x.offset===16/256&&x.drive!==null)",arg=before,timeout=7000)
                fill_hits=page.evaluate("n=>startTrace.drums.slice(n).filter(x=>x.lane===0)",before)
                locked=next(x for x in fill_hits if x["offset"]==16/256 and x["drive"] is not None)
                self.assertGreater(locked["drive"],.25)
                self.assertTrue(all(x["offset"] in (0,16/256) for x in fill_hits))
            finally:
                kick.dispatch_event("keyup",{"key":"Enter"})
            expect(slider).to_have_attribute("aria-valuetext","Kick Start 0")
            page.get_by_role("button",name="Cue Verse",exact=True).click()
            expect(page.locator("#cueStatus")).to_contain_text("Next: Verse")
            kick.dispatch_event("keydown",{"key":"Enter"})
            try:
                expect(slider).to_have_attribute("aria-valuetext",re.compile(r"Kick Fill LOCK step (1|9|11) Start (0|16)"))
                expect(page.locator("#cueStatus")).to_contain_text("Live: Verse",timeout=7000)
                expect(slider).to_be_disabled()
                expect(drive).to_be_disabled()
                expect(cutoff).to_be_disabled()
                count=len(receipts)
                slider.evaluate("e=>{e.value=32;e.dispatchEvent(new Event('input',{bubbles:true}));}")
                self.assertEqual(len(receipts),count)
            finally:
                kick.dispatch_event("keyup",{"key":"Enter"})
            expect(slider).to_have_attribute("aria-valuetext","Kick Start 0")
            before=page.evaluate("startTrace.drums.length")
            page.wait_for_function("n=>startTrace.drums.slice(n).filter(x=>x.lane===0).length>=3",arg=before,timeout=7000)
            verse=page.evaluate("n=>startTrace.drums.slice(n).filter(x=>x.lane===0)",before)
            self.assertTrue(all(x["offset"]==0 and x["drive"] is None for x in verse),verse)
            self.assertLess(locked["cutoff"],verse[0]["cutoff"])
            rhythm.get_by_role("button",name="Stop",exact=True).click()
            expect(rhythm.get_by_role("button",name="Setup Save",exact=True)).to_be_enabled()
            before=page.evaluate("fetch('/api/simulator/buddy-backbeat').then(r=>r.json())")
            self.assertEqual(before["revision"],1)
            rhythm.get_by_role("button",name="Setup Save",exact=True).click()
            expect(rhythm.locator("output").last).to_contain_text("Saved Buddy Backbeat")
            saved=page.evaluate("fetch('/api/simulator/buddy-backbeat').then(r=>r.json())")
            self.assertEqual(saved["revision"],2)
            self.assertEqual(saved["pattern"]["steps"],before["pattern"]["steps"])
            self.assertEqual(saved["pattern"]["tracks"],before["pattern"]["tracks"])
            fills=saved["pattern"]["fillEdits"]
            self.assertEqual([(i,h) for i,h in enumerate(fills) if h is not None],[(step,dict(on=True,velocity=96,repeats=1,buddyKitStart=16,buddyKitDrive=16,buddyKitCutoff=111))])
            rhythm.get_by_role("button",name="Reload Buddy Backbeat",exact=True).click()
            expect(rhythm.locator("output").last).to_contain_text("Drum Kit")
            self.sample(rhythm);self.number(rhythm,1).click()
            rhythm.get_by_role("button",name="Play",exact=True).click()
            before=page.evaluate("startTrace.drums.length")
            page.get_by_role("button",name="Cue Fill",exact=True).click()
            expect(page.locator("#cueStatus")).to_contain_text("Live: Fill",timeout=7000)
            page.wait_for_function("n=>startTrace.drums.slice(n).some(x=>x.lane===0&&x.offset===16/256&&x.drive!==null)",arg=before,timeout=7000)
            rhythm.get_by_role("button",name="Stop",exact=True).click()


    def test_fill_generated_hit_can_lock_but_empty_lane_cannot_edit_base(self):
        import re
        from playwright.sync_api import expect
        pattern=sim.new_backbeat()
        pattern["patternLength"]=32
        for step in pattern["steps"][64:128]:
            step["on"]=False
        with self.panel(allow_save=True,pattern=pattern) as (page,rhythm,knob,receipts,_,__):
            slider=knob.locator("input")
            self.sample(rhythm);self.number(rhythm,1).click()
            rhythm.get_by_role("button",name="Play",exact=True).click()
            page.get_by_role("button",name="Cue Fill",exact=True).click()
            expect(page.locator("#cueStatus")).to_contain_text("Live: Fill",timeout=7000)
            hat=rhythm.get_by_role("button",name="Row 3 pad 7",exact=True)
            hat.dispatch_event("keydown",{"key":"Enter"})
            try:
                expect(slider).to_be_disabled()
                count=len(receipts)
                slider.evaluate("e=>{e.value=16;e.dispatchEvent(new Event('input',{bubbles:true}));}")
                self.assertEqual(len(receipts),count)
            finally:
                hat.dispatch_event("keyup",{"key":"Enter"})
            expect(slider).to_have_attribute("aria-valuetext","Hat Start 0")
            snare=rhythm.get_by_role("button",name="Row 3 pad 6",exact=True)
            snare.dispatch_event("keydown",{"key":"Enter"})
            try:
                expect(slider).to_have_attribute("aria-valuetext",re.compile(r"Snare Fill LOCK step (14|15|16) Start 0"))
                step=int(slider.get_attribute("aria-valuetext").split()[-3])-1
                slider.press("End")
                expect(slider).to_have_attribute("aria-valuetext",f"Snare Fill LOCK step {step+1} Start 16")
            finally:
                snare.dispatch_event("keyup",{"key":"Enter"})
            expect(slider).to_have_attribute("aria-valuetext","Snare Start 0")
            before=page.evaluate("startTrace.drums.length")
            page.wait_for_function("n=>startTrace.drums.slice(n).some(x=>x.lane===1&&x.offset>0)",arg=before,timeout=7000)
            rhythm.get_by_role("button",name="Stop",exact=True).click()
            rhythm.get_by_role("button",name="Setup Save",exact=True).click()
            expect(rhythm.locator("output").last).to_contain_text("Saved Buddy Backbeat")
            saved=page.evaluate("fetch('/api/simulator/buddy-backbeat').then(r=>r.json())")["pattern"]
            self.assertEqual(saved["steps"],pattern["steps"])
            self.assertEqual(saved["tracks"],pattern["tracks"])
            self.assertEqual([(i,h) for i,h in enumerate(saved["fillEdits"]) if h is not None],[(16+step,dict(on=True,velocity=[68,86,108][step-13],repeats=1,buddyKitStart=16))])


    def test_held_kit_cutoff_and_drive_affect_only_the_real_target_hit(self):
        from playwright.sync_api import expect
        with self.panel(allow_save=True) as (page,rhythm,_,__,___,____):
            self.sample(rhythm);self.number(rhythm,1).click()
            drive=rhythm.get_by_role("slider",name="Drive",exact=True)
            cutoff=rhythm.get_by_role("slider",name="Cutoff",exact=True)
            expect(drive).to_have_attribute("aria-valuetext","Kick Drive 0")
            expect(cutoff).to_have_attribute("aria-valuetext","Kick Cutoff 127")
            kick=rhythm.get_by_role("button",name="Row 3 pad 5",exact=True)
            snare=rhythm.get_by_role("button",name="Row 3 pad 6",exact=True)
            kick.hover();page.mouse.down()
            try:
                expect(drive).to_have_attribute("aria-valuetext","Kick LOCK step 1 Drive 0")
                drive.press("End")
                expect(drive).to_have_attribute("aria-valuetext","Kick LOCK step 1 Drive 16")
                snare.dispatch_event("keydown",{"key":"Enter"})
                try:
                    expect(cutoff).to_have_attribute("aria-valuetext","Snare LOCK step 13 Cutoff 127")
                    cutoff.press("Home")
                    expect(cutoff).to_have_attribute("aria-valuetext","Snare LOCK step 13 Cutoff 111")
                finally:
                    snare.dispatch_event("keyup",{"key":"Enter"})
                expect(cutoff).to_have_attribute("aria-valuetext","Kick LOCK step 1 Cutoff 127")
            finally:
                page.mouse.up()
            expect(drive).to_have_attribute("aria-valuetext","Kick Drive 0")
            expect(cutoff).to_have_attribute("aria-valuetext","Kick Cutoff 127")
            before=page.evaluate("startTrace.drums.length")
            rhythm.get_by_role("button",name="Play",exact=True).click()
            page.wait_for_function("n=>startTrace.drums.slice(n).filter(x=>x.lane===1).length>=2",arg=before)
            entries=page.evaluate("n=>startTrace.drums.slice(n)",before)
            k=[x for x in entries if x["lane"]==0]
            s=[x for x in entries if x["lane"]==1]
            self.assertGreater(k[0]["drive"],.25)
            self.assertIsNone(k[1]["drive"])
            self.assertIsNone(k[2]["drive"])
            self.assertAlmostEqual(k[0]["cutoff"],k[1]["cutoff"],delta=1)
            self.assertIsNone(s[0]["drive"])
            self.assertIsNone(s[1]["drive"])
            self.assertLess(s[1]["cutoff"],s[0]["cutoff"]*.6)
            rhythm.get_by_role("button",name="Stop",exact=True).click()
            drive.press("ArrowRight")
            expect(drive).to_have_attribute("aria-valuetext","Kick Drive 1")
            rhythm.get_by_role("button",name="Setup Save",exact=True).click()
            expect(rhythm.locator("output").last).to_contain_text("Saved Buddy Backbeat")
            saved=page.evaluate("fetch('/api/simulator/buddy-backbeat').then(r=>r.json())")["pattern"]
            self.assertEqual(saved["steps"][0]["buddyKitDrive"],16)
            self.assertEqual(saved["steps"][64+12]["buddyKitCutoff"],111)
            self.assertNotIn("buddyKitDrive",saved["steps"][8])
            self.assertNotIn("buddyKitCutoff",saved["steps"][64+4])
            self.assertEqual(saved["tracks"][0]["macro"][4],1)
            self.assertEqual(saved["tracks"][1]["macro"][6],127)
            rhythm.get_by_role("button",name="Reload Buddy Backbeat",exact=True).click()
            expect(rhythm.locator("output").last).to_contain_text("Drum Kit")
            before=page.evaluate("startTrace.drums.length")
            rhythm.get_by_role("button",name="Play",exact=True).click()
            page.wait_for_function("n=>startTrace.drums.slice(n).filter(x=>x.lane===1).length>=2",arg=before)
            entries=page.evaluate("n=>startTrace.drums.slice(n)",before)
            k=[x for x in entries if x["lane"]==0]
            s=[x for x in entries if x["lane"]==1]
            self.assertGreater(k[0]["drive"],k[1]["drive"])
            self.assertAlmostEqual(k[1]["drive"],k[2]["drive"],places=5)
            self.assertLess(s[1]["cutoff"],s[0]["cutoff"]*.6)
            rhythm.get_by_role("button",name="Stop",exact=True).click()
