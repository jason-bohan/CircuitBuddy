"""A real browser AudioWorklet waits for external onset before timed capture."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from wave import open as open_wave

from test_rhythm_mixer_mute_audio import QuietServer

INPUT = """
window.thresholdInputs=[];
navigator.mediaDevices.getUserMedia=async()=>{
 const ctx=new AudioContext(),dest=ctx.createMediaStreamDestination();
 const osc=ctx.createOscillator(),gain=ctx.createGain();
 osc.frequency.value=600;gain.gain.value=.0008;
 osc.connect(gain).connect(dest);osc.start();
 window.thresholdInputs.push({ctx,dest,gain});
 await ctx.resume();
 return dest.stream;
};
"""


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class SampleRecThreshold(unittest.TestCase):
    def test_arms_cancels_and_records_full_fixed_take_after_input(self):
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
                    threshold = page.get_by_role("button", name="Recording threshold", include_hidden=True)
                    expect(threshold).to_be_hidden()
                    source.select_option("external")
                    expect(threshold).to_have_attribute("aria-pressed", "false")
                    threshold.click()
                    expect(threshold).to_have_attribute("aria-pressed", "true")
                    fixed = page.get_by_role("group", name="Sample recording length")
                    fixed.get_by_role("button", name="Fixed recording length").click()
                    fixed.get_by_role("button", name="8 steps", exact=True).click()
                    page.evaluate('document.querySelector("#tempo").value=120')

                    record = page.locator("#recordOrgan")
                    progress = page.get_by_role("progressbar", name="Sample recording progress", include_hidden=True)
                    record.click()
                    expect(record).to_have_accessible_name("Cancel waiting for input")
                    page.wait_for_function('document.querySelector("#sampleRecInputDb").textContent.includes("<")')
                    expect(progress).to_be_hidden()
                    expect(progress).to_have_attribute("aria-valuenow", "0")
                    record.click()
                    expect(page.get_by_role("button", name="Slot 9: Empty")).to_be_visible()
                    page.wait_for_function('thresholdInputs[0].dest.stream.getAudioTracks()[0].readyState==="ended"')

                    record.click()
                    expect(record).to_have_accessible_name("Cancel waiting for input")
                    page.wait_for_function('document.querySelector("#sampleRecInputDb").textContent.includes("<")')
                    page.evaluate("thresholdInputs[1].gain.gain.value=.25")
                    expect(record).to_have_accessible_name("Stop external recording")
                    expect(progress).to_be_visible()
                    expect(page.get_by_role("button", name="Slot 9: External take 9")).to_be_visible()
                    expect(progress).to_be_hidden()

                    with page.expect_download() as dl:
                        page.locator("#downloadResample").click()
                    with open_wave(str(dl.value.path()), "rb") as wav:
                        self.assertEqual((wav.getframerate(), wav.getnframes()), (48000, 48000))
                        first = wav.readframes(2400)
                    peak = max(abs(int.from_bytes(first[i:i + 2], "little", signed=True))
                               for i in range(0, len(first), 2))
                    self.assertGreater(peak, 2000, "the first 50 ms should contain the triggering sound")
                    page.wait_for_function('thresholdInputs[1].dest.stream.getAudioTracks()[0].readyState==="ended"')
                    # Both input pads must be independently clickable. A
                    # quiet raw crossing remains valid even when the pad makes
                    # the exported take quieter than the trigger threshold.
                    page.get_by_role("button", name="Slot 10: Empty").click()
                    input_pad = page.get_by_role("button", name="Input pad −12 dB")
                    expect(threshold).to_have_attribute("aria-pressed", "true")
                    input_pad.click()
                    expect(input_pad).to_have_attribute("aria-pressed", "true")
                    expect(threshold).to_have_attribute("aria-pressed", "true")
                    record.click()
                    expect(record).to_have_accessible_name("Cancel waiting for input")
                    page.wait_for_function('document.querySelector("#sampleRecInputDb").textContent.includes("<")')
                    page.evaluate("thresholdInputs[2].gain.gain.value=.004")
                    expect(record).to_have_accessible_name("Stop external recording")
                    expect(page.get_by_role("button", name="Slot 10: External take 10")).to_be_visible()
                    with page.expect_download() as dl:
                        page.locator("#downloadResample").click()
                    with open_wave(str(dl.value.path()), "rb") as wav:
                        self.assertEqual((wav.getframerate(), wav.getnframes()), (48000, 48000))
                        first = wav.readframes(2400)
                    peak = max(abs(int.from_bytes(first[i:i + 2], "little", signed=True))
                               for i in range(0, len(first), 2))
                    self.assertGreater(peak, 24)
                    self.assertLess(peak, 45, "the WAV stays below the raw input threshold")
                    page.evaluate("Promise.all(thresholdInputs.map(x=>x.ctx.close()))")
            finally:
                server.shutdown()
                thread.join(timeout=2)
