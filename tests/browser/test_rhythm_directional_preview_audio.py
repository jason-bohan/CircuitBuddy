"""Manual macro preview follows the selected bounded pattern direction."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm")
class DirectionalPreview(unittest.TestCase):
    def test_reverse_forward_and_random_step_audition(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            initial=call(url)
            pattern=initial["pattern"]
            pattern["tracks"][0].update(stockStepLength=16,stockStart=2,stockEnd=5,stockPlayOrder="reverse",mute=True)
            pattern["tracks"][0]["macro"]=[64,0,127,64,0,0,127,0]
            pattern["steps"]=[{"on":False,"velocity":96,"repeats":1} for _ in range(512)]
            pattern["steps"][2]["stockMacroAutomation"]={"0":0}
            pattern["steps"][5]["stockMacroAutomation"]={"0":127}
            pattern["steps"][3]={"on":True,"velocity":96,"repeats":1,"stockMacroAutomation":{"1":0}}
            pattern["steps"][7]={"on":True,"velocity":96,"repeats":1}
            call(url,{"revision":initial["revision"],"pattern":pattern})
            saved=call(url)["pattern"]
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,args=["--mute-audio"]) as browser:
                page=browser.new_page()

                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                      const heard=[],previewDrum=rig.drum.bind(rig);
                      rig.drum=(...args)=>{const source=previewDrum(...args);
                        heard.push({macro:args[3],lane:args[4],rate:source.playbackRate.value});return source;};
                      window.directionProbe={heard,snapshot:()=>structuredClone({tracks,steps})};
                    """)

                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                page.locator("#gateKey").click()
                gate=page.get_by_role("group",name="Step Gate",exact=True)
                gate.get_by_role("button",name="Step 4",exact=True).click()
                page.wait_for_function("directionProbe.heard.length===1")
                result=page.evaluate("directionProbe.heard.at(-1)")
                self.assertEqual(result["macro"][0],127)
                self.assertEqual(result["lane"],0)
                self.assertAlmostEqual(result["rate"],2)
                gate.get_by_role("button",name="Step 8",exact=True).click()
                page.wait_for_function("directionProbe.heard.length===2")
                self.assertAlmostEqual(page.evaluate("directionProbe.heard.at(-1).rate"),1)
                for count,(order,rate) in enumerate((("Forward",.5),("Ping-pong",.5),("Random",1)),3):
                    page.locator("#patternSettingsKey").click()
                    page.get_by_role("button",name=order,exact=True).click()
                    page.locator("#gateKey").click()
                    gate.get_by_role("button",name="Step 4",exact=True).click()
                    page.wait_for_function("n=>directionProbe.heard.length===n",arg=count)
                    self.assertAlmostEqual(page.evaluate("directionProbe.heard.at(-1).rate"),rate)
                snapshot=page.evaluate("directionProbe.snapshot()")
                self.assertEqual(snapshot["steps"],saved["steps"])
                self.assertEqual(snapshot["tracks"][0]["macro"],saved["tracks"][0]["macro"])
                self.assertEqual(call(url)["pattern"],saved)
                expect(page.locator("#play")).to_have_accessible_name("Play")
