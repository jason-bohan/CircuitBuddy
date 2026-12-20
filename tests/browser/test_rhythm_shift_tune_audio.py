"""Stock Macro 1 Shift turns through the actual lab and Chromium audio graph."""
import math
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm audio test")
class RhythmShiftTune(unittest.TestCase):
    def test_selected_track_semitone_and_fine_pitch(self):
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
                        route.fulfill(response=response, body=response.text() +
                                      "\nwindow.tuneProbe={rig,get track(){return tr},get tracks(){return tracks}};")

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.wait_for_function("!!window.tuneProbe")
                    page.locator("#bank button").nth(2).click()
                    self.assertEqual(page.evaluate("tuneProbe.track"), 2)
                    knob = page.get_by_role("slider", name="Tune", exact=True)
                    knob.press("Shift+ArrowUp")
                    expect(knob).to_have_attribute("aria-valuetext", "+100 cents")
                    one_semitone = page.evaluate("tuneProbe.tracks[2].macro[0]")
                    pointer = knob.locator("xpath=..").locator("i")
                    pointer.hover()
                    box = pointer.bounding_box()
                    x, y = round(box["x"] + box["width"] / 2), round(box["y"] + box["height"] / 2)
                    page.mouse.move(x, y)
                    page.keyboard.down("Shift")
                    page.mouse.down()
                    page.mouse.move(x, y - 4)
                    page.mouse.up()
                    page.keyboard.up("Shift")
                    expect(knob).to_have_attribute("aria-valuetext", "+500 cents")
                    knob.press("ArrowDown")
                    expect(knob).to_have_attribute("aria-valuetext", "+480 cents")
                    knob.press("Shift+ArrowDown")
                    expect(knob).to_have_attribute("aria-valuetext", "+380 cents")
                    self.assertEqual(page.evaluate("tuneProbe.track"), 2)
                    snapshot = page.evaluate("tuneProbe.tracks.map(t=>t.macro[0])")
                    self.assertEqual(snapshot[:2] + snapshot[3:], [64] * 7)

                    result = page.evaluate("""async oneSemitone => {
                        const {AudioRig} = await import("./audio.js");
                        async function render(lane,tune=tuneProbe.tracks[lane].macro[0]){
                            const ctx=new OfflineAudioContext(2,24000,48000);
                            window.AudioContext=function(){return ctx};
                            ctx.resume=async()=>{};
                            const rig=new AudioRig({stockSampleTuning:tuneProbe.rig.stockSampleTuning});
                            await rig.enable();
                            const tone=ctx.createBuffer(1,24000,48000);
                            const mono=tone.getChannelData(0);
                            for(let i=0;i<mono.length;i++)mono[i]=Math.sin(2*Math.PI*440*i/48000)*.4;
                            rig.drums[0]=tone;
                            rig.master(100,0,true);
                            rig.drum(0,127,0,[tune,0,127,64,0,0,127,0],lane);
                            const pcm=(await ctx.startRendering()).getChannelData(0);
                            let first=-1,last=-1,crossings=0;
                            for(let i=4800;i<16800;i++)if(pcm[i-1]<=0&&pcm[i]>0){
                                const crossing=i-1-pcm[i-1]/(pcm[i]-pcm[i-1]);
                                if(first<0)first=crossing;
                                last=crossing;crossings++;
                            }
                            return (crossings-1)*48000/(last-first);
                        }
                        return [await render(0),await render(2,oneSemitone),await render(2)];
                    }""", one_semitone)
                    self.assertAlmostEqual(result[0], 440, delta=0.6)
                    self.assertAlmostEqual(result[1], 440 * math.pow(2, 100 / 1200), delta=0.6)
                    self.assertAlmostEqual(result[2], 440 * math.pow(2, 380 / 1200), delta=0.6)
            finally:
                server.shutdown()
                thread.join(timeout=2)
