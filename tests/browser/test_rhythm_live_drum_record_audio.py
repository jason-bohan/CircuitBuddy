"""Record stock Drum Pads into their own running lane, then play the saved hits."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmLiveDrumRecord(unittest.TestCase):
    def test_armed_taps_capture_lane_time_velocity_and_reopen(self):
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
                        response=route.fetch()
                        route.fulfill(response=response,body=response.text()+"""
                            steps=steps.map(()=>({on:false,velocity:96,repeats:1}));
                            patternLength=16;$("tempo").value=60;
                            tracks[0].stockStepLength=16;
                            tracks[0].stockStart=3;tracks[0].stockEnd=3;
                            tracks[1].stockStepLength=16;
                            tracks[1].stockStart=10;tracks[1].stockEnd=10;
                            steps[3]={on:true,velocity:54,repeats:1,gate:3,probability:8};
                            steps[74].stockMacroAutomation={0:98};steps[74].stockMixerAutomation={volume:55,pan:-20,delay:40};
                            const hits=[],drum=rig.drum.bind(rig),mixEvents=[],mix=rig.scheduleRhythmMix.bind(rig);
                            rig.scheduleRhythmMix=(lane,values,at)=>{mixEvents.push({lane,values});mix(lane,values,at);};
                            rig.drum=(...args)=>{hits.push(args);return drum(...args);};
                            window.drumRecProbe={
                              state:()=>steps.map(hit=>({...hit})),hits,mixEvents,
                              async heard(args){
                                const ctx=new OfflineAudioContext(1,24000,48000);
                                const probe=new rig.constructor({stockSampleTuning:()=>true});
                                probe.ctx=ctx;probe.filter=ctx.createGain();probe.filter.connect(ctx.destination);
                                probe.drums=Array.from({length:8},(_,i)=>probe.makeDrum(i));
                                probe.drum(args[0],args[1],0,args[3],args[4],args[5]);
                                const data=(await ctx.startRendering()).getChannelData(0);
                                return data.slice(0,1200).reduce((sum,x)=>sum+x*x,0);
                              }
                            };
                            render();
                        """)

                    page.route("**/lab.js",instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.locator("#sampleRecKey").click(modifiers=["Shift"])
                    pads=page.get_by_role("group",name="Live Drum Pads")
                    record=page.locator("#recordOrgan")
                    play=page.locator("#play")
                    original=page.evaluate("drumRecProbe.state()")
                    expect(record).to_have_accessible_name("Arm Drum Pads recording")

                    def tap(n,pressure):
                        pad=pads.get_by_role("button",name=f"Play Track {n}",exact=True)
                        pad.dispatch_event("pointerdown",{"pointerId":83,"button":0,"pointerType":"touch","pressure":pressure})
                        pad.dispatch_event("pointerup",{"pointerId":83,"button":0,"pointerType":"touch"})

                    record.click()
                    tap(2,.35)
                    self.assertEqual(page.evaluate("drumRecProbe.state()"),original)
                    expect(page.locator("#viewInfo")).to_contain_text("Press Play")
                    play.click()
                    expect(play).to_have_accessible_name("Stop")
                    page.wait_for_function("drumRecProbe.hits.filter(a=>a[4]===0).length>=2")

                    tap(1,.5)
                    page.wait_for_function("drumRecProbe.state()[3].velocity===64")
                    page.locator("#velocityKey").click(modifiers=["Shift"])
                    tap(2,.21)
                    page.wait_for_function("drumRecProbe.state()[74].on")
                    changed=page.evaluate("drumRecProbe.state()")
                    self.assertEqual(changed[3],{**original[3],"velocity":64})
                    self.assertEqual(changed[74],{"on":True,"velocity":96,"repeats":1,"stockMacroAutomation":{"0":98},
                                                      "stockMixerAutomation":{"volume":55,"pan":-20,"delay":40}})
                    self.assertEqual([i for i,x in enumerate(changed) if x!=original[i]],[3,74])
                    self.assertFalse(page.evaluate("Boolean(localStorage.getItem('circuitbuddy.pattern.v3'))"))

                    latch=pads.get_by_role("button",name="Latch repeat rate",exact=True)
                    rate=pads.get_by_role("button",name="1/16",exact=True)
                    record.click()
                    latch.click()
                    rate.click()
                    expect(rate).to_have_attribute("aria-pressed","true")
                    tap(3,.7)
                    self.assertEqual(page.evaluate("drumRecProbe.state()"),changed)
                    latch.click()
                    tap(4,.7)
                    self.assertEqual(page.evaluate("drumRecProbe.state()"),changed)
                    record.click()
                    play.click()
                    expect(record).to_have_attribute("aria-pressed","false")
                    page.locator("#save").click()
                    page.reload()
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    self.assertEqual(page.evaluate("drumRecProbe.state()"),changed)
                    play.click()
                    page.wait_for_function("drumRecProbe.hits.some(a=>a[4]===1)")
                    play.click()
                    for lane,velocity in [(0,64),(1,96)]:
                        hits=page.evaluate("n=>drumRecProbe.hits.filter(a=>a[4]===n)",lane)
                        self.assertTrue(hits)
                        self.assertTrue(all(a[1]==velocity for a in hits))
                        self.assertGreater(page.evaluate("(args)=>drumRecProbe.heard(args)",hits[0]),.01)
                        if lane==1:
                            self.assertTrue(all(a[3][0]==98 for a in hits))
                            self.assertIn({"lane":1,"values":{"volume":55,"pan":-.2,"delay":40}},page.evaluate("drumRecProbe.mixEvents"))
            finally:
                server.shutdown()
                thread.join(timeout=2)
