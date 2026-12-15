"""Exercise the sustained Buddy Play voice through the actual embedded FM-1 keys."""
import os
import tempfile
import unittest

from test_lab_fill_cue import observe_drums
from test_song_simulator import backbeat, call, running

OBSERVE_PAD = """
window.padVoices=[];
const startPad=AudioBufferSourceNode.prototype.start;
AudioBufferSourceNode.prototype.start=function(...args){
  if(this.loop && this.loopStart===2 && this.loopEnd===5){
    const meter=this.context.createAnalyser();
    this.connect(meter);
    const voice={rate:this.playbackRate.value,ended:false,
      peak(){const a=new Float32Array(meter.fftSize);meter.getFloatTimeDomainData(a);return Math.max(...a);}};
    padVoices.push(voice);
    this.addEventListener('ended',()=>{voice.ended=true;meter.disconnect();});
  }
  return startPad.apply(this,args);
};
"""


@unittest.skipUnless(os.getenv("CB_BROWSER_AFTERGLOW_TEST"), "Set CB_BROWSER_AFTERGLOW_TEST for Playwright")
class PressureBloomTest(unittest.TestCase):
    def test_held_chord_and_key_release_over_saved_backbeat(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            call(url, backbeat())
            saved = call(url)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()
                page.route("**/audio.js", observe_drums)
                page.add_init_script(OBSERVE_PAD)
                page.goto(url + "/?pattern=buddy-backbeat&card=sim&keys=pressure-bloom")
                keys = page.frame_locator("#fm")
                chord = [keys.get_by_role("button", name=f"White key {n}", exact=True) for n in (5, 7, 9)]
                transport = page.locator("#backbeatKeysPlay")
                expect(page.locator("#keySound")).to_have_value("pressure-bloom")
                expect(page.locator("#status")).to_contain_text("revision 1")
                transport.click()
                page.wait_for_function("window.hits?.length")
                # Release during the first fetch. Completing the download must not sound a ghost note.
                pending = []
                page.route("**/Pressure-Bloom-C4.wav", lambda route: pending.append(route))
                chord[0].dispatch_event("keydown", {"key": "Enter"})
                for _ in range(100):
                    if pending:
                        break
                    page.wait_for_timeout(20)
                self.assertEqual(len(pending), 1)
                chord[0].dispatch_event("keyup", {"key": "Enter"})
                pending[0].continue_()
                for key in chord:
                    key.dispatch_event("keydown", {"key": "Enter"})
                page.wait_for_function("padVoices.length===3 && padVoices.every(v=>v.peak()>.01)")
                for actual, semitones in zip(page.evaluate("padVoices.map(v=>v.rate)"), (0, 4, 7)):
                    self.assertAlmostEqual(actual, 2**(semitones/12), places=5)
                chord[1].dispatch_event("keyup", {"key": "Enter"})
                page.wait_for_function("padVoices[1].ended && audioTime()>hits[0].at+6.2")
                self.assertEqual(page.evaluate("padVoices.map(v=>!v.ended && v.peak()>.01)"), [True, False, True])
                self.assertGreater(page.evaluate("hits.filter(h=>h.lane===1).length"), 3)
                for key in (chord[0], chord[2]):
                    key.dispatch_event("keyup", {"key": "Enter"})
                page.wait_for_function("padVoices.every(v=>v.ended)")
                transport.focus()
                for char in "adg":
                    page.keyboard.down(char)
                page.wait_for_function("padVoices.length===6 && padVoices.slice(3).every(v=>v.peak()>.01)")
                for char in "adg":
                    page.keyboard.up(char)
                page.wait_for_function("padVoices.every(v=>v.ended)")
                expect(transport).to_have_text("Stop")
                transport.click()
                expect(transport).to_have_text("Play")
                self.assertEqual(call(url), saved)
