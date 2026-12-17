"""Exercise one real app knob on actual guest-confirmed WTS and Kick routes."""
import importlib.util
import os
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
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
  const original=AudioBufferSourceNode.prototype.start;
  AudioBufferSourceNode.prototype.start=function(when,offset,duration){
    startTrace.drums.push({lane,sound,offset,duration});
    return original.call(this,when,offset,duration);
  };
  try {return beforeDrum.call(this,sound,velocity,at,macro,lane);}
  finally {AudioBufferSourceNode.prototype.start=original;}
};
"""


@unittest.skipUnless(importlib.util.find_spec("unicorn") and os.getenv("CB_BROWSER_BUDDY_KNOBS_TEST"),
                     "Install Unicorn and set CB_BROWSER_BUDDY_KNOBS_TEST to run Chromium")
class BuddyContextualKnobs(unittest.TestCase):
    @contextmanager
    def panel(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, sync_playwright() as pw:
            folder = Path(card, "00_Buddy", "Buddy Backbeat")
            original = sim.new_backbeat()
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
