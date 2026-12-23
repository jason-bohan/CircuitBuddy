"""Record stock Track FX Delay/Reverb while playing each lane's actual pattern."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_SENDS_TEST") == "1", "opt-in Chromium Rhythm")
class SendLiveAutomation(unittest.TestCase):
    def test_record_delay_reverb_independent_lanes_and_base_values(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            original=call(url)
            pattern=original["pattern"]
            pattern["bpm"]=40
            pattern["tracks"][0].update(stockStepLength=16,stockStart=4,stockEnd=7,stockPlayOrder="reverse",stockSyncRate=0)
            pattern["tracks"][1].update(stockStepLength=16,stockStart=8,stockEnd=9,stockSyncRate=1)
            pattern["steps"]=[{"on":False,"velocity":96,"repeats":1} for _ in range(512)]
            for col in (4,5,7,72,73,128):
                pattern["steps"][col]={"on":True,"velocity":96,"repeats":1}
            pattern["tracks"][0]["stockDelaySend"]=20
            pattern["tracks"][1]["stockReverbSend"]=12
            pattern["steps"][4]["stockMixerAutomation"]={"delay":36}
            pattern["steps"][5]["stockMixerAutomation"]={"delay":80}
            pattern["steps"][6]["stockMixerAutomation"]={"reverb":30}
            call(url,{"revision":original["revision"],"pattern":pattern})
            initial=call(url)["pattern"]
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page()
                errors=[]
                page.on("pageerror",lambda error: errors.append(str(error)))
                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                        const points=[],mix=rig.scheduleRhythmMix.bind(rig);
                        rig.scheduleRhythmMix=(lane,values,at,options)=>{
                          points.push({lane,values,at,replace:!!options?.replace});mix(lane,values,at,options);
                        };
                        window.liveSendProbe={points,
                          column:lane=>rig.ctx?drumPadStepClock.columnAt(lane,rig.ctx.currentTime):null,
                          snapshot:()=>structuredClone({tracks,steps,laneMix})};
                    """)
                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                page.locator("#fxView").click()
                mixer=page.get_by_role("group",name="Rhythm Track FX pads")
                expect(mixer).to_be_visible()
                record=page.locator("#recordOrgan")
                play=page.locator("#play")
                expect(record).to_have_accessible_name("Arm FX sends automation")
                original_state=page.evaluate("liveSendProbe.snapshot()")
                level=page.get_by_label("Track 1 delay send",exact=True)
                record.click()
                expect(level).to_be_disabled()
                play.click()
                expect(level).to_be_enabled()
                page.wait_for_function("liveSendProbe.column(0)===7",timeout=10000)
                level.fill("40")
                expect(level.locator("..")).to_have_attribute("data-stock-mixer-record","recorded")
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("Disarm FX sends automation")
                self.assertEqual(call(url)["pattern"],initial)
                page.wait_for_function("liveSendProbe.column(0)===6")
                page.get_by_role("button",name="Pad 18 · Small Room Reverb").click()
                pan=page.get_by_label("Track 2 reverb send",exact=True)
                pan.fill("100")
                expect(pan.locator("..")).to_have_attribute("data-stock-mixer-record","recorded")
                page.wait_for_function("liveSendProbe.column(0)===5&&liveSendProbe.snapshot().steps[5].stockMixerAutomation.delay===40")
                record.click()
                page.wait_for_function("liveSendProbe.column(0)===4")
                play.click()
                result=page.evaluate("liveSendProbe.snapshot()")
                self.assertEqual(result["tracks"],original_state["tracks"])
                self.assertEqual(result["laneMix"],original_state["laneMix"])
                for col in (5,6,7):
                    self.assertEqual(result["steps"][col]["stockMixerAutomation"]["delay"],40)
                self.assertEqual(result["steps"][6]["stockMixerAutomation"]["reverb"],30)
                self.assertEqual(result["steps"][4],original_state["steps"][4])
                self.assertEqual(result["steps"][128],original_state["steps"][128])
                second=[result["steps"][col].get("stockMixerAutomation") for col in (72,73)]
                self.assertIn({"reverb":100},second)
                self.assertTrue(all(p in (None,{"reverb":100}) for p in second))
                played=page.evaluate("liveSendProbe.points")
                self.assertTrue(any(p["lane"]==0 and p["replace"] and p["values"]=={"delay":40} for p in played))
                self.assertTrue(any(p["lane"]==1 and p["replace"] and p["values"]=={"reverb":100} for p in played))
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 3")
                self.assertEqual(call(url)["pattern"]["steps"],result["steps"])
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 3")
                play.click()
                page.wait_for_function("liveSendProbe.points.some(p=>p.lane===0&&p.values.delay===40)&&liveSendProbe.points.some(p=>p.lane===1&&p.values.reverb===100)")
                play.click()
                self.assertEqual(page.evaluate("liveSendProbe.snapshot()"),result)
                # Leaving Track FX seals the live capture, and no further lane
                # visit can write the held value into the remainder of the loop.
                page.locator("#fxView").click()
                record.click()
                play.click()
                page.wait_for_function("liveSendProbe.column(0)===7")
                page.get_by_label("Track 1 delay send",exact=True).fill("66")
                page.locator("#mixerKey").click()
                expect(page.locator("#panelMixer")).to_be_visible()
                expect(record).to_have_accessible_name("Arm Mixer automation")
                sealed=page.evaluate("liveSendProbe.snapshot()")
                page.wait_for_function("liveSendProbe.column(0)===4")
                self.assertEqual(page.evaluate("liveSendProbe.snapshot()"),sealed)
                self.assertEqual(sealed["steps"][7]["stockMixerAutomation"]["delay"],66)
                play.click()
                self.assertEqual(call(url)["pattern"]["steps"],result["steps"])
                self.assertEqual(errors,[])
