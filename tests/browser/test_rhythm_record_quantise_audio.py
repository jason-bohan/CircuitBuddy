"""Record before/after the snap boundary and play the saved micro-timing."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmRecordQuantise(unittest.TestCase):
    def test_snap_and_micro_hits_follow_running_lane_and_reopen(self):
        from playwright.sync_api import expect, sync_playwright

        web = Path(__file__).resolve().parents[2] / "web"
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietServer, directory=str(web))) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                    args=["--mute-audio", "--autoplay-policy=no-user-gesture-required"],
                ) as browser:
                    page = browser.new_page()

                    def instrument(route):
                        response = route.fetch()
                        route.fulfill(response=response, body=response.text() + """
                          steps=steps.map(()=>({on:false,velocity:96,repeats:1}));
                          patternLength=16;$("tempo").value=60;
                          Object.assign(tracks[0],{stockStepLength:16,stockStart:4,stockEnd:5,
                            stockSyncRate:0,stockPlayOrder:"reverse"});
                          steps[5]={on:true,velocity:51,repeats:1,microSteps:1,gate:2,probability:8};
                          steps[73]={on:true,velocity:56,repeats:1};
                          const hits=[],play=rig.drum.bind(rig);
                          rig.drum=(...args)=>{hits.push(args);return play(...args);};
                          window.quantProbe={hits,state:()=>steps,tapWhen(fraction){
                            const visits=drumPadStepClock.lanes[0],now=rig.ctx.currentTime;
                            const current=visits.findLast(v=>v.at<=now);
                            if(current?.column!==5||!(current.end>current.at))return false;
                            const at=current.at+(current.end-current.at)*fraction;
                            if(now<at||now>at+.04||visits.at(-1)!==current)return false;
                            // Keep assertion timing independent of platform output buffer size.
                            const clock=rig.ctx.getOutputTimestamp;
                            rig.ctx.getOutputTimestamp=()=>({contextTime:at});
                            const pad=liveDrumPads[0];
                            try{
                              pad.dispatchEvent(new PointerEvent("pointerdown",
                                {pointerId:88,button:0,pointerType:"touch",pressure:.5}));
                              pad.dispatchEvent(new PointerEvent("pointerup",{pointerId:88}));
                            }finally{rig.ctx.getOutputTimestamp=clock;}
                            return true;
                          },async energy(args){
                            const ctx=new OfflineAudioContext(1,2400,48000);
                            const probe=new rig.constructor({stockSampleTuning:()=>true});
                            probe.ctx=ctx;probe.filter=ctx.createGain();probe.filter.connect(ctx.destination);
                            probe.drums=Array.from({length:8},(_,i)=>probe.makeDrum(i));
                            probe.drum(args[0],args[1],0,args[3],args[4],args[5]);
                            const pcm=(await ctx.startRendering()).getChannelData(0);
                            return pcm.reduce((sum,value)=>sum+value*value,0);
                          }};
                          render();
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.locator("#sampleRecKey").click(modifiers=["Shift"])
                    record, play = page.locator("#recordOrgan"), page.locator("#play")
                    initial = page.evaluate("quantProbe.state()")
                    page.keyboard.down("Shift")
                    expect(record).to_have_attribute("data-record-quantise", "on")
                    expect(record).to_have_accessible_name("Disable Record Quantise")
                    page.keyboard.up("Shift")
                    record.click()
                    play.click()
                    page.wait_for_function("quantProbe.tapWhen(.73)", polling=5)
                    page.wait_for_function("quantProbe.state()[4].on")
                    snapped = page.evaluate("quantProbe.state()")
                    self.assertEqual(snapped[4], {"on": True, "velocity": 64, "repeats": 1})
                    self.assertEqual(snapped[5], initial[5])

                    page.keyboard.down("Shift")
                    record.click()
                    expect(record).to_have_attribute("data-record-quantise", "off")
                    expect(record).to_have_accessible_name("Enable Record Quantise")
                    page.keyboard.up("Shift")
                    expect(record).to_have_attribute("aria-pressed", "true")
                    page.wait_for_function("quantProbe.tapWhen(.66)", polling=5)
                    play.click()
                    changed = page.evaluate("quantProbe.state()")
                    self.assertEqual(changed[5], {**initial[5], "velocity": 64, "microSteps": 17})
                    self.assertEqual([i for i, x in enumerate(changed) if x != initial[i]], [4, 5])
                    self.assertFalse(page.evaluate("Boolean(localStorage.getItem('circuitbuddy.pattern.v3'))"))

                    # The shared Record button must not inherit the Drum Pads
                    # shortcut or arming state when it becomes a capture control.
                    sample_rec = page.locator("#sampleRecKey")
                    sample_rec.click()
                    page.keyboard.down("Shift")
                    expect(record).to_have_accessible_name("Start resampling")
                    expect(record).to_have_attribute("aria-pressed", "false")
                    self.assertIsNone(record.get_attribute("data-record-quantise"))
                    page.keyboard.up("Shift")
                    sample_rec.click(modifiers=["Shift"])
                    page.keyboard.down("Shift")
                    expect(record).to_have_attribute("data-record-quantise", "off")
                    expect(record).to_have_attribute("aria-pressed", "false")
                    page.keyboard.up("Shift")
                    self.assertEqual(page.evaluate("quantProbe.state()"), changed)

                    page.locator("#save").click()
                    page.reload()
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    self.assertEqual(page.evaluate("quantProbe.state()"), changed)
                    play.click()
                    page.wait_for_function("quantProbe.hits.filter(a=>a[4]===0).length>=3")
                    play.click()
                    hits = page.evaluate("quantProbe.hits.filter(a=>a[4]===0).slice(0,3)")
                    self.assertAlmostEqual(hits[1][2] - hits[0][2], 4/6, delta=.02)
                    self.assertAlmostEqual(hits[2][2] - hits[0][2], 1, delta=.02)
                    self.assertGreater(page.evaluate("a=>quantProbe.energy(a)", hits[1]), .01)
            finally:
                server.shutdown()
                thread.join(timeout=2)
