"""A digital capture pad changes recorded PCM, not the raw input warning."""
import math
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from wave import open as open_wave

from test_rhythm_mixer_mute_audio import QuietServer

INPUT = """
window.padInputContexts=[];
navigator.mediaDevices.getUserMedia=async()=>{
 const ctx=new AudioContext(),dest=ctx.createMediaStreamDestination();
 const osc=ctx.createOscillator(),gain=ctx.createGain();
 osc.frequency.value=600;gain.gain.value=.9998;
 osc.connect(gain).connect(dest);osc.start();
 window.padInputContexts.push({ctx,dest});
 await ctx.resume();
 return dest.stream;
};
"""


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class SampleRecInputPad(unittest.TestCase):
    def test_external_wav_is_twelve_db_quieter_and_input_warning_stays_raw(self):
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
                    page.add_init_script(INPUT)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.locator("#sampleRecKey").click()
                    source = page.get_by_role("combobox", name="Recording source")
                    pad = page.get_by_role("button", name="Input pad −12 dB", include_hidden=True)
                    expect(pad).to_be_hidden()
                    source.select_option("external")
                    expect(pad).to_have_attribute("aria-pressed", "false")
                    fixed = page.get_by_role("group", name="Sample recording length")
                    fixed.get_by_role("button", name="Fixed recording length").click()
                    fixed.get_by_role("button", name="8 steps", exact=True).click()
                    page.evaluate('document.querySelector("#tempo").value=120')

                    def record_and_export(slot):
                        page.get_by_role("button", name="Record external input").click()
                        expect(page.locator("#sampleRecInputClip")).to_contain_text("Clipping")
                        expect(pad).to_be_hidden()
                        expect(page.get_by_role("button", name=f"Slot {slot}: External take {slot}")).to_be_visible()
                        with page.expect_download() as download:
                            page.locator("#downloadResample").click()
                        with open_wave(str(download.value.path()), "rb") as wav:
                            self.assertEqual((wav.getnchannels(), wav.getframerate(), wav.getnframes()),
                                             (1, 48000, 48000))
                            data = wav.readframes(wav.getnframes())
                        return max(abs(int.from_bytes(data[i:i + 2], "little", signed=True))
                                   for i in range(0, len(data), 2))

                    raw = record_and_export(9)
                    page.get_by_role("button", name="Slot 10: Empty").click()
                    pad.click()
                    expect(pad).to_have_attribute("aria-pressed", "true")
                    lowered = record_and_export(10)
                    self.assertGreater(raw, 32000)
                    self.assertAlmostEqual(20 * math.log10(lowered / raw), -12, delta=.2)
                    expect(page.get_by_role("button", name="Slot 9: External take 9")).to_be_visible()
                    page.evaluate("Promise.all(padInputContexts.map(x=>x.ctx.close()))")
            finally:
                server.shutdown()
                thread.join(timeout=2)
