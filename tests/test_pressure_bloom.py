"""Exercise the sustained Buddy Play voice through the actual embedded FM-1 keys."""
import os
import tempfile
import unittest
from urllib.error import HTTPError

from test_lab_fill_cue import observe_drums
from test_song_simulator import backbeat, call, running

OBSERVE_PAD = """
window.padVoices=[];
const startPad=AudioBufferSourceNode.prototype.start;
AudioBufferSourceNode.prototype.start=function(...args){
  if(this.loop && this.loopStart===2 && this.loopEnd===5){
    const meter=this.context.createAnalyser();
    this.connect(meter);
    const voice={rate:this.playbackRate.value,at:args[0],ended:false,
      peak(){const a=new Float32Array(meter.fftSize);meter.getFloatTimeDomainData(a);return Math.max(...a);}};
    padVoices.push(voice);
    this.addEventListener('ended',()=>{voice.ended=true;meter.disconnect();});
  }
  return startPad.apply(this,args);
};
"""


def record_two_chords(page, url):
    from playwright.sync_api import expect

    page.route("**/audio.js", observe_drums)
    page.add_init_script(OBSERVE_PAD)
    page.goto(url + "/?pattern=buddy-backbeat&card=sim&keys=pressure-bloom")
    expect(page.locator("#status")).to_contain_text("revision")
    page.locator("#recordOrgan").click()  # Rhythm Record
    expect(page.locator("#padRecState")).to_contain_text("Armed")
    page.locator("#backbeatKeysPlay").click()
    page.wait_for_function("window.hits?.length")
    # Perform two chords on the actual FM-1 controls, timing the test player's
    # gestures from the audible drum clock. Release their middle notes early.
    page.evaluate("""async () => {
      const fm=document.querySelector('#fm').contentDocument;
      const beat=15/Number(document.querySelector('#tempo').value),bar=16*beat;
      const start=hits[0].at+bar*Math.ceil((audioTime()+.12-hits[0].at)/bar);
      for(const [step,type,keys] of [[0,'keydown',[5,7,9]],[3,'keyup',[7]],[6,'keyup',[5,9]],
                                     [8,'keydown',[1,6,8]],[11,'keyup',[6]],[14,'keyup',[1,8]]]){
        const at=start+step*beat;
        while(audioTime()<at)await new Promise(r=>setTimeout(r,4));
        for(const n of keys)fm.querySelector('[aria-label="White key '+n+'"]')
          .dispatchEvent(new KeyboardEvent(type,{key:'Enter',bubbles:true}));
      }
    }""")
    page.frame_locator("#fm").get_by_role("button", name="REC", exact=True).press("Enter")
    expect(page.locator("#padRecState")).to_have_text("6 pad notes")
    page.locator("#backbeatKeysPlay").click()
    page.locator("#panelSave").click()
    expect(page.locator("#status")).to_contain_text("Saved Buddy Backbeat")


class PressureBloomCardTest(unittest.TestCase):
    def test_invalid_gate_and_older_writer_preserve_saved_chord(self):
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            song = backbeat()
            lane = dict(length=16, notes=[dict(step=0, pitch=p, gate=7, velocity=90) for p in (60,64,67)])
            call(url, dict(revision=0, pattern=dict(song, pressureBloom=lane)))
            bad = dict(lane, notes=[dict(step=0, pitch=60, velocity=100, gate=17)])
            with self.assertRaises(HTTPError) as error:
                call(url, dict(revision=1, pattern=dict(song, pressureBloom=bad)))
            self.assertEqual(error.exception.code, 400)
            call(url, song)
            self.assertEqual(call(url)["pattern"]["pressureBloom"], lane)


@unittest.skipUnless(os.getenv("CB_BROWSER_AFTERGLOW_TEST"), "Set CB_BROWSER_AFTERGLOW_TEST for Playwright")
class PressureBloomTest(unittest.TestCase):
    def test_record_save_and_hear_both_chords_after_cold_reload(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            song = backbeat()
            call(url, song)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()
                record_two_chords(page, url)
                saved = call(url)["pattern"]
                for field in ("steps","tracks","organLoop"):
                    self.assertEqual(saved[field], song[field])
                notes = saved["pressureBloom"]["notes"]
                expected = {(0,60,6),(0,64,3),(0,67,6),(8,53,6),(8,62,3),(8,65,6)}
                self.assertEqual({(n["step"],n["pitch"],n["gate"]) for n in notes}, expected)
                page.reload()
                expect(page.locator("#padRecState")).to_have_text("6 pad notes")
                screen=page.frame_locator("#fm").locator("[data-buddy-play]")
                expect(screen.locator("[data-status]")).to_have_text("READY")
                page.locator("#backbeatKeysPlay").click()
                expect(screen.locator("[data-pitches]")).to_contain_text("C4")
                expect(screen.locator("[data-pitches]")).to_contain_text("F3")
                page.locator("#backbeatKeysPlay").click()
                page.locator("#keySound").select_option("project")
                expect(screen).to_have_count(0)
                page.reload()
                expect(page.locator("#padRecState")).to_have_text("6 pad notes")
                page.locator("#keySound").select_option("project")
                page.locator("#backbeatKeysPlay").click()
                page.wait_for_function("padVoices.length>=12 && padVoices.slice(9,12).every(v=>v.peak()>.01)")
                actual = page.evaluate("""padVoices.slice(0,12).map(v=>[
                  Math.round((v.at-hits[0].at)/.15),Math.round(60+12*Math.log2(v.rate))])""")
                expected_loop = sorted((step,pitch) for step,pitch,_ in expected)
                self.assertEqual(sorted(map(tuple, actual)), expected_loop+[(s+16,p) for s,p in expected_loop])
                self.assertGreaterEqual(page.evaluate("hits.filter(h=>h.lane===1).length"), 3)
                page.locator("#backbeatKeysPlay").click()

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
                screen=keys.locator("[data-buddy-play]")
                expect(screen.locator("[data-pitches]")).to_have_text("C4 E4 G4")
                chord[1].dispatch_event("keyup", {"key": "Enter"})
                expect(screen.locator("[data-pitches]")).to_have_text("C4 G4")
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
