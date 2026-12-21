"""Exercise the stock six-slot Micro Step editor and Chromium audio schedule."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmMicroStep(unittest.TestCase):
    def test_multiple_slots_preserve_probability_and_neighbor_timing(self):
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
                            steps[0]={on:true,velocity:43,repeats:3,probability:2};
                            steps[1]={on:true,velocity:51,repeats:1};
                            steps[stride]={on:true,velocity:62,repeats:1};
                            patternLength=8;$("tempo").value=240;render();
                            const hits=[],rolls=[];
                            const drum=rig.drum.bind(rig);
                            rig.drum=(sound,velocity,at,macro,lane)=>{
                                hits.push({velocity,at,lane});
                                return drum(sound,velocity,at,macro,lane);
                            };
                            window.microProbe={
                                hits,rolls,snapshot:()=>[steps[0],steps[1],steps[2],steps[stride]],
                                async startRandom(){
                                    await enable();
                                    const scripted=[.20,.80,.10];
                                    Math.random=()=>{
                                        const value=scripted[rolls.length]??.99;
                                        rolls.push(value);
                                        return value;
                                    };
                                }
                            };
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.keyboard.down("Shift")
                    page.locator("#gateKey").click(timeout=1800)
                    page.keyboard.up("Shift")
                    grid = page.get_by_role("group", name="Micro Step")
                    expect(grid).to_be_visible()
                    expect(grid.locator("[data-micro-lit]")).to_have_count(6)
                    micro = lambda n: grid.get_by_role("button", name=f"Micro step {n}", exact=True)
                    step = lambda n: grid.get_by_role("button", name=f"Step {n}", exact=True)
                    expect(micro(1)).to_have_attribute("aria-pressed", "true")
                    micro(4).click()
                    micro(6).click()
                    micro(1).click()
                    expect(grid.locator("[data-micro-lit=true]")).to_have_count(2)
                    step(3).click()
                    expect(grid.locator("[data-micro-lit=true]")).to_have_count(0)
                    micro(2).click()
                    self.assertTrue(page.evaluate("microProbe.snapshot()[2].on"))
                    micro(2).click()
                    self.assertFalse(page.evaluate("microProbe.snapshot()[2].on"))
                    step(1).click()
                    before = page.evaluate("microProbe.snapshot()")
                    self.assertEqual(before[0], {"on": True, "velocity": 43, "repeats": 3,
                                                 "probability": 2, "microSteps": 40})
                    self.assertNotIn("microSteps", before[1])
                    self.assertNotIn("microSteps", before[3])

                    page.locator("#save").click()
                    expect(page.locator("#status")).to_have_text("Saved in this browser")
                    micro(1).click()
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    self.assertEqual(page.evaluate("microProbe.snapshot()"), before)
                    page.evaluate("""() => {
                        const key="circuitbuddy.pattern.v3",data=JSON.parse(localStorage.getItem(key));
                        data.steps[0].microSteps=64;
                        localStorage.setItem(key,JSON.stringify(data));
                    }""")
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Could not read saved pattern")
                    self.assertEqual(page.evaluate("microProbe.snapshot()"), before)
                    page.evaluate("microProbe.startRandom()")
                    play = page.locator("#play")
                    play.click()
                    page.wait_for_function("microProbe.rolls.length>=3")
                    hits = page.evaluate("microProbe.hits")
                    play.click()
                    self.assertEqual(page.evaluate("microProbe.rolls.slice(0,3)"), [.20, .80, .10])
                    on_beat = [h["at"] for h in hits if h["velocity"] == 62]
                    shifted = [h["at"] for h in hits if h["velocity"] == 43]
                    next_step = [h["at"] for h in hits if h["velocity"] == 51]
                    self.assertGreaterEqual(len(on_beat), 3)
                    self.assertEqual(len(shifted), 4)
                    step_time = 15 / 240
                    for start, index in [(0, 0), (2, 2)]:
                        self.assertAlmostEqual(shifted[start] - on_beat[index], step_time / 2)
                        self.assertAlmostEqual(shifted[start + 1] - on_beat[index], step_time * 5 / 6)
                    self.assertAlmostEqual(next_step[0] - on_beat[0], step_time)
                    self.assertAlmostEqual(next_step[1] - on_beat[1], step_time)

                    page.locator("#seqView").click()
                    pads = page.get_by_role("group", name="Stock Note keyboard").locator("[data-note-step]")
                    duplicate = page.get_by_role("button", name="Duplicate steps", exact=True)
                    duplicate.click()
                    pads.nth(0).click()
                    pads.nth(1).click()
                    duplicate.click()
                    self.assertEqual(page.evaluate("microProbe.snapshot()[1]"), before[0])
                    page.get_by_role("button", name="Clear next step", exact=True).click()
                    pads.nth(1).click()
                    self.assertEqual(page.evaluate("microProbe.snapshot()[1]"),
                                     {"on": False, "velocity": 96, "repeats": 1})
            finally:
                server.shutdown()
                thread.join(timeout=2)
