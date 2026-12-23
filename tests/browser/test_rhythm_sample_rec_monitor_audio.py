"""Opt-in Sample Rec input monitor: real wet/dry PCM and stream ownership."""
import math
import os
import struct
import threading
import unittest
import wave
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


INPUT = """
window.monitorInputs=[];window.deferMonitorInput=false;
navigator.mediaDevices.getUserMedia=async()=>{
  const ctx=new AudioContext(),dest=ctx.createMediaStreamDestination();
  const osc=ctx.createOscillator(),gain=ctx.createGain();
  osc.frequency.value=750;gain.gain.value=.24;osc.connect(gain).connect(dest);osc.start();
  const item={ctx,dest,track:dest.stream.getAudioTracks()[0]};
  monitorInputs.push(item);
  await ctx.resume();
  if(window.deferMonitorInput)await new Promise(resolve=>window.resolveMonitorInput=resolve);
  return dest.stream;
};
"""


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class SampleRecMonitor(unittest.TestCase):
    def run_browser(self, check):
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
                    page.add_init_script(INPUT)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    check(page)
                    page.evaluate("Promise.all(monitorInputs.map(x=>x.ctx.close()))")
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_monitor_resamples_wet_input_and_raw_take_shares_permission(self):
        from playwright.sync_api import expect

        def envelope(samples):
            # Compare 5 ms RMS windows, discarding edge ramps.
            values = [math.sqrt(sum(v*v for v in samples[i:i+240])/240)
                      for i in range(1920,len(samples)-1920,240)]
            loud = sorted(values)[int(len(values)*.8)]
            runs, start = [], None
            for i, v in enumerate(values):
                if v<loud*.08:
                    if start is None:
                        start=i
                elif start is not None:
                    if i-start>=4:
                        runs.append(start)
                    start=None
            return loud,[(b-a)*.005 for a,b in zip(runs,runs[1:])],runs

        def check(page):
            # Latch the documented stock effect before opening Sample Rec.
            page.locator("#tempo").fill("120")
            page.locator("#tempo").press("Tab")
            page.get_by_role("button",name="Shift + Mixer · Grid FX",exact=True).click()
            fx=page.locator("#fxpad")
            fx.get_by_role("button",name="Pad 16 · Latch").click()
            fx.get_by_role("button",name="Pad 27 · 1/16 Gater").click()
            page.locator("#sampleRecKey").click()
            pad=page.get_by_role("button",name="Pad 32 · Input monitor")
            level=page.get_by_role("slider",name="Monitor level")
            expect(pad).to_have_attribute("aria-pressed","false")
            expect(level).to_have_value("0")
            self.assertEqual(page.evaluate("monitorInputs.length"),0)
            pad.click()
            expect(pad).to_have_attribute("data-monitor-state","active")
            self.assertEqual(page.evaluate("monitorInputs.length"),1)
            slots=page.get_by_role("group",name="Sample Rec slots")
            fixed=page.get_by_role("group",name="Sample recording length")
            fixed.get_by_role("button",name="Fixed recording length").click()
            fixed.get_by_role("button",name="8 steps",exact=True).click()
            record=page.locator("#recordOrgan")

            def export(slot,external=False):
                label=f"Slot {slot}: "+("External take " if external else "Resample ")+str(slot)
                expect(slots.get_by_role("button",name=label)).to_be_visible(timeout=5000)
                with page.expect_download() as transfer:
                    page.get_by_role("button",name="Download WAV").click()
                with wave.open(str(transfer.value.path()),"rb") as wav:
                    self.assertEqual((wav.getframerate(),wav.getnchannels(),wav.getnframes()),(48000,1,48000))
                    return [v[0]/32768 for v in struct.iter_unpack("<h",wav.readframes(48000))]

            level.press("Home")
            expect(level).to_have_value("-60")
            record.click()
            # A fully muted input is silence. The recorder intentionally
            # refuses a silent capture instead of creating a worthless slot.
            expect(page.locator("#status")).to_contain_text("No audio captured",timeout=5000)
            expect(slots.get_by_role("button",name="Slot 9: Empty")).to_be_visible()
            expect(pad).to_have_attribute("data-monitor-state","active")
            self.assertEqual(page.evaluate("monitorInputs[0].track.readyState"),"live")
            level.evaluate("(e)=>{e.value=0;e.dispatchEvent(new Event('input',{bubbles:true}));}")
            slots.get_by_role("button",name="Slot 10: Empty").click()
            record.click()
            wet=export(10)
            loud,intervals,runs=envelope(wet)
            self.assertGreater(loud,.01)
            self.assertGreaterEqual(len(runs),5)
            self.assertGreaterEqual(sum(abs(x-.125)<.021 for x in intervals),4)
            self.assertEqual(page.evaluate("monitorInputs.length"),1)
            level.press("End")
            expect(level).to_have_value("12")
            slots.get_by_role("button",name="Slot 11: Empty").click()
            page.wait_for_timeout(80)  # gain de-zipper settles before the take
            record.click()
            louder,_,_=envelope(export(11))
            self.assertAlmostEqual(louder/loud,10**(12/20),delta=.4)

            # Source change keeps the explicitly enabled monitor. The raw
            # recording uses the same stream, not the processed/muted branch.
            page.get_by_role("button",name="Pad 31 · Resample source").click()
            expect(pad).to_have_attribute("data-monitor-state","active")
            slots.get_by_role("button",name="Slot 12: Empty").click()
            record.click()
            expect(record).to_have_accessible_name("Stop external recording")
            pad.click()
            expect(pad).to_have_attribute("aria-pressed","false")
            self.assertEqual(page.evaluate("monitorInputs[0].track.readyState"),"live")
            raw=export(12,True)
            loud,_,runs=envelope(raw)
            self.assertGreater(loud,.04)
            self.assertEqual(runs,[])
            self.assertEqual(page.evaluate("monitorInputs.length"),1)
            page.wait_for_function("monitorInputs[0].track.readyState==='ended'")

            # Conversely, enabling Monitor during an already-running external
            # take reuses that take's stream and remains enabled after Record
            # finishes. Exiting the view releases the last owner.
            slots.get_by_role("button",name="Slot 13: Empty").click()
            record.click()
            expect(record).to_have_accessible_name("Stop external recording")
            pad.click()
            expect(pad).to_have_attribute("data-monitor-state","active")
            export(13,True)
            self.assertEqual(page.evaluate("monitorInputs.length"),2)
            self.assertEqual(page.evaluate("monitorInputs[1].track.readyState"),"live")
            page.locator("#seqView").click()
            page.wait_for_function("monitorInputs[1].track.readyState==='ended'")

        self.run_browser(check)

    def test_monitor_late_permission_navigation_and_disconnect_cleanup(self):
        from playwright.sync_api import expect

        def check(page):
            page.locator("#sampleRecKey").click()
            pad=page.get_by_role("button",name="Pad 32 · Input monitor")
            page.evaluate("window.deferMonitorInput=true")
            pad.click()
            expect(pad).to_have_attribute("data-monitor-state","permission")
            page.wait_for_function("!!window.resolveMonitorInput")
            pad.click()
            expect(pad).to_have_attribute("aria-pressed","false")
            page.evaluate("window.resolveMonitorInput();window.deferMonitorInput=false")
            page.wait_for_function("monitorInputs[0].track.readyState==='ended'")
            pad.click()
            expect(pad).to_have_attribute("data-monitor-state","active")
            page.locator("#seqView").click()
            page.wait_for_function("monitorInputs[1].track.readyState==='ended'")
            page.locator("#sampleRecKey").click()
            expect(pad).to_have_attribute("aria-pressed","false")
            self.assertEqual(page.evaluate("monitorInputs.length"),2)
            pad.click()
            expect(pad).to_have_attribute("data-monitor-state","active")
            page.evaluate("monitorInputs[2].track.dispatchEvent(new Event('ended'))")
            expect(pad).to_have_attribute("aria-pressed","false")
            page.wait_for_function("monitorInputs[2].track.readyState==='ended'")
            pad.click()
            expect(pad).to_have_attribute("data-monitor-state","active")
            page.evaluate("""() => {
              Object.defineProperty(document,"hidden",{configurable:true,value:true});
              document.dispatchEvent(new Event("visibilitychange"));
            }""")
            expect(pad).to_have_attribute("aria-pressed","false")
            page.wait_for_function("monitorInputs[3].track.readyState==='ended'")

        self.run_browser(check)
