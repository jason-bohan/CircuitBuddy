"""Exercise held and latched stock repeat pads using the Web Audio schedule."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from itertools import pairwise
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmNoteRepeat(unittest.TestCase):
    def test_held_and_latched_rates_stop_without_writing_the_song(self):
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
                            const hits=[];
                            const drum=rig.drum.bind(rig);
                            rig.drum=(sound,velocity,at,macro,lane)=>{
                                hits.push({at,lane,velocity});
                                return drum(sound,velocity,at,macro,lane);
                            };
                            window.repeatProbe={hits,
                                setup:async()=>{
                                    $("tempo").value=120;
                                    await enable();
                                },
                                snapshot:()=>JSON.stringify(steps)
                            };
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.keyboard.down("Shift")
                    page.locator("#sampleRecKey").click()
                    page.locator("#velocityKey").click()
                    page.keyboard.up("Shift")
                    grid = page.get_by_role("group", name="Live Drum Pads")
                    quarter_triplet = grid.get_by_role("button", name="1/4 triplet", exact=True)
                    straight = grid.get_by_role("button", name="1/16", exact=True)
                    latch = grid.get_by_role("button", name="Latch repeat rate", exact=True)
                    kick = grid.get_by_role("button", name="Play Track 1", exact=True)
                    snare = grid.get_by_role("button", name="Play Track 2", exact=True)
                    expect(quarter_triplet).to_be_visible(timeout=1800)
                    expect(grid.get_by_role("button")).to_have_count(17)
                    labels = grid.locator("button").evaluate_all("pads=>pads.map(p=>p.getAttribute('aria-label'))")
                    self.assertEqual(labels[:5], ["1/4 triplet", "1/8 triplet", "1/16 triplet",
                                                  "1/32 triplet", "Latch repeat rate"])
                    self.assertEqual(labels[8:12], ["1/4", "1/8", "1/16", "1/32"])
                    self.assertEqual(labels[20:24], [f"Play Track {n}" for n in range(5, 9)])
                    self.assertEqual(labels[28:32], [f"Play Track {n}" for n in range(1, 5)])
                    snapshot = page.evaluate("repeatProbe.snapshot()")
                    page.evaluate("repeatProbe.setup()")

                    def begin(pad):
                        pad.hover()
                        page.mouse.down()

                    def no_more(lane):
                        count = page.evaluate("lane=>repeatProbe.hits.filter(h=>h.lane===lane).length", lane)
                        page.evaluate("()=>new Promise(resolve=>setTimeout(resolve,420))")
                        self.assertEqual(
                            page.evaluate("lane=>repeatProbe.hits.filter(h=>h.lane===lane).length", lane), count
                        )

                    quarter_triplet.focus()
                    # A window switch can swallow keyup without moving DOM focus.
                    quarter_triplet.dispatch_event("keydown", {"code": "Space"})
                    expect(quarter_triplet).to_have_attribute("aria-pressed", "true")
                    page.evaluate("window.dispatchEvent(new Event('blur'))")
                    expect(quarter_triplet).to_have_attribute("aria-pressed", "false")
                    page.keyboard.down("Space")
                    expect(quarter_triplet).to_have_attribute("aria-pressed", "true", timeout=1000)
                    page.keyboard.press("Enter")
                    expect(quarter_triplet).to_have_attribute("aria-pressed", "true")
                    begin(kick)
                    page.wait_for_function("repeatProbe.hits.filter(h=>h.lane===0).length>=3")
                    page.keyboard.up("Space")
                    expect(quarter_triplet).to_have_attribute("aria-pressed", "false")
                    no_more(0)
                    page.mouse.up()

                    latch.click()
                    expect(latch).to_have_attribute("aria-pressed", "true")
                    straight.click()
                    expect(straight).to_have_attribute("aria-pressed", "true")
                    begin(snare)
                    page.wait_for_function("repeatProbe.hits.filter(h=>h.lane===1).length>=3")
                    page.mouse.up()
                    no_more(1)
                    expect(straight).to_have_attribute("aria-pressed", "true")
                    hits = page.evaluate("repeatProbe.hits")
                    for lane, seconds in [(0, 1 / 3), (1, .125)]:
                        trace = [hit for hit in hits if hit["lane"] == lane]
                        self.assertTrue(all(hit["velocity"] == 96 for hit in trace))
                        for left, right in pairwise(trace):
                            self.assertAlmostEqual(right["at"] - left["at"], seconds, places=4)

                    # Losing the document focus cleans up held notes and the latch.
                    begin(snare)
                    page.wait_for_function("repeatProbe.hits.filter(h=>h.lane===1).length>=5")
                    page.evaluate("window.dispatchEvent(new Event('blur'))")
                    page.mouse.up()
                    expect(latch).to_have_attribute("aria-pressed", "false")
                    no_more(1)
                    # Down changes layout, not the selected lane, rate or fixed velocity.
                    latch.click()
                    straight.click()
                    selected_track = page.locator("#bank button[aria-pressed=true]").get_attribute("aria-label")
                    down = page.locator("#first")
                    up = page.locator("#second")
                    down.click()
                    expect(down).to_have_attribute("aria-label", "Left-handed Drum Pads")
                    expect(down).to_have_attribute("aria-pressed", "true", timeout=1800)
                    self.assertEqual(page.locator("#bank button[aria-pressed=true]").get_attribute("aria-label"),
                                     selected_track)
                    left = grid.locator("button").evaluate_all("pads=>pads.map(p=>p.getAttribute('aria-label'))")
                    self.assertEqual(left[3:8], ["Latch repeat rate", "1/4 triplet", "1/8 triplet",
                                                "1/16 triplet", "1/32 triplet"])
                    self.assertEqual(left[12:16], ["1/4", "1/8", "1/16", "1/32"])
                    self.assertEqual(left[16:20], [f"Play Track {n}" for n in range(5, 9)])
                    self.assertEqual(left[24:28], [f"Play Track {n}" for n in range(1, 5)])
                    expect(straight).to_have_attribute("aria-pressed", "true")
                    expect(latch).to_have_attribute("aria-pressed", "true")

                    start = page.evaluate("repeatProbe.hits.length")
                    begin(grid.locator("button").nth(24))
                    page.wait_for_function("n=>repeatProbe.hits.length>=n+3", arg=start)
                    page.mouse.up()
                    moved = page.evaluate("n=>repeatProbe.hits.slice(n)", start)
                    self.assertTrue(all(h["lane"] == 0 and h["velocity"] == 96 for h in moved))
                    self.assertAlmostEqual(moved[1]["at"] - moved[0]["at"], .125, places=4)
                    start = page.evaluate("repeatProbe.hits.length")
                    begin(grid.locator("button").nth(24))
                    page.wait_for_function("n=>repeatProbe.hits.length>=n+2", arg=start)
                    # Keyboard arrow while a mouse-trigger is still down: no dangling repeat.
                    up.press("Enter")
                    expect(up).to_have_attribute("aria-pressed", "true")
                    no_more(0)
                    page.mouse.up()
                    restored = grid.locator("button").evaluate_all("pads=>pads.map(p=>p.getAttribute('aria-label'))")
                    self.assertEqual(restored, labels)
                    expect(straight).to_have_attribute("aria-pressed", "true")
                    self.assertEqual(page.evaluate("repeatProbe.snapshot()"), snapshot)
                    # Release during lookahead cancels a future source, not one already sounding.
                    cancelled = page.evaluate("""async () => {
                        const {RhythmNoteRepeat}=await import("./rhythm-note-repeat.js");
                        let now=10;
                        const cancelled=[];
                        const repeat=new RhythmNoteRepeat({now:()=>now,bpm:()=>120});
                        repeat.holdRate("rate",6);  // 1/16
                        repeat.start("pad",at=>()=>cancelled.push(at),now);
                        now=10.1;repeat.tick();   // prepares 10.125
                        now=10.23;repeat.tick();  // prepares 10.25
                        repeat.release("pad");
                        repeat.reset();
                        return cancelled;
                    }""")
                    self.assertEqual(cancelled, [10.25])
            finally:
                server.shutdown()
                thread.join(timeout=2)
