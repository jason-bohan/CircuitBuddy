"""Stock Start and Length Shift gestures with a real Chromium sample render."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm audio test")
class RhythmShiftStartLength(unittest.TestCase):
    def test_fine_pointer_and_keyboard_changes_only_the_selected_sample_window(self):
        from playwright.sync_api import sync_playwright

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
                                      "\nwindow.trimProbe={get track(){return tr},get tracks(){return tracks}};")

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.wait_for_function("!!window.trimProbe")
                    page.locator("#bank button").nth(2).click()
                    self.assertEqual(page.evaluate("trimProbe.track"), 2)
                    start = page.get_by_role("slider", name="Start", exact=True)
                    length = page.get_by_role("slider", name="Length", exact=True)
                    values = lambda: page.evaluate("trimProbe.tracks[2].macro.slice(1,3)")

                    def turn(knob, pixels, keyboard_shift=False):
                        pointer = knob.locator("xpath=..").locator("i")
                        pointer.hover()
                        box = pointer.bounding_box()
                        x, y = round(box["x"] + box["width"] / 2), round(box["y"] + box["height"] / 2)
                        page.mouse.move(x, y)
                        if keyboard_shift:
                            page.keyboard.down("Shift")
                        page.mouse.down()
                        page.mouse.move(x, y - pixels, steps=abs(pixels))
                        page.mouse.up()
                        if keyboard_shift:
                            page.keyboard.up("Shift")

                    turn(start, 8)
                    self.assertEqual(values(), [8, 127])
                    turn(start, 8, keyboard_shift=True)
                    self.assertEqual(values(), [10, 127])
                    turn(length, -16)
                    self.assertEqual(values(), [10, 111])
                    # Exercise the physical-style on-screen Shift control as well.
                    shift = page.locator("#shiftKey")
                    shift.focus()
                    page.keyboard.down("Space")
                    self.assertEqual(shift.get_attribute("aria-pressed"), "true")
                    turn(length, -16)
                    page.keyboard.up("Space")
                    self.assertEqual(values(), [10, 107])
                    length.press("ArrowDown")
                    self.assertEqual(values(), [10, 103])
                    length.press("Shift+ArrowUp")
                    self.assertEqual(values(), [10, 104])
                    start.press("Shift+ArrowDown")
                    self.assertEqual(values(), [9, 104])
                    start.press("Shift+ArrowUp")
                    self.assertEqual(values(), [10, 104])
                    self.assertEqual(page.evaluate("trimProbe.track"), 2)
                    self.assertEqual(page.evaluate("trimProbe.tracks.filter((_,i)=>i!==2).map(t=>t.macro.slice(1,3))"),
                                     [[0, 127]] * 7)

                    windows = page.evaluate("""async () => {
                        const {AudioRig} = await import("./audio.js");
                        async function render(lane){
                            const ctx=new OfflineAudioContext(2,72000,48000);
                            window.AudioContext=function(){return ctx};
                            ctx.resume=async()=>{};
                            const rig=new AudioRig();
                            await rig.enable();
                            const sample=ctx.createBuffer(1,61440,48000);
                            const mono=sample.getChannelData(0);
                            for(let i=9600;i<mono.length;i++)mono[i]=Math.sin(2*Math.PI*440*i/48000)*.7;
                            rig.drums[0]=sample;
                            rig.master(100,0,true);
                            rig.drum(0,127,0,trimProbe.tracks[lane].macro,lane);
                            const pcm=(await ctx.startRendering()).getChannelData(0);
                            return [pcm.findIndex(x=>Math.abs(x)>0.01)/48000,
                                    pcm.findLastIndex(x=>Math.abs(x)>0.01)/48000];
                        }
                        return [await render(0),await render(2)];
                    }""")
                    self.assertAlmostEqual(windows[0][0], .20, delta=.003)
                    self.assertAlmostEqual(windows[0][1], 1.28, delta=.005)
                    self.assertAlmostEqual(windows[1][0], .10, delta=.003)
                    self.assertAlmostEqual(windows[1][1], 1.18 * 105 / 128, delta=.008)
            finally:
                server.shutdown()
                thread.join(timeout=2)
