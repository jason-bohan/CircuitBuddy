"""Rehearse Rings and Organ in the main emulator on a real shared audio clock."""
import os
import tempfile
import unittest

from test_rings_edit_ui import OBSERVE_ATTACKS
from test_rings_project import rings
from test_song_simulator import backbeat, call, running


URL = "/?pattern=buddy-backbeat&engine=organ&view=rings&card=sim"
ORGAN = [(1, 48, 4), (1, 55, 2), (9, 50, 4), (9, 57, 2)]
RINGS = [(1, 60, 2), (1, 64, 3), (1, 67, 1), (9, 62, 1), (9, 65, 2), (9, 69, 3)]
EDITED = RINGS[:3] + [(10, 62, 1), (10, 65, 3), (10, 69, 3)]

OBSERVE_ORGAN = """
(() => {
    window.organNotes = [];
    window.organStops = 0;
    window.AudioWorkletNode = class extends AudioWorkletNode {
        constructor(ctx, name, options) {
            super(ctx, name, options);
            if (name !== "buddy-organ") return;
            const meter = ctx.createAnalyser();
            this.connect(meter);
            const samples = new Float32Array(meter.fftSize);
            window.organPeak = () => {
                meter.getFloatTimeDomainData(samples);
                return samples.some(x => Math.abs(x) > .001);
            };
            const held = new Map(), send = this.port.postMessage.bind(this.port);
            this.port.postMessage = (msg, ...args) => {
                if (msg.type === "stopLoop") organStops++;
                if (msg.type === "step") {
                    const at = msg.frame / ctx.sampleRate;
                    for (const event of msg.events) {
                        if (event.type === "on") {
                            const note = [event.note, at, null];
                            organNotes.push(note);
                            held.set(event.id, note);
                        } else if (event.type === "off" && held.has(event.id)) {
                            const note = held.get(event.id);
                            note[2] = at - note[1];
                            held.delete(event.id);
                        }
                    }
                }
                return send(msg, ...args);
            };
        }
    };
})()
"""


def notes(rows):
    return [dict(step=s, pitch=p, gate=g, velocity=98) for s, p, g in rows]


def roll(page, selector):
    rows = page.locator(selector + " rect[data-start][data-pitch]").evaluate_all(
        "rects => rects.map(({dataset:d}) => [+d.start, +d.pitch, +d.gate])")
    return sorted(tuple(row) for row in rows)


