"""Grid FX track mixer pages record and clear, effect pages never record a lane."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm")
class GridMixerAutomation(unittest.TestCase):
    def test_grid_mixer_record_and_clear_separate_from_effect_edit(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            before=call(url)
            pattern=before["pattern"]
            pattern["bpm"]=40
            pattern["tracks"][0].update(stockStepLength=32,stockStart=4,stockEnd=7,stockPlayOrder="reverse",stockSyncRate=0,stockMixerLevel=80)
            pattern["steps"]=[{"on":False,"velocity":96,"repeats":1} for _ in range(512)]
            pattern["steps"][7]={"on":True,"velocity":96,"repeats":1}
            pattern["steps"][31]["stockMixerAutomation"]={"volume":30,"reverb":100}
            pattern["steps"][64]["stockMixerAutomation"]={"volume":50}
            call(url,{"revision":before["revision"],"pattern":pattern})
            initial=call(url)["pattern"]
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page()

                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                      const gridMixEvents=[],gridMixSchedule=rig.scheduleRhythmMix.bind(rig);
                      rig.scheduleRhythmMix=(lane,values,at,options)=>{
                        gridMixEvents.push({lane,values,at,replace:!!options?.replace});gridMixSchedule(lane,values,at,options);
                      };
                      window.gridMixProbe={events:gridMixEvents,column:lane=>drumPadStepClock.columnAt(lane,rig.ctx.currentTime),
                        snapshot:()=>structuredClone({tracks,steps,laneMix})};
                    """)

                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                page.get_by_role("button",name="Shift + Mixer · Grid FX",exact=True).click()
                record=page.locator("#recordOrgan")
                play=page.locator("#play")
                expect(record).to_have_accessible_name("Arm Grid FX Mixer automation")
                level=page.get_by_label("Track 1 level",exact=True)
                record.click()
                expect(level).to_be_disabled()
                play.click()
                page.wait_for_function("gridMixProbe.column(0)===7")
                level.fill("40")
                expect(level.locator("..")).to_have_attribute("data-stock-mixer-record","recorded")
                page.locator("#first").click()
                pan=page.get_by_label("Track 1 pan",exact=True)
                pan.fill("-50")
                expect(pan.locator("..")).to_have_attribute("data-stock-mixer-record","recorded")
                page.wait_for_function("gridMixProbe.column(0)===6")
                # Press a real Grid FX pad. It enters an effect parameter page,
                # seals Mixer capture and never writes its rate as a lane point.
                gater=page.locator("#fxpad [data-pad='17']")
                gater.hover()
                page.mouse.down()
                expect(record).to_be_disabled()
                expect(record).to_have_attribute("aria-pressed","false")
                sealed=page.evaluate("gridMixProbe.snapshot()")
                rate=page.get_by_label("Gater Rate",exact=True)
                rate.fill("2")
                page.wait_for_function("gridMixProbe.column(0)===4")
                self.assertEqual(page.evaluate("gridMixProbe.snapshot()"),sealed)
                page.mouse.up()
                expect(record).to_have_accessible_name("Arm Grid FX Mixer automation")
                self.assertEqual(sealed["steps"][7]["stockMixerAutomation"],{"volume":40,"pan":-50})
                self.assertEqual(sealed["steps"][31],initial["steps"][31])
                self.assertEqual(sealed["steps"][64],initial["steps"][64])
                played=page.evaluate("gridMixProbe.events")
                self.assertTrue(any(p["lane"]==0 and p["replace"] and p["values"]=={"volume":40} for p in played))
                self.assertTrue(any(p["lane"]==0 and p["replace"] and p["values"]=={"pan":-.5} for p in played))
                # Release returns to level; Clear erases its lane's complete
                # automation including hidden steps, but leaves Pan and Reverb.
                clear=page.locator("#clearKey")
                clear.hover()
                page.mouse.down()
                level.press("ArrowLeft")
                expect(level).to_have_value("80")
                expect(level.locator("..")).to_have_attribute("data-stock-mixer-clear","automation")
                page.mouse.up()
                erased=page.evaluate("gridMixProbe.snapshot()")
                self.assertEqual(erased["steps"][7]["stockMixerAutomation"],{"pan":-50})
                self.assertEqual(erased["steps"][31]["stockMixerAutomation"],{"reverb":100})
                self.assertEqual(erased["steps"][64],initial["steps"][64])
                play.click()
                self.assertEqual(call(url)["pattern"],initial)
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 3")
                self.assertEqual(call(url)["pattern"]["steps"],erased["steps"])
