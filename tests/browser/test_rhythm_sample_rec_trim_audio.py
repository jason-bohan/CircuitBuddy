"""Trim only the selected tab-local take; hear and export the same interval."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from wave import open as open_wave

from test_rhythm_mixer_mute_audio import QuietServer

FIXTURE = """
window.trimFixture=async()=>{
 await enable();
 const ctx=rig.ctx;
 for(const [slot,rate] of [[8,48000],[9,44100]]){
   const audio=ctx.createBuffer(1,rate,rate),samples=audio.getChannelData(0);
   samples.fill(.2,0,rate/4);samples.fill(.6,rate/4,rate/2);samples.fill(-.4,rate/2,rate);
   sampleRecSlots[slot]={audio};
 }
 const create=ctx.createBufferSource.bind(ctx);
 ctx.createBufferSource=()=>{
   const source=create(),start=source.start.bind(source);
   source.start=(...args)=>{
     if(source===sampleRecPreview)window.trimPreview={args,loop:source.loop,
       loopStart:source.loopStart,loopEnd:source.loopEnd};
     return start(...args);
   };
   return source;
 };
 window.trimRender=async()=>{
   const cfg=window.trimPreview,original=sampleRecSlots[8].audio;
   const off=new OfflineAudioContext(1,original.length,original.sampleRate),source=off.createBufferSource();
   source.buffer=original;source.loop=cfg.loop;source.loopStart=cfg.loopStart;source.loopEnd=cfg.loopEnd;
   source.connect(off.destination);source.start(...cfg.args);
   const pcm=(await off.startRendering()).getChannelData(0);
   return [0,11999,12000,23999,24000].map(i=>pcm[i]);
 };
 window.trimUnchanged=()=>[sampleRecSlots[8].audio.length,sampleRecSlots[8].audio.getChannelData(0)[0],
   sampleRecSlots[9].audio.length,tracks[0].macro.slice(),sampleRecPreview===null];
 render();
};
"""


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class SampleRecTrim(unittest.TestCase):
    def test_selected_trim_preserves_original_and_matches_loop_and_wav(self):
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
                        route.fulfill(response=response, body=response.text() + FIXTURE)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.locator("#sampleRecKey").click()
                    page.evaluate("trimFixture()")
                    take = page.get_by_role("button", name="Slot 9: Resample 9")
                    neighbor = page.get_by_role("button", name="Slot 10: Resample 10")
                    take.click()
                    start = page.get_by_role("slider", name="Take Start")
                    length = page.get_by_role("slider", name="Take Length")
                    expect(start).to_have_value("0")
                    initial = page.evaluate("trimUnchanged()")
                    start.press("ArrowRight")
                    expect(start).to_have_value("10")
                    start.press("Shift+ArrowRight")
                    expect(start).to_have_value("11")
                    dial = start.locator("..").locator("i")
                    box = dial.bounding_box()
                    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
                    page.mouse.move(x, y)
                    page.mouse.down()
                    page.mouse.move(x, y - 3)
                    page.mouse.up()
                    expect(start).to_have_value("41")
                    start.evaluate("(el)=>{el.value=250;el.dispatchEvent(new Event('input',{bubbles:true}));}")
                    length.evaluate("(el)=>{el.value=250;el.dispatchEvent(new Event('input',{bubbles:true}));}")
                    expect(page.get_by_role("img", name="Take trim: 250 ms start, 250 ms length")).to_be_visible()

                    take.click()
                    page.wait_for_function("trimPreview.args[1]===.25")
                    self.assertEqual(page.evaluate("trimPreview.args"), [0, .25, .25])
                    self.assertEqual([round(x, 2) for x in page.evaluate("trimRender()")], [.6, .6, 0, 0, 0])
                    page.get_by_role("button", name="Loop audition").click()
                    take.hover()
                    page.mouse.down()
                    page.wait_for_function("trimPreview.loop")
                    self.assertEqual(page.evaluate("trimPreview.loopStart"), .25)
                    self.assertEqual(page.evaluate("trimPreview.loopEnd"), .5)
                    self.assertEqual(page.evaluate("trimPreview.args"), [0, .25])
                    self.assertEqual([round(x, 2) for x in page.evaluate("trimRender()")], [.6] * 5)
                    page.mouse.up()

                    with page.expect_download() as info:
                        page.locator("#downloadResample").click()
                    with open_wave(str(info.value.path()), "rb") as wav:
                        self.assertEqual((wav.getframerate(), wav.getnframes()), (48000, 12000))
                        self.assertGreater(int.from_bytes(wav.readframes(1), "little", signed=True), 18000)
                    neighbor.click()
                    expect(start).to_have_value("0")
                    expect(length).to_have_value("1000")
                    length.evaluate("(el)=>{el.value=6;el.dispatchEvent(new Event('input',{bubbles:true}));}")
                    expect(length).to_have_value("6")
                    with page.expect_download() as info:
                        page.locator("#downloadResample").click()
                    with open_wave(str(info.value.path()), "rb") as wav:
                        self.assertEqual((wav.getframerate(), wav.getnframes()), (48000, 288))
                    take.click()
                    expect(start).to_have_value("250")
                    expect(length).to_have_value("250")
                    self.assertEqual(page.evaluate("trimUnchanged().slice(0,4)"), initial[:4])
                    page.get_by_role("button", name="Slot 1:", exact=False).first.click()
                    expect(start).not_to_be_visible()
            finally:
                server.shutdown()
                thread.join(timeout=2)