@unittest.skipUnless(os.getenv("CB_BROWSER_RINGS_TEST"), "Set CB_BROWSER_RINGS_TEST for Playwright")
class LabRingsRoll(unittest.TestCase):
    def test_undo_last_rings_pass_and_invalidate_on_edit_or_reload(self):
        from playwright.sync_api import expect, sync_playwright

        song = backbeat()
        song["arpMode"] = 0
        lane = dict(length=16, level=68, base=48, notes=notes([(8, 70, 2)]))
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            call(url, song)
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()
                page.goto(url + URL)
                status, undo = page.locator("#status"), page.get_by_role("button", name="Undo last take", exact=True)
                expect(status).to_contain_text("Loaded Buddy Backbeat")
                expect(undo).to_be_disabled()

                def record_chord():
                    page.locator("#ringsRec").click()
                    page.locator("#ringsRollPlay").click()
                    page.locator("#audition").click()
                    expect(page.locator('#ringsRoll [data-pitch="53"]')).to_be_visible()
                    page.locator("#audition").click()
                    page.locator("#ringsRec").click()
                    expect(undo).to_be_disabled()  # finished the pass, transport still running
                    page.locator("#ringsRollPlay").click()
                    expect(undo).to_be_enabled()

                def save():
                    with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/buddy-backbeat")):
                        page.locator("#save").click()
                    expect(status).to_contain_text("Saved Buddy Backbeat")
                    saved = call(url)["pattern"]
                    self.assertEqual(saved["steps"], song["steps"])
                    self.assertEqual(saved["tracks"], song["tracks"])
                    self.assertEqual(saved["organLoop"], song["organLoop"])
                    return saved

                record_chord()
                self.assertEqual(sorted(n["pitch"] for n in save()["rings"]["notes"]), [53, 57, 60])
                undo.click()
                expect(undo).to_be_disabled()
                self.assertEqual(roll(page, "#ringsRoll"), [])
                self.assertNotIn("rings", save())  # undo restores the previously absent optional lane

                def load_lane(part):
                    current = call(url)
                    rings(url, dict(revision=current["revision"], rings=part, hits=[]))
                    page.locator("#load").click()
                    expect(status).to_contain_text(f"revision {current['revision'] + 1}")

                load_lane(lane)
                record_chord()
                page.locator("#ringsRec").click()
                expect(undo).to_be_disabled()
                page.locator("#ringsRec").click()  # an empty pass keeps the preceding take available
                expect(undo).to_be_enabled()
                undo.click()
                self.assertEqual(save()["rings"], lane)
                record_chord()
                replacement = dict(lane, notes=notes([(5, 77, 3)]))
                load_lane(replacement)  # an earlier project's undo cannot modify the newly loaded lane
                expect(undo).to_be_disabled()
                self.assertEqual(roll(page, "#ringsRoll"), [(5, 77, 3)])
                record_chord()
                page.locator('#ringsRoll [data-pitch="77"]').click()
                page.locator('[data-rings-edit="longer"]').click()
                expect(undo).to_be_disabled()
                self.assertIn((5, 77, 4), roll(page, "#ringsRoll"))
                self.assertEqual(len(save()["rings"]["notes"]), 4)

    def check_cycle(self, page, anchor_index, rings_notes):
        # The first Organ bass note marks step 2 of every loop. Compare the
        # actual audio times from both instruments against one complete cycle.
        page.wait_for_function("i => organNotes.filter(n => n[0] === 48).length >= i + 2",
                               arg=anchor_index, timeout=8000)
        organ_events, ring_events = page.evaluate("[organNotes, attacks]")
        anchors = [at for pitch, at, _ in organ_events if pitch == 48]
        start, end = anchors[anchor_index:anchor_index + 2]
        self.assertAlmostEqual(end - start, 2.4, delta=.055)
        for events, expected in ((organ_events, ORGAN), (ring_events, rings_notes)):
            cycle = sorted(e for e in events if start - .065 <= e[1] < end - .065)
            self.assertEqual([p for p, _, _ in cycle], sorted(p for _, p, _ in expected))
            by_pitch = {p: (step, gate) for step, p, gate in expected}
            for pitch, at, duration in cycle:
                step, gate = by_pitch[pitch]
                self.assertAlmostEqual(at - start, (step - 1) * .15, delta=.065)
                self.assertIsNotNone(duration, f"Missing note-off for {pitch}")
                self.assertAlmostEqual(duration, gate * .15, delta=.065)

    def test_shared_transport_edit_and_cold_replay(self):
        from playwright.sync_api import expect, sync_playwright

        def open_song(context, url):
            page = context.new_page()
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.add_init_script(OBSERVE_ATTACKS)
            page.add_init_script(OBSERVE_ORGAN)
            page.goto(url + URL)
            expect(page.locator("#status")).to_contain_text("Loaded Buddy Backbeat")
            return page

        errors = []
        song = backbeat()
        song["organLoop"] = dict(length=16, notes=notes(ORGAN), rotor={"8": 96})
        lane = dict(length=16, level=75, base=60, notes=notes(RINGS))
        with tempfile.TemporaryDirectory() as card, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                with running(card) as url, browser.new_context() as context:
                    revision = call(url, song)["revision"]
                    rings(url, dict(revision=revision, rings=lane, hits=[]))
                    page = open_song(context, url)
                    self.assertEqual(roll(page, "#ringsRoll"), RINGS)
                    page.locator("#ringsRollPlay").click()
                    page.wait_for_function("organNotes.some(n => n[0] === 48) && organPeak()")
                    stops = page.evaluate("organStops")
                    page.locator("#viewOrganRoll").click()
                    expect(page.locator("#organRoll")).to_be_visible()
                    self.assertEqual(roll(page, "#organRoll"), ORGAN)
                    page.locator("#viewRingsRoll").click()
                    expect(page.locator("#ringsRoll")).to_be_visible()
                    expect(page.locator("#play")).to_have_attribute("aria-label", "Stop")
                    self.assertEqual(page.evaluate("organStops"), stops)
                    self.check_cycle(page, 0, RINGS)

                    page.locator('#ringsRoll rect[data-start="9"][data-pitch="65"]').click()
                    page.locator('[data-rings-edit="later"]').click()
                    page.locator('[data-rings-edit="longer"]').click()
                    self.assertEqual(roll(page, "#ringsRoll"), EDITED)
                    next_cycle = page.evaluate("organNotes.filter(n => n[0] === 48).length")
                    self.check_cycle(page, next_cycle, EDITED)
                    page.locator("#save").click()
                    expect(page.locator("#status")).to_contain_text("Saved Buddy Backbeat")
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_contain_text("Loaded Buddy Backbeat")
                    self.assertEqual(roll(page, "#ringsRoll"), EDITED)

                with running(card) as url, browser.new_context() as context:
                    saved = call(url)["pattern"]
                    self.assertEqual(saved["steps"], song["steps"])
                    self.assertEqual(saved["organLoop"], song["organLoop"])
                    self.assertEqual(sorted(saved["rings"]["notes"], key=lambda n: (n["step"], n["pitch"])),
                                     notes(EDITED))
                    page = open_song(context, url)
                    self.assertEqual(roll(page, "#ringsRoll"), EDITED)
                    page.locator("#ringsRollPlay").click()
                    self.check_cycle(page, 0, EDITED)
                self.assertEqual(errors, [])
