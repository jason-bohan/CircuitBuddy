"""Stock Rhythm live drums respect Fixed Velocity without rewriting old hits."""
import os
import re
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm audio test")
class RhythmFixedVelocity(unittest.TestCase):
    def test_live_pressure_matches_fixed_96_and_stored_hits_keep_velocity(self):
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
                                hits.push({sound,velocity,macro:[...macro],lane});
                                drum(sound,velocity,at,macro,lane);
                            };
                            steps[0].velocity=40;
                            window.velocityProbe={hits,stored:()=>JSON.stringify(steps),held:()=>gesture.get(0)?.held||[...heldKeyboardSteps.values()].some(s=>s.preview)};
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    snapshot = page.evaluate("velocityProbe.stored()")
                    trigger = page.locator("#sampleRecKey")
                    toggle = page.locator("#velocityKey")
                    grid = page.get_by_role("group", name="Live Drum Pads")
                    note = page.locator("#seqView")

                    def shifted(button):
                        page.keyboard.down("Shift")
                        button.click(timeout=1800)
                        page.keyboard.up("Shift")

                    def hit(lane, velocity, count):
                        button = grid.get_by_role("button", name=f"Play Track {lane}", exact=True)
                        button.dispatch_event(
                            "pointerdown", {"button": 0, "pointerType": "pen", "pressure": velocity / 127,
                                            "isPrimary": True, "pointerId": lane})
                        page.wait_for_function("n=>velocityProbe.hits.length===n", arg=count)
                        button.dispatch_event("pointerup", {"pointerId": lane})

                    def preview_step(count, keyboard=False):
                        # Do not toggle this programmed step: hold it long enough to audition then select.
                        step = page.locator("[data-note-step]").first if keyboard else page.locator("#grid button").first
                        step.hover()
                        page.mouse.down()
                        page.wait_for_function("n=>velocityProbe.hits.length===n", arg=count)
                        page.wait_for_function("velocityProbe.held()")
                        page.mouse.up()

                    page.keyboard.down("Shift")
                    expect(toggle).to_have_attribute("data-velocity-mode", "variable", timeout=1800)
                    page.keyboard.up("Shift")
                    preview_step(1)
                    shifted(trigger)
                    expect(grid).to_be_visible()
                    expect(grid.get_by_role("button", name=re.compile("^Play Track "))).to_have_count(8)
                    hit(1, 40, 2)
                    hit(2, 120, 3)
                    hit(1, 96, 4)
                    page.keyboard.down("Shift")
                    toggle.click()
                    expect(toggle).to_have_attribute("data-velocity-mode", "fixed")
                    page.keyboard.up("Shift")
                    expect(grid).to_be_visible()
                    hit(1, 40, 5)
                    hit(2, 120, 6)
                    page.get_by_role("button", name="Track 1", exact=True).click()
                    note.click()
                    expect(grid).to_be_hidden()
                    preview_step(7, keyboard=True)
                    shifted(trigger)
                    shifted(toggle)
                    hit(1, 40, 8)
                    hit(2, 120, 9)
                    mouse_pad = grid.get_by_role("button", name="Play Track 3", exact=True)
                    mouse_pad.click()
                    page.wait_for_function("velocityProbe.hits.length===10")
                    shifted(toggle)
                    mouse_pad.click()
                    page.wait_for_function("velocityProbe.hits.length===11")
                    self.assertEqual(page.evaluate("velocityProbe.stored()"), snapshot)
                    self.assertEqual(page.evaluate("velocityProbe.hits.map(h=>[h.lane,h.velocity])"),
                                     [[0, 40], [0, 40], [1, 120], [0, 96], [0, 96], [1, 96],
                                      [0, 40], [0, 40], [1, 120], [2, 127], [2, 96]])

                    levels = page.evaluate("""async () => {
                        const {AudioRig}=await import("./audio.js");
                        async function rms({velocity,macro,lane}){
                            const ctx=new OfflineAudioContext(2,10000,48000);
                            ctx.resume=async()=>{};
                            window.AudioContext=function(){return ctx};
                            const voice=new AudioRig();
                            await voice.enable();
                            const sample=ctx.createBuffer(1,9600,48000);
                            sample.getChannelData(0).forEach((_,i,a)=>a[i]=.25*Math.sin(i*440*2*Math.PI/48000));
                            voice.drums[0]=sample;
                            voice.master(100,0,true);
                            voice.drum(0,velocity,0,macro,lane);
                            const pcm=(await ctx.startRendering()).getChannelData(0).slice(1500,6000);
                            return Math.sqrt(pcm.reduce((sum,n)=>sum+n*n,0)/pcm.length);
                        }
                        const levels=[];
                        for(const hit of velocityProbe.hits)levels.push(await rms(hit));
                        return levels;
                    }""")
                    self.assertGreater(levels[2], levels[1] * 2.9)
                    self.assertAlmostEqual(levels[3], levels[4], delta=0.00001)
                    self.assertAlmostEqual(levels[3], levels[5], delta=0.00001)
                    self.assertAlmostEqual(levels[0], levels[6], delta=0.00001)
                    self.assertAlmostEqual(levels[1], levels[7], delta=0.00001)
                    self.assertAlmostEqual(levels[2], levels[8], delta=0.00001)
                    self.assertGreater(levels[9], levels[10])
                    self.assertAlmostEqual(levels[3], levels[10], delta=0.00001)
            finally:
                server.shutdown()
                thread.join(timeout=2)
