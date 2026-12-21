"""Drive the stock Probability pads and inspect the real sample scheduler."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmProbability(unittest.TestCase):
    def test_step_probability_persists_and_gates_the_whole_repeat_group(self):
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
                            steps[0]={on:true,velocity:43,repeats:3};
                            steps[1]={on:true,velocity:51,repeats:1};
                            steps[stride]={on:true,velocity:62,repeats:1};
                            patternLength=8;$("tempo").value=240;render();
                            const hits=[],rolls=[];
                            const drum=rig.drum.bind(rig);
                            rig.drum=(sound,velocity,at,macro,lane)=>{
                                hits.push({velocity,at,lane});
                                drum(sound,velocity,at,macro,lane);
                            };
                            window.probabilityProbe={
                                hits,rolls,
                                snapshot:()=>[steps[0],steps[1],steps[stride]],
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
                    toggle = page.locator("#patternSettingsKey")
                    grid = page.get_by_role("group", name="Step Probability")
                    page.keyboard.down("Shift")
                    toggle.click(timeout=1800)
                    page.keyboard.up("Shift")
                    expect(grid).to_be_visible()
                    step1 = grid.get_by_role("button", name="Step 1", exact=True)
                    step2 = grid.get_by_role("button", name="Step 2", exact=True)
                    step1.click()
                    expect(grid.locator("button[data-probability-lit=true]")).to_have_count(8)
                    grid.get_by_role("button", name="25%", exact=True).click()
                    expect(grid.locator("button[data-probability-lit=true]")).to_have_count(2)
                    step2.click()
                    expect(grid.locator("button[data-probability-lit=true]")).to_have_count(8)
                    saved = page.evaluate("probabilityProbe.snapshot()")
                    self.assertEqual(saved[0], {"on": True, "velocity": 43, "repeats": 3, "probability": 2})
                    self.assertNotIn("probability", saved[1])
                    self.assertNotIn("probability", saved[2])

                    page.locator("#save").click()
                    expect(page.locator("#status")).to_have_text("Saved in this browser")
                    step1.click()
                    grid.get_by_role("button", name="50%", exact=True).click()
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    self.assertEqual(page.evaluate("probabilityProbe.snapshot()"), saved)

                    page.evaluate("probabilityProbe.startRandom()")
                    play = page.locator("#play")
                    play.click()
                    page.wait_for_function("probabilityProbe.rolls.length>=3")
                    # While playing, tapping a meter pad without a held step must not edit.
                    step1.click()
                    grid.get_by_role("button", name="75%", exact=True).click()
                    self.assertEqual(page.evaluate("probabilityProbe.snapshot()"), saved)
                    hits = page.evaluate("probabilityProbe.hits")
                    self.assertEqual(page.evaluate("probabilityProbe.rolls.slice(0,3)"), [.20, .80, .10])
                    neighbors = [h["at"] for h in hits if h["velocity"] == 62]
                    roll_hit_times = [h["at"] for h in hits if h["velocity"] == 43]
                    self.assertGreaterEqual(len(neighbors), 3)
                    self.assertEqual(len(roll_hit_times), 6)
                    for batch, index in [(roll_hit_times[:3], 0), (roll_hit_times[3:], 2)]:
                        self.assertAlmostEqual(batch[0], neighbors[index])
                        self.assertAlmostEqual(batch[2] - batch[0], 2 * (15 / 240) / 3)
                    self.assertGreaterEqual(len([h for h in hits if h["velocity"] == 51]), 2)

                    # The held step is the edit target during transport.
                    step1.focus()
                    page.keyboard.down("Space")
                    grid.get_by_role("button", name="75%", exact=True).click()
                    page.keyboard.up("Space")
                    expect(grid.locator("button[data-probability-lit=true]")).to_have_count(6)
                    self.assertEqual(page.evaluate("probabilityProbe.snapshot()[0].probability"), 6)
                    play.click()
                    expect(play).to_have_attribute("aria-label", "Play")

                    page.locator("#seqView").click()
                    pads = page.get_by_role("group", name="Stock Note keyboard").locator("[data-note-step]")
                    duplicate = page.get_by_role("button", name="Duplicate steps", exact=True)
                    duplicate.click()
                    pads.nth(0).click()
                    pads.nth(1).click()
                    duplicate.click()
                    self.assertEqual(page.evaluate("probabilityProbe.snapshot()[1].probability"), 6)
                    page.get_by_role("button", name="Clear next step", exact=True).click()
                    pads.nth(1).click()
                    cleared = page.evaluate("probabilityProbe.snapshot()[1]")
                    self.assertEqual(cleared, {"on": False, "velocity": 96, "repeats": 1})
            finally:
                server.shutdown()
                thread.join(timeout=2)
