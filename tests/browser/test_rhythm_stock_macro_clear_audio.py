"""Clear one stock sample macro's complete pattern lane without touching other points."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class StockMacroClear(unittest.TestCase):
    def test_clear_threshold_covers_hidden_page_and_preserves_base_and_neighbor(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            before=call(url)
            pattern=before["pattern"]
            pattern["patternLength"]=32
            pattern["tracks"][0]["stockStepLength"]=32
            pattern["tracks"][0]["macro"]=[80,12,127,64,0,0,127,0]
            pattern["steps"]=[{"on":False,"velocity":96,"repeats":1} for _ in range(512)]
            for offset,points in ((0,{"0":100,"1":20}),(15,{"0":70}),(31,{"0":125,"1":40}),
                                  (64,{"0":83,"1":11})):
                pattern["steps"][offset]={"on":True,"velocity":61+offset%16,"repeats":1,
                                         "stockMacroAutomation":points}
            call(url,dict(revision=before["revision"],pattern=pattern))
            saved=call(url)["pattern"]
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page(has_touch=True,viewport={"width":1440,"height":1200})
                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                        window.clearProbe=()=>structuredClone({tracks,steps});
                        window.clearTravel=()=>stockMacroClearGestures.get(0)?.travel;
                        const rates=[],drum=rig.drum.bind(rig);
                        rig.drum=(...args)=>{const source=drum(...args);rates.push([args[4],source.playbackRate.value]);return source;};
                        window.clearRates=rates;
                    """)
                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                page.locator("#sampleKey").click()
                expect(page.get_by_role("group",name="Rhythm Sample pads")).to_be_visible()
                clear=page.locator("#clearKey")
                tune=page.get_by_label("Tune",exact=True)
                start=page.get_by_label("Start",exact=True)
                cdp=page.context.new_cdp_session(page)
                def point(locator,ident):
                    b=locator.bounding_box()
                    return {"x":b["x"]+b["width"]/2,"y":b["y"]+b["height"]/2,"id":ident}
                def touch(kind,*points):
                    cdp.send("Input.dispatchTouchEvent",{"type":kind,"touchPoints":list(points)})
                def begin(dial):
                    knob=dial.locator("..").locator("i")
                    knob.scroll_into_view_if_needed()
                    held,turning=point(clear,1),point(knob,2)
                    touch("touchStart",held)
                    expect(clear).to_have_attribute("aria-pressed","true")
                    touch("touchStart",held,turning)
                    return held,turning
                initial=page.evaluate("clearProbe()")
                held,turning=begin(tune)
                touch("touchMove",held,{**turning,"y":turning["y"]+20})
                page.wait_for_function("clearTravel() === 20")
                self.assertEqual(page.evaluate("clearProbe()"),initial)
                touch("touchMove",held,{**turning,"y":turning["y"]+28})
                expect(tune.locator("..")).to_have_attribute("data-stock-macro-clear","automation")
                after=page.evaluate("clearProbe()")
                self.assertEqual(after["tracks"],initial["tracks"])
                self.assertEqual(after["steps"][0]["stockMacroAutomation"],{"1":20})
                self.assertNotIn("stockMacroAutomation",after["steps"][15])
                self.assertEqual(after["steps"][31]["stockMacroAutomation"],{"1":40})
                self.assertEqual(after["steps"][64],initial["steps"][64])
                touch("touchMove",held,{**turning,"y":turning["y"]-15})
                self.assertEqual(page.evaluate("clearProbe()"),after)
                touch("touchCancel")
                expect(clear).to_have_attribute("aria-pressed","false")
                # No operation was saved by the Clear chord.
                self.assertEqual(call(url)["pattern"],saved)
                held,turning=begin(start)
                touch("touchMove",held,{**turning,"y":turning["y"]-8})
                expect(start.locator("..")).to_have_attribute("data-stock-macro-clear","default")
                touch("touchCancel")
                expect(start).to_have_value("0")
                defaulted=page.evaluate("clearProbe()")
                self.assertEqual(defaulted["tracks"][0]["macro"],[80,0,127,64,0,0,127,0])
                self.assertEqual(defaulted["steps"],after["steps"])
                # Keyboard Home performs a full counterclockwise turn at a hard stop.
                clear.hover()
                page.mouse.down()
                start.press("Home")
                page.mouse.up()
                cleared=page.evaluate("clearProbe()")
                self.assertEqual(cleared["tracks"],defaulted["tracks"])
                for offset in (0,15,31):
                    self.assertNotIn("stockMacroAutomation",cleared["steps"][offset])
                    self.assertTrue(cleared["steps"][offset]["on"])
                self.assertEqual(cleared["steps"][64],initial["steps"][64])
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 3")
                committed=call(url)["pattern"]
                self.assertEqual(committed["steps"],cleared["steps"])
                self.assertEqual(committed["tracks"][0]["macro"],[80,0,127,64,0,0,127,0])
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 3")
                self.assertEqual(page.evaluate("clearProbe().steps"),cleared["steps"])
                page.locator("#play").click()
                page.wait_for_function("clearRates.some(x=>x[0]===0)&&clearRates.some(x=>x[0]===1)")
                page.locator("#play").click()
                rates=page.evaluate("Object.fromEntries(clearRates.slice(0,2))")
                self.assertAlmostEqual(rates["0"],2**(15/60))
                self.assertAlmostEqual(rates["1"],2**(18/60))
