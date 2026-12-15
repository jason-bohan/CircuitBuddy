"""Play Verse and Fill with the lab's Rhythm controls and observe the actual snare bus."""
import os
import tempfile
import unittest

from test_song_simulator import backbeat, call, running
from test_lab_rings_roll import OBSERVE_ORGAN
from urllib.error import HTTPError


class FillCardTest(unittest.TestCase):
    def test_older_writers_preserve_the_fill_and_invalid_edits_do_not_publish(self):
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            song = backbeat()
            edits = [None]*128
            edits[2] = dict(on=True, velocity=104, repeats=1)
            call(url, dict(song, fillEdits=edits))
            call(url, song)
            with self.assertRaises(HTTPError) as error:
                call(url, dict(song, fillEdits=[{}]*128))
            self.assertEqual(error.exception.code, 400)
            saved = call(url)
            self.assertEqual(saved["revision"], 2)
            self.assertEqual(saved["pattern"]["fillEdits"], edits)


def observe_drums(route):
    response = route.fetch()
    route.fulfill(response=response, body=response.text() + """
window.hits = [];
window.stops = 0;
window.snarePeak = 0;
const playDrum = AudioRig.prototype.drum, stopDrums = AudioRig.prototype.stopDrums;
AudioRig.prototype.stopDrums = function() {
  window.stops++;
  return stopDrums.call(this);
};
AudioRig.prototype.drum = function(sound, velocity, at, macros, lane) {
  if (!window.hits.length) {
    window.audioTime = () => this.ctx.currentTime;
    const meter = this.ctx.createAnalyser();
    this.rhythmMixer.input(this.ctx, this.filter, 1).connect(meter);
    const samples = new Float32Array(meter.fftSize);
    function measure() {
      meter.getFloatTimeDomainData(samples);
      for (const sample of samples) window.snarePeak = Math.max(window.snarePeak, Math.abs(sample));
      requestAnimationFrame(measure);
    }
    measure();
  }
  window.hits.push({lane, sound, velocity, at});
  return playDrum.call(this, sound, velocity, at, macros, lane);
};
""")


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Set CB_BROWSER_RHYTHM_GESTURE_TEST for Playwright")
class FillCueTest(unittest.TestCase):
    def test_edit_fill_on_pads_save_and_cue_after_cold_reload(self):
        from playwright.sync_api import expect, sync_playwright

        song = backbeat()
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            call(url, song)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()
                page.route("**/audio.js", observe_drums)
                page.goto(url + "/?card=sim&pattern=buddy-backbeat")
                editor, pads = page.locator("#editSection"), page.locator("#grid .pad")
                expect(page.locator("#status")).to_contain_text("revision 1")
                editor.select_option("Fill")
                pads.nth(0).click()  # silence the downbeat only in Fill
                pads.nth(2).click()  # add kick on step 3 only in Fill
                page.locator("#panelSave").click()
                expect(page.locator("#status")).to_contain_text("revision 2")
                saved = call(url)["pattern"]
                for field in ("steps", "tracks", "organLoop", "patternLength"):
                    self.assertEqual(saved[field], song[field])
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 2")
                expect(pads.nth(0)).to_have_attribute("aria-pressed", "true")
                expect(pads.nth(2)).to_have_attribute("aria-pressed", "false")
                editor.select_option("Fill")
                expect(pads.nth(0)).to_have_attribute("aria-pressed", "false")
                expect(pads.nth(2)).to_have_attribute("aria-pressed", "true")
                page.locator("#play").click()
                page.wait_for_function("hits.length && audioTime() > hits[0].at")
                page.locator("#cuePadsShortcut").click()
                pads.nth(1).click()
                expect(page.locator("#cueStatus")).to_contain_text("Next: Verse (automatic)")
                page.wait_for_function("audioTime() > hits[0].at + 44*.15", timeout=9000)
                kick_steps = page.evaluate("""hits.filter(h=>h.lane===0)
                    .map(h=>Math.round((h.at-hits[0].at)/.15))""")
                self.assertEqual(kick_steps, [0,8,10, 18,24,26, 32,40,42])
                page.locator("#play").click()

    def test_stock_backbeat_and_held_organ_chord_through_one_bar_fill(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()
                page.route("**/audio.js", observe_drums)
                page.add_init_script(OBSERVE_ORGAN)
                page.goto(url + "/?card=sim&pattern=buddy-backbeat")
                # Save the lab's own stock pattern. Add only Organ to this simulated card.
                page.locator("#save").click()
                status = page.locator("#status")
                expect(status).to_contain_text("Saved Buddy Backbeat")
                project = call(url)
                project["pattern"]["engine"] = "Organ"
                phrase = [(0, 48, 2), (14, 55, 5), (20, 67, 6)]
                project["pattern"]["organLoop"] = dict(length=32, rotor={}, notes=[
                    dict(step=step, pitch=pitch, velocity=98, gate=gate) for step, pitch, gate in phrase])
                call(url, dict(revision=project["revision"], pattern=project["pattern"]))
                page.locator("#load").click()
                expect(status).to_contain_text("revision 2")
                page.locator("#engines").click()
                chord = page.locator("#organAudition")
                chord.click()
                expect(chord).to_have_attribute("aria-pressed", "true")
                page.locator("#play").click()
                page.wait_for_function("organNotes.length > 0 && organPeak()")
                page.locator("#cuePadsShortcut").click()
                page.locator("#grid .pad").nth(1).click()
                expect(page.locator("#cueStatus")).to_contain_text("Next: Fill")
                expect(page.locator("#cueStatus")).to_contain_text("Next: Verse (automatic)")
                page.wait_for_function("organNotes.filter(n => n[0] === 48).length === 2", timeout=10000)
                expect(page.locator("#cueStatus")).to_contain_text("Live: Verse")
                expect(chord).to_have_attribute("aria-pressed", "true")

                hits, organ = page.evaluate("[hits, organNotes]")
                origin = hits[0]["at"]
                step_time = .15  # the stock 100 BPM sixteenth
                expected_hits = []
                for bar in (0, 16):
                    expected_hits += [(bar+s, 0, 96) for s in (0, 8, 10)]
                    expected_hits += [(bar+s, 1, 96) for s in (4, 12)]
                expected_hits += [(29, 1, 68), (30, 1, 86), (31, 1, 108), (32, 0, 96)]
                expected_hits.sort()
                self.assertEqual([(h["sound"], h["velocity"]) for h in hits],
                                 [(sound, velocity) for _, sound, velocity in expected_hits])
                for hit, (step, _, _) in zip(hits, expected_hits):
                    self.assertAlmostEqual(hit["at"]-origin, step*step_time, delta=.055)
                self.assertEqual([n[0] for n in organ], [48, 55, 67, 48])
                for (_, at, duration), (step, _, gate) in zip(organ, phrase):
                    self.assertAlmostEqual(at-origin, step*step_time, delta=.055)
                    self.assertAlmostEqual(duration, gate*step_time, delta=.055)
                self.assertAlmostEqual(organ[-1][1]-origin, 32*step_time, delta=.055)
                # The sequenced Organ is at rest here. Only our held chord can
                # still sound, well past the automatic return to Verse.
                page.wait_for_function("() => audioTime() >= hits[0].at + 38 * .15")
                self.assertTrue(page.evaluate("organPeak()"))
                chord.click()
                page.wait_for_function("() => !organPeak()", timeout=900)
                page.locator("#play").click()

    def test_rhythm_cues_on_the_shared_audio_bar(self):
        from playwright.sync_api import expect, sync_playwright

        song = backbeat()
        song["bpm"] = 80
        # A kick on every downbeat measures bar boundaries. Only Fill can sound the snare.
        for i, cell in enumerate(song["steps"]):
            cell["on"] = i == 0
        song["tracks"][1]["macro"][1:3] = [0, 127]
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            call(url, song)
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page(viewport={"width": 1280, "height": 1450}, has_touch=True)
                page.route("**/audio.js", observe_drums)
                page.goto(url + "/?card=sim&pattern=buddy-backbeat")
                status, cue = page.locator("#status"), page.locator("#cueStatus")
                expect(status).to_contain_text("revision 1")
                page.evaluate("""() => {
                  window.dirtyNotices = [];
                  const status = document.querySelector('#status');
                  new MutationObserver(() => {
                    if (status.textContent.includes('Unsaved')) dirtyNotices.push(status.textContent);
                  }).observe(status, {subtree:true, childList:true, characterData:true});
                }""")
                shortcut, patterns, play = (page.locator(s) for s in ("#cuePadsShortcut", "#patternsKey", "#play"))
                pads = page.locator("#grid .pad")
                devtools = page.context.new_cdp_session(page)

                def touch(event, points=()):
                    devtools.send("Input.dispatchTouchEvent", {"type": event, "touchPoints": list(points)})

                def point(locator, finger):
                    box = locator.bounding_box()
                    return {"x": box["x"] + box["width"]/2, "y": box["y"] + box["height"]/2, "id": finger}

                def mouse_cue(index):
                    shortcut.click()
                    expect(shortcut).to_have_attribute("aria-pressed", "true")
                    pads.nth(index).click()
                    expect(shortcut).to_have_attribute("aria-pressed", "false")

                def downbeat(number):
                    # The audio scheduler queues a kick before it sounds. Touch the pads after that downbeat.
                    page.wait_for_function("""n => {
                      const kick = hits.filter(h => h.lane === 0)[n-1];
                      return kick && audioTime() > kick.at + .1;
                    }""", arg=number)

                play.click()
                downbeat(1)
                start_stops = page.evaluate("stops")
                expect(cue).to_contain_text("Live: Verse")
                patterns.scroll_into_view_if_needed()
                held = point(patterns, 1)
                touch("touchStart", [held])
                expect(pads.nth(0)).to_have_attribute("data-cue-state", "live")
                expect(pads.nth(1)).to_have_attribute("data-cue-section", "Fill")
                touch("touchStart", [held, point(pads.nth(1), 2)])
                expect(pads.nth(1)).to_have_attribute("data-cue-state", "pending")
                touch("touchEnd")
                expect(cue).to_contain_text("Live: Verse")
                expect(cue).to_contain_text("Next: Fill")

                downbeat(2)
                expect(cue).to_contain_text("Live: Fill")
                self.assertEqual(page.evaluate("snarePeak"), 0)
                expect(cue).to_contain_text("Next: Verse (automatic)")
                downbeat(3)
                expect(cue).to_contain_text("Live: Verse")
                self.assertGreater(page.evaluate("snarePeak"), .0001)
                mouse_cue(1)
                expect(cue).to_contain_text("Next: Fill")
                mouse_cue(0)  # either pad can cancel before the Fill starts
                expect(cue).not_to_contain_text("Next: Fill")
                downbeat(4)
                expect(cue).to_contain_text("Live: Verse")
                downbeat(5)

                hits = page.evaluate("hits")
                kicks = [h["at"] for h in hits if h["lane"] == 0]
                snares = [h for h in hits if h["lane"] == 1]
                sixteenth = 15 / song["bpm"]
                for bar, at in enumerate(kicks):
                    self.assertAlmostEqual(at-kicks[0], bar*16*sixteenth, delta=.055)
                self.assertEqual([(h["sound"], h["velocity"]) for h in snares],
                                 [(1, 68), (1, 86), (1, 108)])
                for hit, step in zip(snares, [29, 30, 31]):
                    self.assertAlmostEqual(hit["at"]-kicks[0], step*sixteenth, delta=.055)
                self.assertEqual(page.evaluate("stops"), start_stops)
                mouse_cue(1)
                expect(cue).to_contain_text("Next: Fill")
                play.click()
                expect(play).to_have_attribute("aria-label", "Play")
                expect(cue).not_to_contain_text("Next: Fill")
                play.click()
                downbeat(7)  # replay remains on Verse past its first bar line
                expect(cue).to_contain_text("Live: Verse")
                self.assertEqual(page.evaluate("hits.filter(h => h.lane === 1).length"), 3)
                play.click()
                self.assertEqual(page.evaluate("dirtyNotices"), [])
                self.assertEqual(call(url)["revision"], 1)
                page.locator("#save").click()
                expect(status).to_contain_text("Saved Buddy Backbeat")
                self.assertEqual(call(url)["pattern"]["steps"], song["steps"])
