"""Explicit Clear + slot only removes a disposable browser recording."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm")
class SampleRecClear(unittest.TestCase):
    def test_clear_reuses_captured_slot_and_guards_other_audio(self):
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
                          steps[0].on=true;tracks[0].sound=0;patternLength=16;$("tempo").value=120;
                          let trackedPreview=null;
                          window.recClearProbe={
                            async seed(){await enable();
                              for(const [i,hz] of [[8,440],[9,550],[10,660]]){
                                const b=rig.ctx.createBuffer(2,rig.ctx.sampleRate*5,rig.ctx.sampleRate);
                                for(let c=0;c<2;c++){
                                  const data=b.getChannelData(c);
                                  for(let f=0;f<data.length;f++)data[f]=.25*Math.sin(f*2*Math.PI*hz/b.sampleRate);
                                }
                                sampleRecSlots[i]={audio:b,external:false};
                              }
                              render();
                            },
                            state:()=>({selected:sampleRecSlot,occupied:sampleRecSlots.map(Boolean),
                              preview:!!sampleRecPreview,playingSame:sampleRecPreview===trackedPreview,
                              active:!!sampleRecTake?.capture,clock:rig.ctx?.currentTime??0}),
                            mark(){trackedPreview=sampleRecPreview;},
                            project:()=>JSON.stringify([steps,tracks]),
                            peak(i){const d=sampleRecSlots[i]?.audio.getChannelData(0);
                              return d?d.reduce((m,x)=>Math.max(m,Math.abs(x)),0):0;}
                          };
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.locator("#sampleRecKey").click()
                    grid = page.get_by_role("group", name="Sample Rec slots")
                    record = page.locator("#recordOrgan")
                    clear = page.locator("#clearKey")
                    download = page.get_by_role("button", name="Download WAV")
                    base = page.evaluate("recClearProbe.project()")
                    page.evaluate("recClearProbe.seed()")
                    clip9 = grid.get_by_role("button", name="Slot 9: Resample 9")
                    slot9 = grid.get_by_role("button", name="Slot 9: Empty")
                    clip10 = grid.get_by_role("button", name="Slot 10: Resample 10")
                    slot10 = grid.get_by_role("button", name="Slot 10: Empty")
                    clip11 = grid.get_by_role("button", name="Slot 11: Resample 11")
                    factory = grid.get_by_role("button", name="Slot 1: Kick")

                    def erase(pad):
                        clear.hover()
                        page.mouse.down()
                        pad.press("Enter")
                        page.mouse.up()

                    clip9.click()
                    page.wait_for_function("recClearProbe.state().preview")
                    expect(download).to_be_enabled()
                    clear.focus()
                    page.keyboard.down("Space")
                    clip9.click()
                    page.keyboard.up("Space")
                    expect(slot9).to_be_visible()
                    expect(slot9).to_have_attribute("aria-pressed", "true")
                    expect(record).to_be_enabled()
                    expect(download).to_be_disabled()
                    self.assertFalse(page.evaluate("recClearProbe.state().preview"))
                    erase(factory)
                    expect(factory).to_be_visible()
                    expect(slot9).to_have_attribute("aria-pressed", "true")
                    expect(clip10).to_be_visible()
                    expect(clip11).to_be_visible()

                    clip11.click()
                    page.wait_for_function("recClearProbe.state().preview")
                    page.evaluate("recClearProbe.mark()")
                    erase(clip10)
                    expect(slot10).to_be_visible()
                    expect(clip11).to_have_attribute("aria-pressed", "true")
                    self.assertTrue(page.evaluate("recClearProbe.state().playingSame"))
                    self.assertAlmostEqual(page.evaluate("recClearProbe.peak(10)"), .25, delta=.002)

                    # The cleared slot can record actual simulator audio again.
                    slot9.click()
                    record.click()
                    page.wait_for_function("recClearProbe.state().active")
                    clear.hover()
                    page.mouse.down()
                    expect(clear).to_have_attribute("aria-pressed", "false")
                    expect(clip11).to_be_disabled()
                    page.mouse.up()
                    page.locator("#play").click()
                    started = page.evaluate("recClearProbe.state().clock")
                    page.wait_for_function("t=>recClearProbe.state().clock>t+.6", arg=started)
                    record.click()
                    expect(clip9).to_be_visible()
                    page.locator("#play").click()
                    self.assertGreater(page.evaluate("recClearProbe.peak(8)"), .01)
                    expect(clip11).to_be_visible()
                    expect(slot10).to_be_visible()
                    self.assertEqual(page.evaluate("recClearProbe.project()"), base)
                    self.assertFalse(page.evaluate("!!localStorage.getItem('circuitbuddy.pattern.v3')"))
            finally:
                server.shutdown()
                thread.join(timeout=2)
