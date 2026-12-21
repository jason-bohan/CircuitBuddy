"""Stock Sample Rec captures real simulator output without editing the project."""
import os
import re
import struct
import threading
import unittest
import wave
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmSampleRec(unittest.TestCase):
    def test_resample_audition_cancel_and_guarded_slots(self):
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
                        window.previewData=[];
                        const NativeAudioContext=window.AudioContext;
                        window.AudioContext=class extends NativeAudioContext {
                          constructor(){super({sampleRate:44100});}
                        };
                        const start=AudioBufferSourceNode.prototype.start;
                        AudioBufferSourceNode.prototype.start=function(...args){
                          if(this.buffer?.numberOfChannels===2)window.previewData.push(this.buffer);
                          return start.apply(this,args);
                        };
                    """)

                    def instrument(route):
                        response = route.fetch()
                        route.fulfill(response=response, body=response.text() + """
                            steps=steps.map(()=>({on:false,velocity:96,repeats:1}));
                            steps[0].on=true; tracks[0].sound=0;
                            patternLength=16;$("tempo").value=120;render();
                            window.sampleRecProbe={
                              project:()=>JSON.stringify([steps,tracks]),
                              played:()=>rig.ctx.currentTime,
                              async pcm(){
                                const buffer=window.previewData.at(-1);
                                const ctx=new OfflineAudioContext(2,buffer.length,buffer.sampleRate);
                                const source=ctx.createBufferSource();source.buffer=buffer;
                                source.connect(ctx.destination);source.start();
                                const data=(await ctx.startRendering()).getChannelData(0);
                                return [buffer.duration,Math.max(...data.slice(0,48000).map(Math.abs)),buffer.sampleRate];
                              }
                            };
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    rec = page.locator("#sampleRecKey")
                    capture = page.get_by_role("group", name="Sample Rec slots")
                    record = page.locator("#recordOrgan")
                    play = page.locator("#play")
                    base = page.evaluate("sampleRecProbe.project()")
                    rec.click()
                    expect(capture).to_be_visible()
                    progress = page.get_by_role("progressbar", name="Sample recording progress", include_hidden=True)
                    expect(progress).to_be_hidden()
                    download_button = page.get_by_role("button", name="Download WAV")
                    expect(download_button).to_be_disabled()
                    capture.get_by_role("button", name="Slot 1: Kick").click()
                    expect(record).to_be_disabled()
                    expect(download_button).to_be_disabled()
                    slot9 = capture.get_by_role("button", name="Slot 9: Empty")
                    slot9.click()
                    record.click()
                    expect(record).to_have_accessible_name("Stop resampling")
                    expect(progress).to_be_visible()
                    expect(progress).to_have_attribute("aria-valuemax", "16")
                    expect(progress.locator(".pad")).to_have_count(16)
                    recording_started = page.evaluate("sampleRecProbe.played()")
                    play.click()
                    expect(play).to_have_accessible_name("Stop")
                    page.wait_for_function("t=>sampleRecProbe.played()-t > .65", arg=recording_started)
                    expect(progress).to_have_attribute("aria-valuenow", re.compile(r"^[1-9][0-9]?$"))
                    expect(progress.locator("[data-filled]")).not_to_have_count(0)
                    record.click()
                    clip = capture.get_by_role("button", name="Slot 9: Resample 9")
                    expect(clip).to_be_visible()
                    expect(progress).to_be_hidden()
                    expect(progress).to_have_attribute("aria-valuenow", "0")
                    expect(record).to_be_disabled()
                    play.click()
                    clip.click()
                    page.wait_for_function("previewData.length > 0")
                    duration, peak, rate = page.evaluate("sampleRecProbe.pcm()")
                    self.assertEqual(rate, 44100)
                    self.assertGreater(duration, .25)
                    self.assertLess(duration, 8.01)
                    self.assertGreater(peak, .01)
                    expect(download_button).to_be_enabled()
                    with page.expect_download() as transfer:
                        download_button.click()
                    downloaded = transfer.value
                    self.assertEqual(downloaded.suggested_filename, "CircuitBuddy-Resample-09.wav")
                    with wave.open(str(downloaded.path()), "rb") as wav:
                        self.assertEqual((wav.getframerate(), wav.getnchannels(), wav.getsampwidth()), (48000, 1, 2))
                        self.assertEqual(wav.getnframes(), round(duration * 48000))
                        pcm = [x[0] for x in struct.iter_unpack("<h", wav.readframes(wav.getnframes()))]
                    self.assertAlmostEqual(max(map(abs, pcm)) / 32768, peak, delta=.02)
                    self.assertGreater(sum(x * x for x in pcm) / len(pcm), 1)
                    self.assertEqual(page.evaluate("sampleRecProbe.project()"), base)

                    slot10 = capture.get_by_role("button", name="Slot 10: Empty")
                    slot10.click()
                    record.click()
                    expect(record).to_have_accessible_name("Stop resampling")
                    rec.click(modifiers=["Shift"])
                    expect(page.get_by_role("group", name="Live Drum Pads")).to_be_visible()
                    expect(progress).to_be_hidden()
                    expect(progress).to_have_attribute("aria-valuenow", "0")
                    rec.click()
                    expect(slot10).to_be_visible()
                    expect(clip).to_be_visible()

                    slot10.click()
                    record.click()
                    expect(record).to_have_accessible_name("Stop resampling")
                    record.click()
                    expect(page.locator("#status")).to_contain_text("No audio captured")
                    expect(slot10).to_be_visible()
                    self.assertEqual(page.evaluate("sampleRecProbe.project()"), base)
                    page.reload()
                    rec.click()
                    expect(slot9).to_be_visible()
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_fixed_length_stops_on_frame_and_locks_tempo(self):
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
                            window.fixProbe={
                              tempo(bpm){$("tempo").value=bpm;$("tempo").onchange();},
                              async tone(){
                                await enable();
                                const osc=rig.ctx.createOscillator(),gain=rig.ctx.createGain();
                                osc.frequency.value=750;gain.gain.value=.2;
                                osc.connect(gain);gain.connect(rig.output);osc.start();
                              }
                            };
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.locator("#sampleRecKey").click()
                    page.evaluate("fixProbe.tempo(120)")
                    slots = page.get_by_role("group", name="Sample Rec slots")
                    lengths = page.get_by_role("group", name="Sample recording length")
                    fix = lengths.get_by_role("button", name="Fixed recording length")
                    record = page.locator("#recordOrgan")
                    long_take = lengths.get_by_role("button", name="64 steps", exact=True)
                    expect(fix).to_have_attribute("aria-pressed", "false")
                    fix.click()
                    expect(fix).to_have_attribute("aria-pressed", "true")
                    long_take.click()
                    expect(record).to_be_enabled()
                    page.evaluate("fixProbe.tempo(60)")
                    expect(long_take).to_be_disabled()
                    expect(record).to_be_disabled()
                    expect(page.locator("#viewInfo")).to_contain_text("exceeds eight seconds")
                    page.evaluate("fixProbe.tempo(120)")
                    lengths.get_by_role("button", name="8 steps", exact=True).click()
                    expect(page.locator("#viewInfo")).to_contain_text("8 steps")
                    page.evaluate("fixProbe.tone()")
                    record.click()
                    expect(record).to_have_accessible_name("Stop resampling")
                    expect(lengths).to_be_hidden()
                    page.evaluate("fixProbe.tempo(60)")
                    expect(slots.get_by_role("button", name="Slot 9: Resample 9")).to_be_visible()
                    expect(record).to_be_disabled()
                    with page.expect_download() as transfer:
                        page.get_by_role("button", name="Download WAV").click()
                    with wave.open(str(transfer.value.path()), "rb") as wav:
                        self.assertEqual((wav.getframerate(), wav.getnchannels(), wav.getsampwidth()),
                                         (48000, 1, 2))
                        self.assertEqual(wav.getnframes(), 48000, "eight steps at Record time are one second")
                    expect(lengths).to_be_hidden()
                    slots.get_by_role("button", name="Slot 10: Empty").click()
                    expect(lengths).to_be_visible()
            finally:
                server.shutdown()
                thread.join(timeout=2)
