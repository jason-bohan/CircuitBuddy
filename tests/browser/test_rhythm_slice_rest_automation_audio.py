"""A new live Slice Note hit must preserve automation on an existing rest."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm")
class SliceRestAutomation(unittest.TestCase):
    def test_live_slice_record_retains_macro_and_mixer_points(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            before=call(url)
            pattern=before["pattern"]
            pattern["bpm"]=60
            pattern["steps"]=[{"on":False,"velocity":96,"repeats":1} for _ in range(512)]
            pattern["tracks"][2].update(stockStepLength=16,stockStart=5,stockEnd=5,
                                        sampleNoteMode="slice",sampleSliceCount=4)
            pattern["steps"][133].update(stockMacroAutomation={"0":98},
                                         stockMixerAutomation={"volume":55,"pan":-20,"delay":40})
            call(url,{"revision":before["revision"],"pattern":pattern})
            original=call(url)["pattern"]
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,args=["--mute-audio"]) as browser:
                page=browser.new_page()

                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                      const restHits=[],restMix=[],drum=rig.drum.bind(rig),mix=rig.scheduleRhythmMix.bind(rig);
                      rig.drum=(...args)=>{restHits.push(structuredClone(args));return drum(...args);};
                      rig.scheduleRhythmMix=(lane,values,at)=>{restMix.push({lane,values});mix(lane,values,at);};
                      window.sliceRestProbe={hits:restHits,mix:restMix,
                        column:()=>{if(!rig.ctx)return null;const now=rig.ctx.currentTime,audible=rig.ctx.getOutputTimestamp?.().contextTime;
                          return drumPadStepClock.columnAt(2,Number.isFinite(audible)&&audible>0&&audible<=now?audible:now);},
                        steps:()=>structuredClone(steps)};
                    """)

                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                page.get_by_role("button",name="Track 3",exact=True).click()
                page.locator("#seqView").click()
                grid=page.get_by_role("group",name="Slice Note pads")
                record=page.locator("#recordOrgan")
                play=page.locator("#play")
                record.click()
                play.click()
                page.wait_for_function("sliceRestProbe.column()===5")
                pad=grid.get_by_role("button",name="Slice 3",exact=True)
                pad.dispatch_event("pointerdown",{"pointerId":83,"button":0,"pointerType":"touch","pressure":.5})
                pad.dispatch_event("pointerup",{"pointerId":83,"button":0,"pointerType":"touch"})
                page.wait_for_function("sliceRestProbe.steps()[133].on")
                changed=page.evaluate("sliceRestProbe.steps()")
                self.assertEqual(changed[133],{**original["steps"][133],"on":True,"velocity":64,
                                               "sampleSlice":{"index":2,"count":4}})
                self.assertEqual([i for i,s in enumerate(changed) if s!=original["steps"][i]],[133])
                self.assertEqual(call(url)["pattern"],original)
                play.click()
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 3")
                self.assertEqual(call(url)["pattern"]["steps"],changed)
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 3")
                play.click()
                page.wait_for_function("sliceRestProbe.hits.some(a=>a[4]===2&&a[5]?.slice?.index===2)")
                play.click()
                hit=page.evaluate("sliceRestProbe.hits.find(a=>a[4]===2&&a[5]?.slice?.index===2)")
                self.assertEqual(hit[3][0],98)
                self.assertIn({"lane":2,"values":{"volume":55,"pan":-.2,"delay":40}},page.evaluate("sliceRestProbe.mix"))
