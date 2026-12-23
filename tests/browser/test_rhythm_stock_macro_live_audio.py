"""Live stock automation follows the audible lane clock, not the global step."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class StockMacroLive(unittest.TestCase):
    def test_reverse_lane_records_rest_and_hit_then_stops_without_touching_neighbor(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            original=call(url)
            pattern=original["pattern"]
            pattern["bpm"]=40
            pattern["tracks"][0].update(stockStepLength=16,stockStart=4,stockEnd=7,stockPlayOrder="reverse",
                                         macro=[64,0,127,64,0,0,127,0])
            pattern["steps"]=[{"on":False,"velocity":96,"repeats":1} for _ in range(512)]
            for column in (4,5,7):
                pattern["steps"][column]={"on":True,"velocity":70+column,"repeats":1}
            pattern["steps"][4]["stockMacroAutomation"]={"0":95}
            pattern["steps"][5]["stockMacroAutomation"]={"0":80,"1":23}
            pattern["steps"][64]={"on":True,"velocity":91,"repeats":1,"stockMacroAutomation":{"0":70}}
            call(url,dict(revision=original["revision"],pattern=pattern))
            saved=call(url)["pattern"]
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page()
                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                        const heardRates=[],drum=rig.drum.bind(rig);
                        rig.drum=(...args)=>{const source=drum(...args);heardRates.push([args[4],args[1],source.playbackRate.value]);return source;};
                        window.liveProbe={column:()=>rig.ctx?drumPadStepClock.columnAt(0,rig.ctx.currentTime):null,
                          snapshot:()=>structuredClone({tracks,steps}),rates:heardRates};
                    """)
                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                before=page.evaluate("liveProbe.snapshot()")
                page.locator("#velocityKey").click()
                page.get_by_role("button",name="Arm Macro automation",exact=True).click()
                tune=page.get_by_label("Automate Tune",exact=True)
                expect(tune).to_be_disabled()
                play=page.locator("#play")
                play.click()
                expect(tune).to_be_enabled()
                page.wait_for_function("liveProbe.column()===7")
                tune.fill("60")
                expect(tune.locator("..")).to_have_attribute("data-stock-macro-record","recorded")
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("Disarm Macro automation")
                self.assertEqual(call(url)["pattern"],saved)
                page.wait_for_function("liveProbe.column()===5&&liveProbe.snapshot().steps[5].stockMacroAutomation['0']===127")
                page.get_by_role("button",name="Disarm Macro automation",exact=True).click()
                page.wait_for_function("liveProbe.column()===4")
                play.click()
                result=page.evaluate("liveProbe.snapshot()")
                self.assertEqual(result["tracks"],before["tracks"])
                self.assertEqual(result["steps"][7]["stockMacroAutomation"],{"0":127})
                self.assertEqual(result["steps"][6]["stockMacroAutomation"],{"0":127})
                self.assertFalse(result["steps"][6]["on"])
                self.assertEqual(result["steps"][5]["stockMacroAutomation"],{"0":127,"1":23})
                self.assertEqual(result["steps"][4],before["steps"][4])
                self.assertEqual(result["steps"][64],before["steps"][64])
                for index in (0,1,2,3,8,9,65):
                    self.assertEqual(result["steps"][index],before["steps"][index])
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 3")
                self.assertEqual(call(url)["pattern"]["steps"],result["steps"])
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 3")
                play.click()
                page.wait_for_function("liveProbe.rates.some(x=>x[0]===0&&x[1]===74)")
                play.click()
                hits=page.evaluate("liveProbe.rates")
                rates={velocity:rate for lane,velocity,rate in hits if lane==0}
                self.assertAlmostEqual(rates[77],2)
                self.assertAlmostEqual(rates[75],2)
                self.assertAlmostEqual(rates[74],2**(30/60),delta=1e-6)
                self.assertAlmostEqual(next(rate for lane,_,rate in hits if lane==1),2**(6/60),delta=1e-6)
                # A new take is pinned to the track where the knob moved.
                # Selecting a neighbor seals it; subsequent visits cannot erase either lane.
                page.locator("#velocityKey").click()
                page.get_by_role("button",name="Arm Macro automation",exact=True).click()
                play.click()
                page.wait_for_function("liveProbe.column()===7")
                page.get_by_label("Automate Start",exact=True).fill("29")
                page.get_by_role("button",name="Track 2",exact=True).click()
                sealed=page.evaluate("liveProbe.snapshot()")
                page.wait_for_function("liveProbe.column()===4")
                self.assertEqual(page.evaluate("liveProbe.snapshot()"),sealed)
                self.assertEqual(sealed["steps"][7]["stockMacroAutomation"]["1"],29)
                self.assertEqual(sealed["steps"][64],result["steps"][64])
                play.click()
