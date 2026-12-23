"""Sample View Record assigns the played sample to the real lane visit."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm")
class LiveSampleFlip(unittest.TestCase):
    def test_snap_and_micro_flip_preserve_default_macro_points_and_neighbor(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            original=call(url)
            pattern=original["pattern"]
            pattern["bpm"]=60
            pattern["tracks"][0].update(stockStepLength=16,stockStart=4,stockEnd=5,
                                         stockSyncRate=0,stockPlayOrder="reverse")
            pattern["steps"]=[{"on":False,"velocity":96,"repeats":1} for _ in range(512)]
            pattern["steps"][4]["stockMacroAutomation"]={"1":12}
            pattern["steps"][5]={"on":True,"velocity":51,"repeats":1,"microSteps":1,"gate":2,
                                 "probability":6,"samplePitch":7,"stockMacroAutomation":{"0":100}}
            pattern["steps"][73]={"on":True,"velocity":56,"repeats":1}
            call(url,{"revision":original["revision"],"pattern":pattern})
            saved=call(url)["pattern"]
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page()
                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                      const flips=[],drum=rig.drum.bind(rig);
                      rig.drum=(...args)=>{
                        const source=drum(...args);
                        flips.push({sound:args[0],velocity:args[1],lane:args[4],macro:[...args[3]],
                          actual:source.buffer===rig.drums[args[0]],recording:clock!==null});
                        return source;
                      };
                      window.flipRecProbe={hits:flips,state:()=>structuredClone({steps,tracks}),
                        tapWhen(fraction,sound){
                          const visits=drumPadStepClock.lanes[0],now=rig.ctx.currentTime;
                          const current=visits.findLast(v=>v.at<=now);
                          if(current?.column!==5||!(current.end>current.at))return false;
                          const at=current.at+(current.end-current.at)*fraction;
                          if(now<at||now>at+.04||visits.at(-1)!==current)return false;
                          // Reuse the real lane visits, with deterministic audible timestamp
                          // independent of the runner's device output buffer size.
                          const clock=rig.ctx.getOutputTimestamp;
                          rig.ctx.getOutputTimestamp=()=>({contextTime:at});
                          try{
                            const button=pad[16+sound];
                            button.dispatchEvent(new KeyboardEvent("keydown",{code:"Enter",key:"Enter",bubbles:true}));
                            button.dispatchEvent(new KeyboardEvent("keyup",{code:"Enter",key:"Enter",bubbles:true}));
                          }finally{rig.ctx.getOutputTimestamp=clock;}
                          return true;
                        }
                      };
                    """)
                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                page.locator("#sampleKey").click()
                grid=page.get_by_role("group",name="Rhythm Sample pads")
                record=page.locator("#recordOrgan")
                play=page.locator("#play")
                state=page.evaluate("flipRecProbe.state()")
                expect(record).to_have_accessible_name("Arm Sample Flip recording")
                record.click()
                grid.locator('[data-sample-choice="5"]').press("Enter")
                self.assertEqual(page.evaluate("flipRecProbe.state()"),state)
                play.click()
                expect(play).to_have_accessible_name("Stop")
                page.wait_for_function("flipRecProbe.tapWhen(.73,5)",polling=5)
                page.wait_for_function("flipRecProbe.state().steps[4].sampleFlip===5")
                snapped=page.evaluate("flipRecProbe.state()")
                self.assertEqual(snapped["steps"][4],{"on":True,"velocity":127,"repeats":1,
                                                      "stockMacroAutomation":{"1":12},"sampleFlip":5})
                self.assertEqual(snapped["steps"][5],state["steps"][5])
                expect(grid.locator('[data-sample-step="5"]')).to_have_attribute("data-sample-flipped","true")
                page.keyboard.down("Shift")
                expect(record).to_have_accessible_name("Disable Record Quantise")
                record.click()
                expect(record).to_have_attribute("data-record-quantise","off")
                page.keyboard.up("Shift")
                page.locator("#velocityKey").click(modifiers=["Shift"])
                page.wait_for_function("flipRecProbe.tapWhen(.66,3)",polling=5)
                page.wait_for_function("flipRecProbe.state().steps[5].sampleFlip===3")
                edited=page.evaluate("flipRecProbe.state()")
                self.assertEqual(edited["steps"][5],{"on":True,"velocity":96,"repeats":1,
                                                     "microSteps":17,"gate":2,"stockMacroAutomation":{"0":100},
                                                     "sampleFlip":3})
                self.assertEqual(edited["tracks"],state["tracks"])
                self.assertEqual([i for i,x in enumerate(edited["steps"]) if x!=state["steps"][i]],[4,5])
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("Disarm Sample Flip recording")
                self.assertEqual(call(url)["pattern"],saved)
                # View changes disarm without spilling into the neighboring track.
                page.get_by_role("button",name="Track 2",exact=True).click()
                page.locator("#sampleKey").click()
                expect(record).to_have_accessible_name("Arm Sample Flip recording")
                play.click()
                self.assertEqual(page.evaluate("flipRecProbe.state()"),edited)
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 3")
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 3")
                self.assertEqual(page.evaluate("flipRecProbe.state()"),edited)
                play.click()
                page.wait_for_function("flipRecProbe.hits.some(h=>h.lane===0&&h.sound===3)&&flipRecProbe.hits.some(h=>h.lane===0&&h.sound===5)")
                play.click()
                hits=page.evaluate("flipRecProbe.hits.filter(h=>h.lane===0&&h.recording)")
                self.assertTrue(all(h["actual"] for h in hits))
                self.assertEqual({(h["sound"],h["velocity"]) for h in hits},{(3,96),(5,127)})
                self.assertTrue(any(h["sound"]==3 and h["macro"][0]==100 for h in hits))
