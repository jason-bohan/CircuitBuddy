"""A stock page copy replaces destination hits and locks, including rests."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmDuplicatePage(unittest.TestCase):
    def test_copy_selected_page_and_reload(self):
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
                            const rest={on:false,velocity:96,repeats:1};
                            steps=steps.map(()=>({...rest}));
                            const hit=(velocity)=>({on:true,velocity,repeats:1});
                            steps[0]={...hit(61),gate:4,microSteps:5};
                            steps[16]=hit(103);steps[17]=hit(109);
                            steps[32]=hit(110);steps[stride+17]=hit(88);
                            tracks[1].stockStepLength=32;
                            fxLocks.setLock(0,0,"tape","drive",77);
                            fxLocks.setLock(0,16,"chorus","tone",85);
                            fxLocks.setLock(0,17,"tape","wow",54);
                            fxLocks.setLock(1,17,"tape","wow",23);
                            patternLength=16;$("tempo").value=240;render();
                            const hits=[],drum=rig.drum.bind(rig);
                            rig.drum=(...args)=>{
                              if(clock!==null)hits.push([nextTick,args[4],args[1],args[2]]);
                              return drum(...args);
                            };
                            window.dupProbe={hits, steps:()=>steps.slice(0,64),
                              locks:()=>fxLocks.snapshot(), lengths:()=>tracks.map(t=>t.stockStepLength)};
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    key = page.locator("#pageSelect")
                    dup = page.locator("#duplicateKey")
                    original = page.evaluate("dupProbe.steps()")
                    locks = page.evaluate("dupProbe.locks()")

                    def press_with_duplicate(*, shift=False, cancel=False):
                        dup.hover()
                        page.mouse.down()
                        # Shift pressed second cancels a held plain Duplicate; it is not Mutate.
                        if shift:
                            page.keyboard.down("Shift")
                        if cancel:
                            page.keyboard.press("Escape")
                        key.press("Enter")
                        page.mouse.up()
                        if shift:
                            page.keyboard.up("Shift")

                    for abusive in ({"shift": True}, {"cancel": True}):
                        press_with_duplicate(**abusive)
                        self.assertEqual(page.evaluate("dupProbe.steps()"), original)
                        self.assertEqual(page.evaluate("dupProbe.locks()"), locks)
                    dup.click()
                    key.click()
                    self.assertEqual(page.evaluate("dupProbe.steps()"), original)
                    self.assertEqual(page.evaluate("dupProbe.locks()"), locks)
                    # Return to a short pattern before proving that copy extends it.
                    page.locator("#clearKey").hover()
                    page.mouse.down()
                    key.press("Enter")
                    page.mouse.up()
                    expect(key).to_have_attribute("data-step-page", "short")
                    page.locator("#gateKey").click()
                    press_with_duplicate()
                    expect(key).to_have_attribute("data-step-page", "two")
                    expect(page.get_by_role("button",name="Step 17",exact=True)).to_be_visible()
                    result = page.evaluate("dupProbe.steps()")
                    self.assertEqual(result[:16], original[:16])
                    self.assertEqual(result[16:32], original[:16])
                    self.assertEqual(result[32:], original[32:])
                    self.assertEqual(page.evaluate("dupProbe.lengths().slice(0,2)"), [32,32])
                    copied_locks = [
                        {"track":0,"step":0,"effect":"tape","params":{"drive":77}},
                        {"track":0,"step":16,"effect":"tape","params":{"drive":77}},
                        {"track":1,"step":17,"effect":"tape","params":{"wow":23}},
                    ]
                    self.assertEqual(page.evaluate("dupProbe.locks()"), copied_locks)
                    page.locator("#save").click()
                    page.reload()
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    self.assertEqual(page.evaluate("dupProbe.steps()"), result)
                    self.assertEqual(page.evaluate("dupProbe.locks()"), copied_locks)
                    play=page.locator("#play")
                    play.click()
                    page.wait_for_function("dupProbe.hits.some(([s,l])=>s===17&&l===1)")
                    hits=page.evaluate("dupProbe.hits")
                    self.assertEqual([(s,l,v) for s,l,v,_ in hits],[
                        (0,0,61),(0,0,61),(16,0,61),(16,0,61),(17,1,88),
                    ])
                    self.assertAlmostEqual(hits[3][3]-hits[2][3], 2*(15/240)/6, delta=.001)
                    play.click()
            finally:
                server.shutdown()
                thread.join(timeout=2)
