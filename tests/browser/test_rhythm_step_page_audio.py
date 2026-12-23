"""Stock Step Page changes a single lane without restarting the clock."""
import os
import tempfile
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError

from test_rhythm_mixer_mute_audio import QuietServer
from test_song_simulator import backbeat, call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmStepPage(unittest.TestCase):
    def test_mixed_lengths_and_nondestructive_clear(self):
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
                            steps=steps.map(()=>({on:false,velocity:96,repeats:1}));
                            steps[0].on=true;steps[stride].on=true;steps[stride].velocity=48;
                            patternLength=16;$("tempo").value=240;render();
                            const hits=[],drum=rig.drum.bind(rig);
                            rig.drum=(...args)=>{
                              if(clock!==null)hits.push([nextTick,args[4],args[1],args[2]]);
                              return drum(...args);
                            };
                            window.pageProbe={hits,secondPage:()=>steps[stride+16]};
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    key=page.locator("#pageSelect")
                    play=page.locator("#play")
                    page.get_by_role("button",name="Track 2",exact=True).click()
                    expect(key).to_have_attribute("data-step-page","short")
                    key.click()
                    expect(key).to_have_attribute("data-step-page","two")
                    expect(page.locator("#viewInfo")).to_contain_text("Steps 17–32")
                    page.get_by_role("group",name="Rhythm Sample pads").locator('[data-sample-step="17"]').click()
                    self.assertTrue(page.evaluate("pageProbe.secondPage().on"))
                    page.locator("#gateKey").click()
                    step17=page.get_by_role("button",name="Step 17",exact=True)
                    expect(step17).to_be_visible()
                    step17.click()
                    page.get_by_role("button",name="Gate 4 steps",exact=True).click()
                    self.assertEqual(page.evaluate("pageProbe.secondPage().gate"),4)

                    def heard(first,last):
                        return page.evaluate(
                            "([a,b])=>pageProbe.hits.filter(([step])=>step>=a&&step<=b)",
                            [first,last],
                        )

                    play.click()
                    page.wait_for_function("pageProbe.hits.some(([step])=>step===16)")
                    key.click()
                    expect(key).to_have_attribute("data-step-page","one")
                    expect(play).to_have_attribute("aria-label","Stop")
                    expect(step17).to_have_count(0)
                    page.wait_for_function("pageProbe.hits.some(([step])=>step===32)")
                    hits=heard(0,32)
                    self.assertEqual([(step,lane) for step,lane,_,_ in hits],
                                     [(0,0),(0,1),(16,0),(16,1),(32,0),(32,1)])
                    self.assertAlmostEqual(hits[4][3]-hits[0][3],2,delta=.060)
                    self.assertEqual([h[2] for h in hits if h[1]==1],[48,96,48])
                    play.click()

                    clear=page.locator("#clearKey")
                    clear.hover()
                    page.mouse.down()
                    key.press("Enter")
                    page.mouse.up()
                    expect(key).to_have_attribute("data-step-page","short")
                    self.assertEqual(page.evaluate("pageProbe.secondPage().gate"),4)
                    page.evaluate("pageProbe.hits.length=0")
                    play.click()
                    page.wait_for_function("pageProbe.hits.some(([step])=>step===16)")
                    self.assertEqual([(s,l) for s,l,*_ in heard(0,16)],[(0,0),(0,1),(16,0),(16,1)])
                    # After shortening, Track 2 uses step 1 at step 16, not its Gate-4 hit.
                    self.assertEqual([h[2] for h in heard(0,16) if h[1]==1],[48,48])
                    self.assertEqual(page.evaluate("pageProbe.secondPage().gate"),4)
                    play.click()
                    key.click()
                    expect(step17).to_be_visible()
                    page.locator("#save").click()
                    saved=page.evaluate("JSON.parse(localStorage.getItem('circuitbuddy.pattern.v3'))")
                    self.assertEqual(saved["tracks"][1]["stockStepLength"],32)
                    self.assertNotIn("stockStepLength",saved["tracks"][0])
                    page.reload()
                    page.locator("#load").click()
                    page.get_by_role("button",name="Track 2",exact=True).click()
                    expect(key).to_have_attribute("data-step-page","one")
                    key.click()
                    expect(key).to_have_attribute("data-step-page","two")
                    self.assertEqual(page.evaluate("pageProbe.secondPage().gate"),4)
            finally:
                server.shutdown()
                thread.join(timeout=2)


class StepPageSnapshot(unittest.TestCase):
    def test_card_round_trip_rejects_unsupported_track_lengths(self):
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            pattern = backbeat()
            pattern["tracks"][1]["stockStepLength"] = 32
            pattern["steps"][64 + 16]["on"] = True
            call(url, pattern)
            self.assertEqual(call(url)["pattern"], pattern)
            pattern["tracks"][1]["stockStepLength"] = 24
            with self.assertRaises(HTTPError) as invalid:
                call(url, pattern)
            self.assertEqual(invalid.exception.code, 400)
            self.assertEqual(call(url)["pattern"]["tracks"][1]["stockStepLength"], 32)
