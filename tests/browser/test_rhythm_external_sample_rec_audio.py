"""External Sample Rec captures a synthetic microphone, never the user's input."""
import math
import os
import struct
import tempfile
import threading
import unittest
import wave
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmExternalSampleRec(unittest.TestCase):
    def test_permission_cancel_audition_and_download(self):
        from playwright.sync_api import expect, sync_playwright

        web = Path(__file__).resolve().parents[2] / "web"
        with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(QuietServer, directory=str(web))
        ) as server:
            tone = Path(tmp) / "synthetic-input.wav"
            rate = 48000
            with wave.open(str(tone), "wb") as out:
                out.setparams((1, 2, rate, 0, "NONE", "not compressed"))
                out.writeframes(b"".join(struct.pack("<h", round(6700 * math.sin(2 * math.pi * 750 * i / rate)))
                                         for i in range(rate)))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                    args=["--mute-audio", "--autoplay-policy=no-user-gesture-required",
                          "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
                          f"--use-file-for-fake-audio-capture={tone}"],
                ) as browser:
                    page = browser.new_page()
                    page.add_init_script("""
                        const media=navigator.mediaDevices, real=media.getUserMedia.bind(media);
                        const start=AudioBufferSourceNode.prototype.start;
                        AudioBufferSourceNode.prototype.start=function(...args){
                          if(this.buffer?.numberOfChannels===2)probe.preview=this.buffer;
                          return start.apply(this,args);
                        };
                        const input=AudioContext.prototype.createMediaStreamSource;
                        AudioContext.prototype.createMediaStreamSource=function(stream){
                          const source=input.call(this,stream);
                          if(!probe.boost)return source;
                          const gain=this.createGain();
                          gain.gain.value=8;
                          source.connect(gain);
                          probe.boostGain=gain;
                          return gain;
                        };
                        window.probe={calls:[], streams:[], mode:"real", preview:null, boost:false};
                        media.getUserMedia=async constraints=>{
                          probe.calls.push(constraints);
                          if(probe.mode==="deny")throw new DOMException("Test denial","NotAllowedError");
                          if(probe.mode==="pause")await new Promise(resolve=>{probe.resume=resolve;});
                          const stream=await real(constraints);
                          probe.streams.push(stream);
                          return stream;
                        };
                    """)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    sample = page.locator("#sampleRecKey")
                    record = page.locator("#recordOrgan")
                    slots = page.get_by_role("group", name="Sample Rec slots")
                    source = page.get_by_role("combobox", name="Recording source")
                    status = page.locator("#status")
                    meter = page.get_by_role("meter", name="Input level")
                    sample.click()
                    expect(source).to_have_value("resample", timeout=2300)
                    expect(meter).to_be_hidden()
                    source.select_option("external")
                    self.assertEqual(page.evaluate("probe.calls.length"), 0)
                    slots.get_by_role("button", name="Slot 1: Kick").click()
                    expect(record).to_be_disabled()
                    slots.get_by_role("button", name="Slot 9: Empty").click()
                    expect(record).to_have_accessible_name("Record external input")

                    page.evaluate('probe.mode="deny"')
                    record.click()
                    expect(status).to_contain_text("permission")
                    expect(slots.get_by_role("button", name="Slot 9: Empty")).to_be_visible()
                    expect(record).to_be_enabled()

                    page.evaluate('probe.mode="pause"')
                    record.click()
                    page.wait_for_function("Boolean(probe.resume)")
                    expect(meter).to_be_hidden()
                    sample.click(modifiers=["Shift"])
                    expect(page.get_by_role("group", name="Live Drum Pads")).to_be_visible()
                    page.evaluate("probe.resume()")
                    page.wait_for_function('probe.streams[0]?.getAudioTracks()[0].readyState==="ended"')
                    sample.click()
                    expect(slots.get_by_role("button", name="Slot 9: Empty")).to_be_visible()

                    page.evaluate('probe.mode="real"')
                    record.click()
                    expect(record).to_have_accessible_name("Stop external recording")
                    expect(meter).to_be_visible(timeout=1800)
                    page.wait_for_function('document.querySelector("#sampleRecInputLevel")?.value > -25')
                    self.assertLess(float(meter.get_attribute("value")), -3)
                    expect(page.locator("#sampleRecInputClip")).to_be_empty()
                    self.assertEqual(page.evaluate("probe.calls.length"), 3)
                    page.wait_for_timeout(620)
                    record.click()
                    clip = slots.get_by_role("button", name="Slot 9: External take 9")
                    expect(clip).to_be_visible()
                    expect(meter).to_be_hidden()
                    page.wait_for_function('probe.streams[1]?.getAudioTracks()[0].readyState==="ended"')
                    constraints = page.evaluate("probe.calls.at(-1)")
                    self.assertFalse(constraints["video"])
                    for key in ("echoCancellation", "noiseSuppression", "autoGainControl"):
                        self.assertFalse(constraints["audio"][key])
                    clip.click()
                    page.wait_for_function("probe.preview?.length>0")
                    peak = page.evaluate("Math.max(...probe.preview.getChannelData(0).slice(-12000).map(Math.abs))")
                    self.assertGreater(peak, .05)

                    with page.expect_download() as transfer:
                        page.get_by_role("button", name="Download WAV").click()
                    download = transfer.value
                    self.assertEqual(download.suggested_filename, "CircuitBuddy-External-09.wav")
                    with wave.open(str(download.path()), "rb") as wav:
                        self.assertEqual((wav.getframerate(), wav.getnchannels(), wav.getsampwidth()), (48000, 1, 2))
                        frames = wav.getnframes()
                        pcm = [row[0] for row in struct.iter_unpack("<h", wav.readframes(frames))]
                    self.assertGreater(frames, 20000)
                    tail = pcm[-12000:]
                    freq = sum(a < 0 <= b for a, b in zip(tail, tail[1:])) * 4
                    self.assertAlmostEqual(freq, 750, delta=10)
                    self.assertFalse(page.evaluate("Boolean(localStorage.getItem('circuitbuddy.pattern.v3'))"))

                    slot10 = slots.get_by_role("button", name="Slot 10: Empty")
                    slot10.click()
                    page.evaluate("probe.boost=true")
                    record.click()
                    expect(record).to_have_accessible_name("Stop external recording")
                    expect(meter).to_be_visible()
                    clip_warning = page.locator("#sampleRecInputClip")
                    expect(clip_warning).to_have_text("Clipping · lower input gain")
                    page.evaluate("probe.boostGain.gain.value=1")
                    page.wait_for_function('document.querySelector("#sampleRecInputLevel").value < -3')
                    expect(clip_warning).to_have_text("Clipping · lower input gain")
                    page.keyboard.press("Escape")
                    expect(clip_warning).to_be_empty()
                    expect(meter).to_be_hidden()
                    page.wait_for_function('probe.streams[2]?.getAudioTracks()[0].readyState==="ended"')
                    expect(slot10).to_be_visible()
                    expect(clip).to_be_visible()
                    expect(meter).to_be_hidden()
                    source.select_option("resample")
                    expect(record).to_have_accessible_name("Start resampling")
                    record.click()
                    expect(record).to_have_accessible_name("Stop resampling")
                    expect(meter).to_be_hidden()
                    page.keyboard.press("Escape")
                    self.assertEqual(page.evaluate("probe.calls.length"), 4)
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_progress_waits_for_permission_advances_and_resets(self):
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
                    page.add_init_script("""
                        navigator.mediaDevices.getUserMedia=()=>new Promise(resolve=>{
                          window.startSilentInput=()=>{
                            const ctx=new AudioContext(), dest=ctx.createMediaStreamDestination();
                            window.inputFixture={ctx,dest};
                            resolve(dest.stream);
                          };
                        });
                    """)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.locator("#sampleRecKey").click()
                    page.get_by_role("combobox", name="Recording source").select_option("external")
                    record = page.locator("#recordOrgan")
                    progress = page.get_by_role("progressbar", name="Sample recording progress", include_hidden=True)
                    record.click()
                    page.wait_for_function("Boolean(window.startSilentInput)")
                    expect(record).to_have_accessible_name("Cancel external recording")
                    expect(progress).to_be_hidden()
                    page.evaluate("startSilentInput()")
                    expect(progress).to_be_visible()
                    page.wait_for_function('Number(document.querySelector(".sample-rec-progress")'
                                           '.getAttribute("aria-valuenow")) > 0')
                    record.click()
                    expect(progress).to_be_hidden()
                    expect(progress).to_have_attribute("aria-valuenow", "0")
                    expect(page.locator("#status")).to_contain_text("No audio captured")
                    page.wait_for_function('inputFixture.dest.stream.getAudioTracks()[0].readyState==="ended"')
                    page.evaluate("inputFixture.ctx.close()")
            finally:
                server.shutdown()
                thread.join(timeout=2)
