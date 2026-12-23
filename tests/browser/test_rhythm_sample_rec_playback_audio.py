"""Sample Rec source pad and nondestructive Gated/Reverse audition."""
import os
import struct
import threading
import unittest
import wave
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


FIXTURE = """
window.recProbe=async()=>{
  await enable();
  const ctx=rig.ctx,rate=48000,audio=ctx.createBuffer(2,rate,rate);
  for(const [ch,scale] of [[0,1],[1,.5]]){
    const s=audio.getChannelData(ch);
    s.fill(.1*scale,0,12000);s.fill(.4*scale,12000,24000);
    s.fill(-.25*scale,24000,36000);s.fill(.7*scale,36000);
  }
  sampleRecSlots[8]={audio,trim:[6000,30000]};
  const create=ctx.createBufferSource.bind(ctx);
  ctx.createBufferSource=()=>{
    const source=create(),start=source.start.bind(source);
    source.start=(...args)=>{
      if(source===sampleRecPreview)window.lastPreview={source,args};
      return start(...args);
    };
    return source;
  };
  window.previewSettings=()=>({args:lastPreview.args,loop:lastPreview.source.loop,
     loopStart:lastPreview.source.loopStart,loopEnd:lastPreview.source.loopEnd});
  window.previewPCM=async()=>{
    const {source:preview,args}=lastPreview,ctx=new OfflineAudioContext(2,48000,48000);
    const source=ctx.createBufferSource();source.buffer=preview.buffer;
    source.loop=preview.loop;source.loopStart=preview.loopStart;source.loopEnd=preview.loopEnd;
    source.connect(ctx.destination);source.start(...args);
    const pcm=await ctx.startRendering();
    return [0,1].map(ch=>[0,5900,6100,17900,18100,23900,24100,29900,30100,41900,42100,47900]
      .map(i=>pcm.getChannelData(ch)[i]));
  };
  window.previewActive=()=>sampleRecPreview!==null;
  window.originalData=()=>({trim:sampleRecSlots[8].trim,values:[0,1].map(ch=>
       [0,6000,12000,24000,29999,30000,47999].map(i=>audio.getChannelData(ch)[i])),
       project:localStorage.getItem(storage)});
  render();
};
"""


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class SampleRecPlayback(unittest.TestCase):
    def run_browser(self, check, instrument=False):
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
                    if instrument:
                        def append(route):
                            response = route.fetch()
                            route.fulfill(response=response, body=response.text()+FIXTURE)
                        page.route("**/lab.js", append)
                    page.add_init_script("""(() => {
                        window.inputRequests=0;
                        navigator.mediaDevices.getUserMedia=async()=>{
                          inputRequests++;throw new Error("source selector must not request input");
                        };
                    })()""")
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.locator("#sampleRecKey").click()
                    check(page)
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_pad_31_changes_source_without_requesting_microphone(self):
        from playwright.sync_api import expect

        def check(page):
            source = page.get_by_role("combobox", name="Recording source")
            pad = page.get_by_role("button", name="Pad 31 · Resample source")
            threshold = page.get_by_role("button", name="Recording threshold", include_hidden=True)
            expect(source).to_have_value("resample")
            expect(pad).to_have_attribute("aria-pressed", "true")
            expect(threshold).to_be_hidden()
            pad.click()
            expect(source).to_have_value("external")
            expect(pad).to_have_attribute("aria-pressed", "false")
            expect(threshold).to_be_visible()
            expect(page.locator("#recordOrgan")).to_have_accessible_name("Record external input")
            source.select_option("resample")
            expect(pad).to_have_attribute("aria-pressed", "true")
            expect(threshold).to_be_hidden()
            pad.click()
            pad.click()
            expect(source).to_have_value("resample")
            self.assertEqual(page.evaluate("inputRequests"), 0)

        self.run_browser(check)

    def test_gated_reverse_trim_and_forward_export(self):
        from playwright.sync_api import expect

        def check(page):
            page.evaluate("recProbe()")
            take = page.get_by_role("button", name="Slot 9: Resample 9")
            gate = page.get_by_role("button", name="Gated audition")
            reverse = page.get_by_role("button", name="Reverse audition")
            loop = page.get_by_role("button", name="Loop audition")
            page.locator("#save").evaluate("(b)=>b.click()")
            baseline = page.evaluate("originalData()")
            expect(gate).to_have_attribute("aria-pressed", "false")
            expect(reverse).to_have_attribute("aria-pressed", "false")
            reverse.click()
            take.click()
            page.wait_for_function("!!window.lastPreview")
            self.assertEqual(page.evaluate("previewSettings().args"), [0,.375,.5])
            left, right = page.evaluate("previewPCM()")
            self.assertEqual([round(x,2) for x in left[:7]], [-.25,-.25,.4,.4,.1,.1,0])
            self.assertEqual([round(x,3) for x in right[:7]], [-.125,-.125,.2,.2,.05,.05,0])
            gate.click()
            expect(gate).to_have_attribute("aria-pressed", "true")
            expect(loop).to_have_attribute("aria-pressed", "false")
            take.focus()
            page.keyboard.down("Space")
            page.wait_for_function("previewActive()")
            self.assertFalse(page.evaluate("previewSettings().loop"))
            page.keyboard.up("Space")
            page.wait_for_function("!previewActive()")
            loop.click()
            expect(gate).to_have_attribute("aria-pressed", "false")
            expect(loop).to_have_attribute("aria-pressed", "true")
            take.hover()
            page.mouse.down()
            page.wait_for_function("previewActive() && previewSettings().loop")
            self.assertEqual(page.evaluate("previewSettings()"),
                             {"args":[0,.375],"loop":True,"loopStart":.375,"loopEnd":.875})
            left, _ = page.evaluate("previewPCM()")
            self.assertEqual([round(x,2) for x in left[:6]], [round(x,2) for x in left[6:]])
            take.dispatch_event("pointercancel", {"pointerId":1})
            page.mouse.up()
            page.wait_for_function("!previewActive()")
            # The reverse preview is not a destructive reverse or export effect.
            with page.expect_download() as dl:
                page.get_by_role("button", name="Download WAV").click()
            with wave.open(str(dl.value.path()),"rb") as wav:
                self.assertEqual((wav.getframerate(),wav.getnframes(),wav.getnchannels()),(48000,24000,1))
                pcm = [v[0]/32768 for v in struct.iter_unpack("<h",wav.readframes(wav.getnframes()))]
            self.assertGreater(pcm[0],.04)
            self.assertGreater(pcm[6000],.25)
            self.assertLess(pcm[-1],-.12)
            self.assertEqual(page.evaluate("originalData()"),baseline)
            take.hover()
            page.mouse.down()
            page.wait_for_function("previewActive()")
            reverse.evaluate("(b)=>b.click()")
            page.wait_for_function("!previewActive()")
            page.mouse.up()
            self.assertEqual(page.evaluate("originalData()"),baseline)
            # Switching the held playback mode off must not turn its release
            # into a fresh one-shot audition.
            take.hover()
            page.mouse.down()
            page.wait_for_function("previewActive()")
            loop.evaluate("(b)=>b.click()")
            page.wait_for_function("!previewActive()")
            page.mouse.up()
            page.wait_for_timeout(100)
            self.assertFalse(page.evaluate("previewActive()"))

        self.run_browser(check, instrument=True)
