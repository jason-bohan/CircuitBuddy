"""Stock Duplicate copies an entire step snapshot including separate FX locks."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm")
class DuplicateCompleteStep(unittest.TestCase):
    def test_copy_same_notes_replaces_fx_locks_and_automation_only_rests(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            before=call(url)
            pattern=before["pattern"]
            pattern["bpm"]=120
            pattern["steps"]=[{"on":False,"velocity":96,"repeats":1} for _ in range(512)]
            note={"on":True,"velocity":80,"repeats":1,"stockMacroAutomation":{"1":0}}
            pattern["steps"][0]=dict(note)
            pattern["steps"][1]=dict(note)
            pattern["steps"][2].update(stockMacroAutomation={"0":98},stockMixerAutomation={"pan":-20,"delay":40})
            pattern["steps"][3]={"on":True,"velocity":55,"repeats":1}
            pattern["steps"][64]={"on":True,"velocity":66,"repeats":1}
            pattern["fxRack"]={"effect":"tape","bypass":False,"mix":100,"activeControl":"drive",
                               "chorus":{"mode":0,"tone":70},"tape":{"drive":34,"wow":29,"flutter":15}}
            pattern["fxLocks"]=[
                {"track":0,"step":0,"effect":"tape","params":{"drive":77}},
                {"track":0,"step":1,"effect":"tape","params":{"wow":63}},
                {"track":0,"step":3,"effect":"tape","params":{"drive":9}},
                {"track":0,"step":6,"effect":"chorus","params":{"tone":44}},
                {"track":1,"step":0,"effect":"tape","params":{"drive":13}},
            ]
            call(url,{"revision":before["revision"],"pattern":pattern})
            old=call(url)["pattern"]
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,args=["--mute-audio"]) as browser:
                page=browser.new_page()

                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                      const lockedPlayback=[],resolve=FxLockStore.prototype.resolveStepSettings;
                      FxLockStore.prototype.resolveStepSettings=function(rack,track,step){
                        const value=resolve.call(this,rack,track,step);
                        lockedPlayback.push({track,step,drive:value.tape.drive});return value;
                      };
                      window.copyProbe={snapshot:()=>structuredClone({steps,locks:fxLocks.snapshot(),tracks}),played:lockedPlayback};
                    """)

                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                pads=page.locator("#grid .pad")
                shortcut=page.get_by_role("button",name="Duplicate steps",exact=True)
                shortcut.click()
                pads.nth(0).click()
                pads.nth(1).click()
                pads.nth(5).click()
                page.keyboard.press("Escape")
                changed=page.evaluate("copyProbe.snapshot()")
                self.assertEqual(changed["steps"][1],note)
                self.assertEqual(changed["steps"][5],note)
                new_locks=[{"track":0,"step":1,"effect":"tape","params":{"drive":77}},
                           {"track":0,"step":5,"effect":"tape","params":{"drive":77}}]
                for lock in new_locks:
                    self.assertIn(lock,changed["locks"])
                self.assertNotIn(old["fxLocks"][1],changed["locks"])
                shortcut.click()
                pads.nth(2).click()
                pads.nth(3).click()
                page.keyboard.press("Escape")
                shortcut.click()
                pads.nth(6).click()
                pads.nth(7).click()
                page.keyboard.press("Escape")
                final=page.evaluate("copyProbe.snapshot()")
                self.assertEqual(final["steps"][3],old["steps"][2])
                self.assertNotIn(old["fxLocks"][2],final["locks"])
                self.assertIn({"track":0,"step":7,"effect":"chorus","params":{"tone":44}},final["locks"])
                self.assertIn(old["fxLocks"][4],final["locks"])
                self.assertIn(old["fxLocks"][0],final["locks"])
                self.assertEqual(final["steps"][64],old["steps"][64])
                self.assertEqual(final["tracks"],old["tracks"])
                self.assertEqual(call(url)["pattern"],old)
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 3")
                self.assertEqual(call(url)["pattern"]["fxLocks"],final["locks"])
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 3")
                page.locator("#play").click()
                page.wait_for_function("copyProbe.played.some(p=>p.track===0&&p.step===5)")
                page.locator("#play").click()
                played=page.evaluate("copyProbe.played")
                self.assertIn({"track":0,"step":1,"drive":.77},played)
                self.assertIn({"track":0,"step":5,"drive":.77},played)
