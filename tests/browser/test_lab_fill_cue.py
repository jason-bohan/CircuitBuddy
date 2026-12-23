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

    def test_native_guest_cue_drives_distinct_fill_audio_without_automatic_return(self):
        from playwright.sync_api import expect, sync_playwright

        song = backbeat()
        song["bpm"] = 100
        for i, cell in enumerate(song["steps"]):
            cell["on"] = i == 0
        song["tracks"][1]["macro"][1:3] = [0, 127]
        song["fillEdits"] = [None] * 128
        song["fillEdits"][16] = {"on":True, "velocity":117, "repeats":1}
        with tempfile.TemporaryDirectory() as card, running(card, native_grid=True) as url, sync_playwright() as pw:
            call(url, song)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 1150})
                page.route("**/audio.js", observe_drums)
                page.goto(url + "/")
                panel = page.locator("#nativeGrid")
                expect(panel.locator("output").last).to_contain_text("Drum Kit")
                cue = page.locator("#cueStatus")
                patterns = panel.get_by_role("button", name="Patterns View Lock")
                play = panel.get_by_role("button", name="Play", exact=True)

                def match(group, index, value):
                    def matches(response):
                        req = response.request
                        if req.method != "POST" or "/api/simulator/native-grid?" not in response.url:
                            return False
                        data = req.post_data_json
                        return (data.get("kind"), data.get("group"), data.get("index"), data.get("value")) == (
                            "panel", group, index, value)
                    return matches

                def choose(index, notice):
                    patterns.hover()
                    with page.expect_response(match(2,13,1)):
                        page.mouse.down()
                    pad = panel.get_by_role("button", name=f"Row 1 pad {index+1}", exact=True)
                    with page.expect_response(match(1,index,446)) as reply:
                        pad.press("Enter")
                    self.assertIn(notice, reply.value.json()["midi"])
                    with page.expect_response(match(2,13,0)):
                        page.mouse.up()
                    return reply.value.json()

                def downbeat(number):
                    page.wait_for_function("""n => {
                      const kick = hits.filter(h => h.lane === 0)[n-1];
                      return kick && audioTime() > kick.at + .1;
                    }""", arg=number)

                play.click()
                downbeat(1)
                self.assertEqual(choose(1, 0x0278af)["cue"], {"live":"Verse","pending":"Fill"})
                expect(cue).to_contain_text("Next: Fill")
                self.assertEqual(page.evaluate("hits.filter(h=>h.lane===1).length"), 0)
                downbeat(2)
                expect(cue).to_contain_text("Live: Fill")
                page.wait_for_function("hits.some(h=>h.lane===1&&h.velocity===117)")
                page.wait_for_function("snarePeak > .0001")
                downbeat(3)
                expect(cue).to_contain_text("Live: Fill")
                page.wait_for_function("hits.filter(h=>h.lane===1&&h.velocity===117).length===2")
                hits = page.evaluate("hits")
                kicks = [h["at"] for h in hits if h["lane"] == 0]
                snares = [h["at"] for h in hits if h["lane"] == 1 and h["velocity"] == 117]
                self.assertAlmostEqual(snares[0], kicks[1], delta=.08)
                self.assertAlmostEqual(snares[1], kicks[2], delta=.08)
                self.assertEqual(choose(0, 0x0178af)["cue"], {"live":"Fill","pending":"Verse"})
                expect(cue).to_contain_text("Next: Verse")
                expect(cue).not_to_contain_text("automatic")
                self.assertEqual(choose(0, 0x0078af)["cue"], {"live":"Fill","pending":None})
                expect(cue).not_to_contain_text("Next:")
                choose(0, 0x0178af)
                downbeat(4)
                expect(cue).to_contain_text("Live: Verse")
                self.assertEqual(page.evaluate("hits.filter(h=>h.lane===1&&h.velocity===117).length"), 2)
                choose(1, 0x0278af)
                panel.get_by_role("button",name="Stop",exact=True).click()
                expect(cue).not_to_contain_text("Next:")
                expect(panel).to_have_attribute("data-running","false")
                self.assertEqual(call(url)["revision"], 1)
                self.assertEqual(call(url)["pattern"]["fillEdits"], song["fillEdits"])

    def test_native_cue_drops_an_expired_fill_hit_after_delayed_guest_clock_reply(self):
        from playwright.sync_api import expect, sync_playwright

        song = backbeat()
        song["bpm"] = 100
        for i, cell in enumerate(song["steps"]):
            cell["on"] = i == 0
        song["fillEdits"] = [None] * 128
        song["fillEdits"][16] = {"on":True, "velocity":117, "repeats":1}
        with tempfile.TemporaryDirectory() as card, running(card, native_grid=True) as url, sync_playwright() as pw:
            call(url, song)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 1150})
                page.route("**/audio.js", observe_drums)
                delayed = []
                zero = []
                def delay_boundary(route):
                    data = route.request.post_data_json
                    if data.get("kind")=="step" and data.get("step")==0:
                        zero.append(1)
                        if len(zero)==2:
                            response = route.fetch()
                            self.assertEqual(response.json()["cue"]["live"], "Fill")
                            delayed.append((route,response))
                            return
                    route.continue_()
                page.route("**/api/simulator/native-grid?*", delay_boundary)
                page.goto(url+"/")
                panel = page.locator("#nativeGrid")
                cue = page.locator("#cueStatus")
                expect(panel.locator("output").last).to_contain_text("Drum Kit")
                panel.get_by_role("button",name="Play",exact=True).click()
                page.wait_for_function("hits.length && audioTime()>hits[0].at+.1")
                patterns = panel.get_by_role("button",name="Patterns View Lock")
                patterns.hover()
                page.mouse.down()
                panel.get_by_role("button",name="Row 1 pad 2",exact=True).press("Enter")
                page.mouse.up()
                expect(cue).to_contain_text("Next: Fill")
                page.wait_for_function("""() => {
                  const kick = hits.filter(h=>h.lane===0)[1];
                  return kick && audioTime()>kick.at+.25;
                }""")
                self.assertEqual(len(delayed),1)
                self.assertEqual(page.evaluate("hits.filter(h=>h.lane===1&&h.velocity===117).length"),0)
                route,response = delayed.pop()
                route.fulfill(response=response)
                expect(cue).to_contain_text("Live: Fill")
                # The expired downbeat stays silent. The following real Fill bar still plays.
                page.wait_for_function("""() => {
                  const kick = hits.filter(h=>h.lane===0)[2];
                  return kick && audioTime()>kick.at+.1;
                }""")
                page.wait_for_function("hits.filter(h=>h.lane===1&&h.velocity===117).length===1")
                trace = page.evaluate("hits")
                kicks = [h["at"] for h in trace if h["lane"] == 0]
                fill = [h["at"] for h in trace if h["lane"] == 1 and h["velocity"]==117]
                self.assertAlmostEqual(fill[0], kicks[2], delta=.08)
                panel.get_by_role("button",name="Stop",exact=True).click()
                expect(cue).to_contain_text("Live: Fill")
                expect(panel).to_have_attribute("data-running","false")
                page.locator("#load").click()
                expect(cue).to_contain_text("Live: Verse")
                expect(cue).not_to_contain_text("Next:")
                self.assertEqual(call(url)["revision"],1)

    def test_native_keyboard_cue_sends_only_a_real_panel_chord_and_cancel(self):
        from playwright.sync_api import expect, sync_playwright

        song = backbeat()
        with tempfile.TemporaryDirectory() as card, running(card, native_grid=True) as url, sync_playwright() as pw:
            call(url, song)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
                page = browser.new_page(viewport={"width":1440,"height":1150})
                edges = []
                def observe(request):
                    if request.method == "POST" and "/api/simulator/native-grid?" in request.url:
                        data = request.post_data_json
                        if data.get("kind") == "panel":
                            edges.append((data["group"],data["index"],data["value"]))
                page.on("request", observe)
                page.goto(url+"/")
                panel = page.locator("#nativeGrid")
                expect(panel.locator("output").last).to_contain_text("Drum Kit")
                verse = page.get_by_role("button", name="Cue Verse", exact=True)
                fill = page.get_by_role("button", name="Cue Fill", exact=True)
                cue = page.locator("#cueStatus")
                expect(verse).to_be_visible()
                expect(fill).to_be_disabled()
                fill.evaluate("(b)=>b.dispatchEvent(new MouseEvent('click',{bubbles:true}))")
                page.wait_for_timeout(100)
                self.assertEqual(edges, [])
                panel.get_by_role("button",name="Play",exact=True).click()
                expect(fill).to_be_enabled()
                patterns = panel.get_by_role("button",name="Patterns View Lock")
                def patterns_edge(value):
                    def match(response):
                        req=response.request
                        if req.method!="POST" or "/api/simulator/native-grid?" not in response.url:
                            return False
                        data=req.post_data_json
                        return (data.get("kind"),data.get("group"),data.get("index"),data.get("value"))==(
                            "panel",2,13,value)
                    return match
                patterns.hover()
                # Wait for the genuine physical hold request/response. The UI
                # disables synchronously before HTTP, so a request-list
                # snapshot immediately after disabled can miss this own edge.
                with page.expect_response(patterns_edge(1)):
                    page.mouse.down()
                expect(fill).to_be_disabled()
                before = list(edges)
                fill.evaluate("(b)=>b.dispatchEvent(new MouseEvent('click',{bubbles:true}))")
                page.wait_for_timeout(100)
                self.assertEqual(edges,before)
                with page.expect_response(patterns_edge(0)):
                    page.mouse.up()
                expect(fill).to_be_enabled()
                before = len(edges)
                fill.press("Enter")
                expect(cue).to_contain_text("Next: Fill")
                expect(verse).to_be_enabled()
                self.assertEqual(edges[before:],[(2,13,1),(1,1,446),(1,1,0),(2,13,0)])
                before = len(edges)
                verse.press("Enter")
                expect(cue).not_to_contain_text("Next:")
                expect(fill).to_be_enabled()
                self.assertEqual(edges[before:],[(2,13,1),(1,0,446),(1,0,0),(2,13,0)])
                self.assertIn("Live: Verse",cue.text_content())
                panel.get_by_role("button",name="Stop",exact=True).click()
                expect(fill).to_be_disabled()
                self.assertEqual(call(url)["revision"],1)

    def test_native_patterns_displays_real_follow_and_pending_led(self):
        from playwright.sync_api import expect, sync_playwright
        import song_simulator as sim
        with tempfile.TemporaryDirectory() as card, running(card,native_grid=True) as url, sync_playwright() as pw:
            call(url,sim.new_backbeat())
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page=browser.new_page(viewport={"width":1440,"height":1150})
                page.goto(url+"/")
                panel=page.locator("#nativeGrid")
                patterns=panel.get_by_role("button",name="Patterns View Lock")
                status=panel.locator("#nativeFollowStatus")
                expect(status).to_have_text("Following · page 1")
                expect(patterns).to_have_attribute("aria-pressed","false")
                expect(patterns).to_have_attribute("data-patterns-led","170,140")
                panel.get_by_role("button",name="Play",exact=True).click()
                expect(panel).to_have_attribute("data-view-page","2")
                panel.get_by_role("button",name="Number 1",exact=True).click()
                expect(status).to_have_text("View locked · page 1")
                expect(patterns).to_have_attribute("aria-pressed","true")
                expect(patterns).to_have_attribute("data-patterns-led","8,8")
                page.wait_for_function("Number(document.querySelector('#nativeGrid').dataset.pulse)>=60")
                expect(panel).to_have_attribute("data-view-page","1")
                patterns.hover();page.mouse.down()
                expect(patterns).to_have_attribute("aria-pressed","true")
                page.mouse.up()
                expect(patterns).to_have_attribute("aria-pressed","false")
                expect(status).to_contain_text("Following")
                expect(panel).to_have_attribute("data-view-page","2")
                panel.get_by_role("button",name="Number 2",exact=True).click()
                expect(status).to_have_text("View locked · page 2")
                page.get_by_role("button",name="Cue Fill",exact=True).click()
                expect(status).to_have_text("View locked · page 2 · Fill queued")
                expect(patterns).to_have_attribute("aria-pressed","true")
                self.assertIn(patterns.get_attribute("data-patterns-led"),("0,0","220,220"))
                expect(page.locator("#cueStatus")).to_contain_text("Live: Fill")
                expect(status).to_have_text("View locked · page 2")
                expect(patterns).to_have_attribute("aria-pressed","true")
                expect(patterns).to_have_attribute("data-patterns-led","8,8")
                patterns.click()
                expect(patterns).to_have_attribute("aria-pressed","false")
                expect(patterns).to_have_attribute("data-patterns-led","170,140")
                expect(page.locator("#cueStatus")).to_contain_text("Live: Fill")
                panel.get_by_role("button",name="Stop",exact=True).click()
                with page.expect_response(lambda response:"/api/simulator/native-grid?" in response.url and
                        response.request.method=="POST" and response.request.post_data_json.get("kind")=="open"):
                    page.locator("#load").click()
                expect(status).to_be_visible()
                expect(status).to_have_text("Following · page 1")
                self.assertEqual(call(url)["revision"],1)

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
